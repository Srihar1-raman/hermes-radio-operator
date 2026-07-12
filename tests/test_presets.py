import json

from radio_operator.config import Preset, RadioConfig
from radio_operator.rigctl import Tuning
from tools import radio_preset, sdrpp_tune


class Client:
    def __init__(self):
        self.requests = []

    def tune(self, tuning, *, start_reception=True):
        self.requests.append((tuning, start_reception))
        mode = "FM" if tuning.mode == "NFM" else tuning.mode
        return Tuning(tuning.frequency_hz, mode, tuning.bandwidth_hz)


def test_preset_reuses_tune_service_and_returns_verified_envelope():
    client = Client()
    config = RadioConfig(presets={"local.fm": Preset(102_600_000, "WFM", 180_000)})
    payload = json.loads(radio_preset({"name": "local.fm", "start_reception": False}, config=config, client=client))
    assert payload["ok"] is True
    assert payload["data"]["verified"] is True
    assert client.requests == [(Tuning(102_600_000, "WFM", 180_000), False)]


def test_unknown_preset_and_invalid_arguments_are_structured_errors():
    payload = json.loads(radio_preset({"name": "missing"}, config=RadioConfig(), client=Client()))
    assert payload["error"]["code"] == "unknown_preset"
    payload = json.loads(sdrpp_tune({}, config=RadioConfig(), client=Client()))
    assert payload["error"]["code"] == "invalid_arguments"


def test_nfm_requested_and_fm_observed_are_explicit():
    payload = json.loads(sdrpp_tune(
        {"frequency_hz": 100_000_000, "mode": "NFM", "bandwidth_hz": 12_500},
        config=RadioConfig(), client=Client(),
    ))
    assert payload["data"]["requested"]["mode"] == "NFM"
    assert payload["data"]["observed"]["mode"] == "FM"
    assert payload["data"]["verified"] is True


def test_tune_handler_enforces_schema_constraints_when_called_directly():
    invalid = (
        {"frequency_hz": True, "mode": "AM", "bandwidth_hz": 10_000},
        {"frequency_hz": 99_999, "mode": "AM", "bandwidth_hz": 10_000},
        {"frequency_hz": 100_000_000, "mode": "INVALID", "bandwidth_hz": 10_000},
        {"frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 99},
        {"frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 10_000, "start_reception": 1},
    )
    for args in invalid:
        payload = json.loads(sdrpp_tune(args, config=RadioConfig(), client=Client()))
        assert payload["error"]["code"] == "invalid_arguments"
