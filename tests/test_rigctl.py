from __future__ import annotations

import socket
import threading
import time
from contextlib import contextmanager

import pytest

from radio_operator.rigctl import (
    RigctlClient,
    RigctlProtocolError,
    RigctlTimeout,
    RigctlUnavailable,
    RigctlVerificationError,
    Tuning,
)


class FakeRigctl:
    def __init__(self, responses, *, fragment=False, delay=0.0):
        self.responses = list(responses)
        self.fragment = fragment
        self.delay = delay
        self.commands = []
        self.errors = []
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _run(self):
        try:
            for response in self.responses:
                connection, _ = self.listener.accept()
                with connection:
                    command = b""
                    while not command.endswith(b"\n"):
                        command += connection.recv(1024)
                    self.commands.append(command.decode().strip())
                    if self.delay:
                        time.sleep(self.delay)
                    if response is not None:
                        parts = [response[i : i + 1] for i in range(len(response))] if self.fragment else [response]
                        for part in parts:
                            connection.sendall(part)
        except Exception as exc:
            self.errors.append(exc)
        finally:
            self.listener.close()

    def finish(self):
        self.thread.join(2)
        assert not self.thread.is_alive()
        assert not self.errors


@contextmanager
def server(responses, **kwargs):
    instance = FakeRigctl(responses, **kwargs).start()
    try:
        yield instance
    finally:
        instance.finish()


@pytest.mark.parametrize(
    "requested,responses,expected_mode",
    [
        (Tuning(102_600_000, "WFM", 180_000), [None, b"RPRT 0\n", b"RPRT 0\n", b"102600000\n", b"WFM\n180000\n"], "WFM"),
        (Tuning(124_550_000, "AM", 10_000), [None, b"RPRT 0\n", b"RPRT 0\n", b"124550000\n", b"AM\n10000\n"], "AM"),
        (Tuning(100_000_000, "NFM", 12_500), [None, b"RPRT 0\n", b"RPRT 0\n", b"100000000\n", b"FM\n12500\n"], "FM"),
    ],
)
def test_verified_tuning_round_trip(requested, responses, expected_mode):
    with server(responses, fragment=True) as fake:
        observed = RigctlClient("127.0.0.1", fake.port).tune(requested)
        assert observed.mode == expected_mode
        assert fake.commands[0] == r"\start"
    assert len(fake.commands) == 5


def test_start_and_stop_do_not_wait_for_response():
    with server([None, None]) as fake:
        client = RigctlClient("127.0.0.1", fake.port, timeout=0.1)
        client.start_reception()
        client.stop_reception()
    # Assert after context cleanup joins the fake server thread. Both Rigctl
    # calls intentionally return before the server has processed the command.
    assert fake.commands == [r"\start", r"\stop"]


def test_public_recorder_commands_require_exact_acknowledgement():
    class ExchangeClient(RigctlClient):
        def __init__(self, responses):
            super().__init__("127.0.0.1", 4532)
            self.responses = iter(responses)
            self.commands = []

        def _exchange(self, command, *, lines=1, expect_response=True):
            self.commands.append((command, lines, expect_response))
            return next(self.responses)

    client = ExchangeClient([["RPRT 0"], ["RPRT 0"]])
    client.start_recording()
    client.stop_recording()
    assert client.commands == [
        (r"\recorder_start", 1, True),
        (r"\recorder_stop", 1, True),
    ]

    rejected = ExchangeClient([["RPRT 1"]])
    with pytest.raises(RigctlProtocolError):
        rejected.start_recording()


def test_protocol_rejection_and_malformed_responses():
    with server([b"RPRT 1\n"]) as fake:
        with pytest.raises(RigctlProtocolError, match="rejected"):
            RigctlClient("127.0.0.1", fake.port)._ack("F 100000000")
    with server([b"not-a-number\n", b"AM\n10000\n"]) as fake:
        with pytest.raises(RigctlProtocolError, match="numeric"):
            RigctlClient("127.0.0.1", fake.port).get_tuning()


def test_oversized_timeout_refusal_and_readback_mismatch():
    with server([b"x" * 20]) as fake:
        with pytest.raises(RigctlProtocolError, match="safety limit"):
            RigctlClient("127.0.0.1", fake.port, max_response=10)._exchange("f")
    with server([b"1\n"], delay=0.2) as fake:
        with pytest.raises(RigctlTimeout):
            RigctlClient("127.0.0.1", fake.port, timeout=0.05)._exchange("f")
    temporary = socket.socket()
    temporary.bind(("127.0.0.1", 0))
    unused_port = temporary.getsockname()[1]
    temporary.close()
    with pytest.raises(RigctlUnavailable):
        RigctlClient("127.0.0.1", unused_port, timeout=0.05).get_tuning()
    responses = [b"RPRT 0\n", b"RPRT 0\n", b"2\n", b"AM\n10000\n"]
    with server(responses) as fake:
        with pytest.raises(RigctlVerificationError):
            RigctlClient("127.0.0.1", fake.port).tune(Tuning(1, "AM", 10_000), start_reception=False)


def test_concurrent_mutations_are_serialized():
    first = [None, b"RPRT 0\n", b"RPRT 0\n", b"100000000\n", b"WFM\n180000\n"]
    second = [None, b"RPRT 0\n", b"RPRT 0\n", b"124550000\n", b"AM\n10000\n"]
    with server(first + second, delay=0.005) as fake:
        clients = [RigctlClient("127.0.0.1", fake.port), RigctlClient("127.0.0.1", fake.port)]
        errors = []
        def run(client, tuning):
            try:
                client.tune(tuning)
            except Exception as exc:
                errors.append(exc)
        threads = [
            threading.Thread(target=run, args=(clients[0], Tuning(100_000_000, "WFM", 180_000))),
            threading.Thread(target=run, args=(clients[1], Tuning(124_550_000, "AM", 10_000))),
        ]
        threads[0].start()
        time.sleep(0.01)
        threads[1].start()
        for thread in threads: thread.join()
    assert not errors
    assert fake.commands[:5] == [r"\start", "F 100000000", "M WFM 180000", "f", "m"]
    assert fake.commands[5] == r"\start"
