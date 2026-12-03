# -*- coding: utf-8 -*-
# Copyright (C) MUJIN Inc
"""Monitoring of a ZMQ socket for disconnects, shared by ZmqSocketPool and ZmqDealerClient."""

import logging

from . import zmq

log = logging.getLogger(__name__)


def OpenMonitorSocket(socket: zmq.Socket) -> zmq.Socket:
    """Starts monitoring a socket for disconnects. Call it before the socket connects.

    Args:
        socket: The socket to monitor.

    Returns:
        The socket that receives the disconnect events.
    """
    return socket.get_monitor_socket(zmq.EVENT_DISCONNECTED)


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
            # Drain first. Full monitor pipe: I/O thread parks in its event send holding the lock
            # disable_monitor() takes, so disable_monitor() would block forever, GIL held.
            if not monitorSocket.closed:
                ConsumeMonitorEvents(monitorSocket)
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
