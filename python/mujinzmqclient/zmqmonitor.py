# -*- coding: utf-8 -*-
# Copyright (C) MUJIN Inc
"""Monitoring of a ZMQ socket for disconnects, shared by ZmqSocketPool and ZmqDealerClient."""

import logging
import uuid

from . import zmq

log = logging.getLogger(__name__)


def OpenMonitorSocket(socket: zmq.Socket) -> zmq.Socket:
    """Starts monitoring a socket for disconnects. Call it before the socket connects.

    The events queue up without limit until ConsumeMonitorEvents() reads them or CloseMonitorSocket() is called.

    Args:
        socket: The socket to monitor.

    Returns:
        The socket that receives the disconnect events.
    """
    # Unlike socket.get_monitor_socket(), this gives the receiving socket no high water mark, so its queue never fills.
    # A full queue blocks the context's I/O thread in its next event send, and then no socket of the context works.
    # The default queue holds 2000 events, and nobody reads the events of a client that sends nothing for a while.
    # The address is unique instead of being derived from the socket's file descriptor like get_monitor_socket()
    # does, because a new socket can get the descriptor of a closed one while the old monitor still holds the address.
    address = f"inproc://mujinzmqclient-monitor-{uuid.uuid4().hex}"
    socket.monitor(address, zmq.EVENT_DISCONNECTED)
    monitorSocket = socket.context.socket(zmq.PAIR)
    monitorSocket.setsockopt(zmq.RCVHWM, 0)  # Only takes effect if set before connect().
    monitorSocket.connect(address)
    return monitorSocket


def ConsumeMonitorEvents(monitorSocket: zmq.Socket) -> bool:
    """Reads every event that has already arrived, without blocking.

    Args:
        monitorSocket: The socket returned by OpenMonitorSocket().

    Returns:
        True if there was at least one event.
    """
    hasEvents = False
    while monitorSocket.poll(0) != 0:
        monitorSocket.recv_multipart(zmq.NOBLOCK)
        hasEvents = True
    return hasEvents


def CloseMonitorSocket(socket: zmq.Socket, monitorSocket: zmq.Socket) -> None:
    """Stops monitoring a socket and closes the socket that received its events. The monitored socket stays open.

    If the monitor cannot be stopped, the receiving socket is left open instead: closing it while the monitor is still
    attached would block the context's I/O thread at the next event.

    Args:
        socket: The monitored socket.
        monitorSocket: The socket returned by OpenMonitorSocket() for it.
    """
    # Stop the monitor before closing the socket that receives its events. socket.close() only hands the socket over
    # to the reaper thread, and the monitor stays attached until the reaper destroys it. If the peer disconnects in
    # between, the I/O thread blocks forever sending the event, and no socket of the context works any more.
    # If the context was destroyed first, for example at interpreter shutdown, the socket is already closed and its
    # monitor stopped with it. socket.closed can only be trusted if the context was destroyed by this thread or before
    # this call: destroying a shared context on another thread while a client still uses it is not supported.
    if not socket.closed:
        try:
            socket.disable_monitor()
        except Exception as e:
            if isinstance(e, zmq.ZMQError) and e.errno == zmq.ETERM:
                # The context is terminating, and terminating it stops the monitor.
                log.debug("Did not disable socket monitor, context is terminating: %s", e)
            else:
                # The monitor is still attached. Leave its reader open, and leak it, so that the next event still has
                # a receiver and the I/O thread does not block sending it.
                log.exception("Caught exception when disabling socket monitor, leaving its reader open: %s", e)
                return
    try:
        monitorSocket.close(linger=0)
    except Exception as e:
        log.exception("Caught exception when closing monitor socket: %s", e)
