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
    # The default queue holds 2000 events, and nobody reads the events of a socket that sits unused in a pool.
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

    Args:
        socket: The monitored socket.
        monitorSocket: The socket returned by OpenMonitorSocket() for it.
    """
    # Detach monitor before closing its reader. socket.close() only hands socket to reaper thread, monitor
    # stays attached until reaper destroys it. Peer disconnect in that window: I/O thread blocks forever
    # sending event to reader that no longer exists, and every socket of the context stops working.
    # Socket already closed (context destroyed first, interpreter shutdown): its monitor went with it.
    if not socket.closed:
        try:
            socket.disable_monitor()
        except Exception as e:
            if isinstance(e, zmq.ZMQError) and e.errno == zmq.ETERM:
                # Context terminating: termination already stopped the monitor.
                log.debug("Did not disable socket monitor, context is terminating: %s", e)
            else:
                log.exception("Caught exception when disabling socket monitor: %s", e)
    try:
        monitorSocket.close(linger=0)
    except Exception as e:
        log.exception("Caught exception when closing monitor socket: %s", e)
