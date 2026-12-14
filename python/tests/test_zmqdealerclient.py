"""A ZmqDealerClient whose connect goes unanswered must reach the server soon after it starts answering.

The kernel retransmits an unanswered SYN on the same connection with a growing backoff, for over two minutes.
Anything that would let a fresh connection through by then, like a NAT rule added after the first SYN, does not help
the connection that is already waiting, so only abandoning the attempt and connecting again gets through promptly.
"""

import socket as pysocket
import time
from typing import Iterator

import pytest
import zmq

from mujinzmqclient import zmqdealerclient

# Long enough that the kernel's next SYN retransmit falls well after the server starts answering,
# whether the SYN backoff is linear at first (19 s) or exponential from the start (31 s).
_UNANSWERED_DURATION_S = 16.0

# Connect timeout for the test, much shorter than the gap to the kernel's next retransmit
_TEST_CONNECT_TIMEOUT_MS = 200

# How soon after the server starts answering the queued request must reach it
_MAXIMUM_DELIVERY_DELAY_S = 1.5


@pytest.fixture(name="context")
def _CreateContext() -> Iterator[zmq.Context]:
    context = zmq.Context()
    try:
        yield context
    finally:
        context.destroy(linger=0)


def test_SocketLimitsHowLongAConnectAttemptWaits(context: zmq.Context) -> None:
    client = zmqdealerclient.ZmqDealerClient(url="tcp://127.0.0.1:1", ctx=context)
    try:
        socket = client._EnsureSocket()
        assert socket.getsockopt(zmq.CONNECT_TIMEOUT) == zmqdealerclient.ZmqDealerClient.CONNECT_TIMEOUT_MS
        assert zmqdealerclient.ZmqDealerClient.CONNECT_TIMEOUT_MS > 0
    finally:
        client.Destroy()


def test_RequestQueuedWhileConnectIsUnansweredIsSentOnceServerAnswers(
    context: zmq.Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(zmqdealerclient.ZmqDealerClient, "CONNECT_TIMEOUT_MS", _TEST_CONNECT_TIMEOUT_MS)

    # A listener with a full accept queue drops every further SYN without answering, like an unroutable address.
    # A backlog of 0 queues exactly one connection, which the filler takes and nobody ever accepts.
    listener = pysocket.socket(pysocket.AF_INET, pysocket.SOCK_STREAM)
    listener.setsockopt(pysocket.SOL_SOCKET, pysocket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(0)
    port = listener.getsockname()[1]
    filler = pysocket.create_connection(("127.0.0.1", port), timeout=3)
    # The listener queues the filler once the final ACK of its handshake arrives
    time.sleep(0.1)

    client = zmqdealerclient.ZmqDealerClient(url="tcp://127.0.0.1:%d" % port, ctx=context)
    router = None
    try:
        assert client.Send(b"request") == 0

        # Nothing can arrive while the connect goes unanswered, and abandoning an attempt is not a lost connection
        unansweredDeadline = time.monotonic() + _UNANSWERED_DURATION_S
        while time.monotonic() < unansweredDeadline:
            assert client.Receive(timeout=0.5) is None

        # Serve the same port. Closing the listener resets the filler's queued connection.
        filler.close()
        listener.close()
        router = context.socket(zmq.ROUTER)
        router.setsockopt(zmq.LINGER, 0)
        router.bind("tcp://127.0.0.1:%d" % port)
        answeringTimestamp = time.monotonic()

        assert router.poll(int(_UNANSWERED_DURATION_S * 1000)) != 0, "the queued request never arrived"
        deliveryDelayS = time.monotonic() - answeringTimestamp
        routingId, delimiter, request = router.recv_multipart()
        assert (delimiter, request) == (b"", b"request")
        assert deliveryDelayS < _MAXIMUM_DELIVERY_DELAY_S, (
            "the queued request took %.1f s to arrive after the server started answering" % deliveryDelayS
        )

        # The request went out on the connection it was queued on, so its response comes back
        assert client.GetConnectionGeneration() == 0
        router.send_multipart([routingId, b"", b"response"])
        assert client.Receive(timeout=3) == b"response"
    finally:
        client.Destroy()
        if router is not None:
            router.close(linger=0)
        filler.close()
        listener.close()
