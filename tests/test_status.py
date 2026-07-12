import json
import subprocess
import threading

import pytest

from radio_operator import __version__
from radio_operator.config import RadioConfig
from radio_operator.rigctl import RigctlUnavailable, Tuning
from radio_operator.state import operation_coordinator
from radio_operator.status import (
    NETWORK_PROBE_TIMEOUT,
    PROCESS_PROBE_TIMEOUT,
    _consumer,
    inspect_status,
    process_probe,
)
from tools import radio_preset, radio_status, sdrpp_tune


class Client:
    def __init__(self, tuning=None, error=None):
        self.tuning = tuning
        self.error = error
        self.calls = 0

    def get_tuning(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.tuning


def inspect(client=None, *, sdrpp=True, dump=False, http=False):
    return inspect_status(
        RadioConfig(rigctl_host="127.0.0.1", rigctl_port=4532),
        client=client or Client(Tuning(102_600_000, "WFM", 180_000)),
        sdrpp_process_probe=lambda: sdrpp,
        dump1090_process_probe=lambda: dump,
        dump1090_http_probe=lambda: http,
    )


def test_status_metadata_is_present_and_observations_do_not_mutate():
    client = Client(Tuning(102_600_000, "WFM", 180_000))
    data, warnings = inspect(client)
    assert client.calls == 1
    assert data["plugin_version"] == __version__
    assert data["sdrpp"]["rigctl_host"] == "127.0.0.1"
    assert data["sdrpp"]["rigctl_port"] == 4532
    assert data["sdrpp"]["tuning"]["frequency_hz"] == 102_600_000
    assert data["active_consumer"] == "sdrpp"
    assert not any("cannot be proven" in warning for warning in warnings)


def test_status_probes_run_concurrently_and_bounds_fit_three_seconds():
    barrier = threading.Barrier(4, timeout=1)
    class BarrierClient:
        def get_tuning(self):
            barrier.wait()
            return Tuning(102_600_000, "WFM", 180_000)
    def probe(value):
        def run():
            barrier.wait()
            return value
        return run
    data, _ = inspect_status(
        RadioConfig(), client=BarrierClient(),
        sdrpp_process_probe=probe(True), dump1090_process_probe=probe(False),
        dump1090_http_probe=probe(False),
    )
    assert data["active_consumer"] == "sdrpp"
    # Rigctl performs at most two sequential network exchanges; process aliases
    # perform at most two sequential probes. Both branches remain below 3 s.
    assert 2 * NETWORK_PROBE_TIMEOUT < 3
    assert 2 * PROCESS_PROBE_TIMEOUT < 3


@pytest.mark.parametrize(
    "owner,rigctl,sdrpp,dump,http,expected",
    [
        ("recording", False, False, True, True, "sdrpp"),
        ("adsb", True, True, False, False, "dump1090"),
        (None, False, False, True, True, "dump1090"),
        (None, True, True, False, False, "sdrpp"),
        (None, False, False, False, False, "none"),
        (None, True, True, True, True, "unknown"),
        (None, False, None, False, False, "unknown"),
        (None, False, True, True, False, "unknown"),
    ],
)
def test_active_consumer_decision_table(owner, rigctl, sdrpp, dump, http, expected):
    warnings = []
    result = _consumer(
        owner, rigctl=rigctl, sdrpp_process=sdrpp,
        dump_process=dump, dump_http=http, warnings=warnings,
    )
    assert result == expected
    assert result in {"sdrpp", "dump1090", "unknown", "none"}
    if result == "unknown":
        assert warnings


def test_shared_operation_owner_is_strong_evidence():
    with operation_coordinator.acquire("recording"):
        data, _ = inspect(Client(error=RigctlUnavailable("offline")), sdrpp=False, dump=False, http=False)
        assert data["active_consumer"] == "sdrpp"
    with operation_coordinator.acquire("adsb"):
        data, _ = inspect(Client(error=RigctlUnavailable("offline")), sdrpp=False, dump=False, http=False)
        assert data["active_consumer"] == "dump1090"


def test_default_process_probe_uses_exact_argv_without_shell():
    calls = []
    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0 if argv[-1] == "SDR++" else 1)
    data, _ = inspect_status(
        RadioConfig(), client=Client(error=RigctlUnavailable("offline")),
        dump1090_http_probe=lambda: False, subprocess_runner=runner,
    )
    assert data["sdrpp"]["process_detected"] is True
    assert data["dump1090"]["process_detected"] is False
    assert [call[0] for call in calls] == [["pgrep", "-x", "SDR++"], ["pgrep", "-x", "dump1090"]]
    assert all(call[1]["shell"] is False and call[1]["timeout"] == 0.25 for call in calls)


@pytest.mark.parametrize("exception", [FileNotFoundError(), subprocess.TimeoutExpired("pgrep", 0.25)])
def test_unavailable_default_process_probe_is_unknown(exception):
    def runner(*args, **kwargs):
        raise exception
    assert process_probe(("SDR++",), runner=runner) is None
    data, warnings = inspect_status(
        RadioConfig(), client=Client(error=RigctlUnavailable("offline")),
        dump1090_http_probe=lambda: False, subprocess_runner=runner,
    )
    assert data["sdrpp"]["process_detected"] is None
    assert any("probe is unavailable" in warning for warning in warnings)


def test_injected_probe_errors_become_unknown_without_breaking_json():
    def broken():
        raise RuntimeError("private path /tmp/secret")
    payload = json.loads(radio_status(
        {}, config=RadioConfig(), client=Client(error=RigctlUnavailable("offline")),
        sdrpp_process_probe=broken, dump1090_process_probe=lambda: False,
        dump1090_http_probe=lambda: False,
    ))
    assert payload["ok"] is True
    assert payload["data"]["sdrpp"]["process_detected"] is None
    assert "/tmp/secret" not in json.dumps(payload)


class UnexpectedClient:
    def get_tuning(self):
        raise RuntimeError("private /Users/name/file")

    def tune(self, *args, **kwargs):
        raise RuntimeError("private /Users/name/file")


def test_all_implemented_handlers_sanitize_unexpected_errors():
    status = json.loads(radio_status(
        {}, config=RadioConfig(), client=UnexpectedClient(),
        sdrpp_process_probe=lambda: False, dump1090_process_probe=lambda: False,
        dump1090_http_probe=lambda: False,
    ))
    tune = json.loads(sdrpp_tune(
        {"frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 10_000},
        config=RadioConfig(), client=UnexpectedClient(),
    ))
    preset = json.loads(radio_preset(
        {"name": "x"}, config=RadioConfig(presets={"x": type("Bad", (), {
            "frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 10_000
        })()}), client=UnexpectedClient(),
    ))
    for payload in (status, tune, preset):
        assert payload["error"]["code"] == "internal_error"
        assert "/Users/name" not in json.dumps(payload)


def test_status_handler_returns_json_when_rigctl_unavailable():
    payload = json.loads(radio_status(
        {}, config=RadioConfig(), client=Client(error=RigctlUnavailable("offline")),
        sdrpp_process_probe=lambda: False, dump1090_process_probe=lambda: False,
        dump1090_http_probe=lambda: True,
    ))
    assert payload["ok"] is True
    assert payload["data"]["sdrpp"]["rigctl_reachable"] is False
    assert payload["data"]["active_consumer"] == "dump1090"
    assert "offline" in payload["warnings"]
