import json

from radio_operator.config import RadioConfig
from radio_operator.rigctl import RigctlUnavailable, Tuning
from radio_operator.status import inspect_status
from tools import radio_status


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


def test_status_is_observational_and_reports_uncertainty():
    client = Client(Tuning(102_600_000, "WFM", 180_000))
    data, warnings = inspect_status(
        RadioConfig(), client=client,
        sdrpp_process_probe=lambda: True,
        dump1090_process_probe=lambda: False,
        dump1090_http_probe=lambda: False,
    )
    assert client.calls == 1
    assert data["sdrpp"]["tuning"]["frequency_hz"] == 102_600_000
    assert data["active_consumer"] == "unknown"
    assert any("cannot be proven" in warning for warning in warnings)


def test_status_handler_returns_json_when_rigctl_unavailable():
    payload = json.loads(
        radio_status(
            {}, config=RadioConfig(), client=Client(error=RigctlUnavailable("offline")),
            dump1090_http_probe=lambda: True,
        )
    )
    assert payload["ok"] is True
    assert payload["data"]["sdrpp"]["rigctl_reachable"] is False
    assert payload["data"]["dump1090"]["http_reachable"] is True
    assert "offline" in payload["warnings"]
