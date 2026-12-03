"""A monitored socket, whether idle or being closed, must leave its ZMQ context working.

Each case runs in a child process (this file run as a script): a wedged context cannot be torn down, and a
disable_monitor() blocked inside libzmq holds the GIL, so only the parent's timeout can catch it.
"""

import os
import socket as pysocket
import subprocess
import sys
import threading
import time

import pytest
import zmq

from mujinzmqclient.zmqclient import ZmqClient
from mujinzmqclient.zmqdealerclient import ZmqDealerClient

_PYTHON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A bounded monitor queue holds 2000 events (two high water marks of 1000), so this many unread disconnects overflow it.
_DISCONNECT_COUNT = 2500


def _RunChild(case: str, client: str, timeout: float) -> subprocess.CompletedProcess[str]:
    pythonPath = [_PYTHON_DIR] + [path for path in os.environ.get("PYTHONPATH", "").split(os.pathsep) if path]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(pythonPath))
    try:
        return subprocess.run(
            [sys.executable, os.path.abspath(__file__), case, client],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("%s %s did not finish within %.0f s: Destroy() blocked" % (case, client, timeout))


@pytest.mark.parametrize("client", ["pool", "dealer"])
def test_CloseWhilePeerDropsKeepsContextWorking(client: str) -> None:
    result = _RunChild("drop", client, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("client", ["pool", "dealer"])
def test_IdleClientWithUnreadDisconnectsKeepsContextWorking(client: str) -> None:
    result = _RunChild("idle", client, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


class _EchoPeer:
    """ROUTER echo server in its own context."""

    def __init__(self) -> None:
        self._ctx = zmq.Context()
        self._router = self._ctx.socket(zmq.ROUTER)
        self.port = self._router.bind_to_random_port("tcp://127.0.0.1")
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._Run, name="echopeer", daemon=True)
        self._thread.start()

    def _Run(self) -> None:
        while not self._stop.is_set():
            if self._router.poll(10):
                self._router.send_multipart(self._router.recv_multipart())

    def StopEcho(self) -> None:
        self._stop.set()
        self._thread.join()

    def Drop(self) -> None:
        self._router.close(linger=0)
        self._ctx.term()


def _OpenClient(client: str, ctx: zmq.Context, port: int) -> ZmqClient | ZmqDealerClient:
    """Returns a client on ctx that has completed one round trip with the peer on port."""
    url = "tcp://127.0.0.1:%d" % port
    if client == "pool":
        poolClient = ZmqClient(url=url, ctx=ctx)
        assert poolClient.SendCommand({"command": "ping"}, timeout=3.0) == {"command": "ping"}
        return poolClient
    dealerClient = ZmqDealerClient(url=url, ctx=ctx)
    dealerClient.Send(b"ping")
    assert dealerClient.Receive(timeout=3.0) == b"ping"
    return dealerClient


def _ProbeReplies(ctx: zmq.Context) -> bool:
    """Returns True if a new socket on ctx gets a reply from a new peer within 5 s, so the context is not wedged."""
    peer = _EchoPeer()
    probe = ctx.socket(zmq.REQ)
    probe.connect("tcp://127.0.0.1:%d" % peer.port)
    probe.send(b"probe")
    if probe.poll(5000) == 0:
        return False  # Leave everything as is: the sockets of a wedged context cannot be closed.
    probe.recv()
    probe.close(linger=0)
    peer.StopEcho()
    peer.Drop()
    return True


def _ChildDrop(client: str) -> int:
    """Destroy() then drop the peer at once, 40 times; a new socket on the same context must still get a reply."""
    for iteration in range(40):
        ctx = zmq.Context()
        peer = _EchoPeer()
        clientObject = _OpenClient(client, ctx, peer.port)
        peer.StopEcho()
        clientObject.Destroy()
        peer.Drop()
        time.sleep(0.2)

        if not _ProbeReplies(ctx):
            print("iteration %d: context wedged, probe got no reply" % iteration, flush=True)
            os._exit(1)  # a wedged context cannot be terminated
        ctx.destroy(linger=0)
    return 0


def _ChildIdle(client: str) -> int:
    """Leave a client idle while its peer drops more connections than a bounded monitor queue holds.

    A new socket on the same context must still get a reply, before and after the client's Destroy().
    """
    ctx = zmq.Context()
    ctx.setsockopt(zmq.RECONNECT_IVL, 1)
    ctx.setsockopt(zmq.RECONNECT_IVL_MAX, 1)
    peer = _EchoPeer()
    port = peer.port
    clientObject = _OpenClient(client, ctx, port)
    peer.StopEcho()
    peer.Drop()

    # Same port now accepts and drops at once: every reconnect is one more DISCONNECTED event, and nobody reads them.
    listener = pysocket.socket()
    listener.setsockopt(pysocket.SOL_SOCKET, pysocket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(128)
    acceptCount = 0

    def _AcceptAndDrop() -> None:
        nonlocal acceptCount
        while True:
            connection, _ = listener.accept()
            connection.close()
            acceptCount += 1

    threading.Thread(target=_AcceptAndDrop, name="acceptdrop", daemon=True).start()
    deadline = time.monotonic() + 60
    while acceptCount < _DISCONNECT_COUNT:
        if time.monotonic() > deadline:
            # A wedged I/O thread no longer reconnects, so the count stops where the monitor queue filled up.
            print("only %d disconnects in 60 s: context wedged" % acceptCount, flush=True)
            os._exit(1)
        time.sleep(0.05)
    if not _ProbeReplies(ctx):
        print("context wedged after %d unread disconnects" % acceptCount, flush=True)
        os._exit(1)
    clientObject.Destroy()
    if not _ProbeReplies(ctx):
        print("context wedged after Destroy()", flush=True)
        os._exit(1)
    ctx.destroy(linger=0)
    return 0


if __name__ == "__main__":
    caseName, clientName = sys.argv[1], sys.argv[2]
    sys.exit(_ChildDrop(clientName) if caseName == "drop" else _ChildIdle(clientName))
