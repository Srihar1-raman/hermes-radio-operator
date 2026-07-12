"""Small, bounded client for SDR++'s loopback Rigctl Server."""

from __future__ import annotations

import socket
from dataclasses import dataclass
from threading import Lock

PROTOCOL_MODES = frozenset({"AM", "FM", "WFM", "DSB", "USB", "CW", "LSB", "RAW"})
MODE_ALIASES = {"NFM": "FM"}
_MUTATION_LOCK = Lock()


class RigctlError(RuntimeError):
    code = "rigctl_error"


class RigctlUnavailable(RigctlError):
    code = "rigctl_unavailable"


class RigctlTimeout(RigctlError):
    code = "rigctl_timeout"


class RigctlProtocolError(RigctlError):
    code = "rigctl_protocol_error"


class RigctlVerificationError(RigctlError):
    code = "verification_failed"


@dataclass(frozen=True)
class Tuning:
    frequency_hz: int
    mode: str
    bandwidth_hz: int


class RigctlClient:
    """One-command-per-connection client with strict response bounds."""

    def __init__(self, host: str, port: int, *, timeout: float = 1.0, max_response: int = 4096):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.max_response = max_response

    def _connect(self) -> socket.socket:
        try:
            connection = socket.create_connection((self.host, self.port), self.timeout)
            connection.settimeout(self.timeout)
            return connection
        except socket.timeout as exc:
            raise RigctlTimeout("Timed out connecting to SDR++ Rigctl Server.") from exc
        except OSError as exc:
            raise RigctlUnavailable("SDR++ Rigctl Server is not reachable.") from exc

    def _exchange(self, command: str, *, lines: int = 1, expect_response: bool = True) -> list[str]:
        try:
            with self._connect() as connection:
                connection.sendall((command + "\n").encode("ascii"))
                if not expect_response:
                    return []
                data = bytearray()
                while data.count(b"\n") < lines:
                    chunk = connection.recv(min(1024, self.max_response + 1 - len(data)))
                    if not chunk:
                        raise RigctlProtocolError("Rigctl closed before a complete response.")
                    data.extend(chunk)
                    if len(data) > self.max_response:
                        raise RigctlProtocolError("Rigctl response exceeded the safety limit.")
        except socket.timeout as exc:
            raise RigctlTimeout("Timed out waiting for an SDR++ Rigctl response.") from exc
        except RigctlError:
            raise
        except OSError as exc:
            raise RigctlUnavailable("SDR++ Rigctl communication failed.") from exc
        try:
            decoded = data.decode("ascii")
        except UnicodeDecodeError as exc:
            raise RigctlProtocolError("Rigctl returned non-ASCII data.") from exc
        result = decoded.splitlines()
        if len(result) != lines or any(not item.strip() for item in result):
            raise RigctlProtocolError("Rigctl returned a malformed response.")
        return result

    def _ack(self, command: str) -> None:
        response = self._exchange(command)
        if response != ["RPRT 0"]:
            raise RigctlProtocolError(f"Rigctl rejected the command: {response[0]}")

    def get_tuning(self) -> Tuning:
        frequency = self._exchange("f")[0]
        mode, bandwidth = self._exchange("m", lines=2)
        try:
            frequency_hz = int(frequency)
            bandwidth_hz = int(bandwidth)
        except ValueError as exc:
            raise RigctlProtocolError("Rigctl tuning response was not numeric.") from exc
        if frequency_hz < 0 or bandwidth_hz < 0 or mode not in PROTOCOL_MODES:
            raise RigctlProtocolError("Rigctl tuning response contained unsupported values.")
        return Tuning(frequency_hz, mode, bandwidth_hz)

    def start_reception(self) -> None:
        self._exchange(r"\start", expect_response=False)

    def stop_reception(self) -> None:
        self._exchange(r"\stop", expect_response=False)

    def start_recording(self) -> None:
        """Start the configured SDR++ recorder and require acknowledgement."""
        self._ack(r"\recorder_start")

    def stop_recording(self) -> None:
        """Stop the configured SDR++ recorder and require acknowledgement."""
        self._ack(r"\recorder_stop")

    def tune(self, requested: Tuning, *, start_reception: bool = True) -> Tuning:
        protocol_mode = MODE_ALIASES.get(requested.mode, requested.mode)
        if protocol_mode not in PROTOCOL_MODES:
            raise ValueError(f"Unsupported mode: {requested.mode}")
        expected = Tuning(requested.frequency_hz, protocol_mode, requested.bandwidth_hz)
        with _MUTATION_LOCK:
            if start_reception:
                self.start_reception()
            self._ack(f"F {expected.frequency_hz}")
            self._ack(f"M {expected.mode} {expected.bandwidth_hz}")
            observed = self.get_tuning()
            if observed != expected:
                raise RigctlVerificationError(
                    f"SDR++ readback did not match the requested tuning: {observed!r}."
                )
            return observed
