from __future__ import annotations

from pathlib import Path

import pytest

from radio_operator.config import ConfigError, load_config
from radio_operator.results import error_result, success_result


def root(config=None):
    return {"plugins": {"entries": {"hermes-radio-operator": {"config": config or {}}}}}


def test_missing_config_uses_safe_defaults_and_warnings():
    config = load_config({})
    assert config.rigctl_host == "127.0.0.1"
    assert config.rigctl_port == 4532
    assert config.dump1090_path is None
    assert config.allow_legacy_dump1090_all_interfaces is False
    assert config.recordings_dir is None
    assert len(config.warnings) == 2


def test_valid_complete_config(tmp_path: Path):
    executable = tmp_path / "dump1090"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    config = load_config(
        root(
            {
                "rigctl_host": "127.0.0.1",
                "rigctl_port": 4532,
                "dump1090_path": str(executable),
                "dump1090_http_url": "http://[::1]:8080/data.json",
                "allow_legacy_dump1090_all_interfaces": True,
                "recordings_dir": str(recordings),
                "receiver": {"latitude": 45.0, "longitude": -90.0},
                "presets": {
                    "local_fm": {
                        "frequency_hz": 102_600_000,
                        "mode": "nfm",
                        "bandwidth_hz": 180_000,
                    }
                },
            }
        )
    )
    assert config.dump1090_path == executable
    assert config.allow_legacy_dump1090_all_interfaces is True
    assert config.recordings_dir == recordings
    assert config.receiver.latitude == 45.0
    assert config.presets["local_fm"].mode == "NFM"
    assert config.warnings == ()


@pytest.mark.parametrize(
    "config, message",
    [
        ({"rigctl_host": "192.168.1.2"}, "loopback"),
        ({"rigctl_host": "localhost"}, "not a hostname"),
        ({"rigctl_port": True}, "rigctl_port"),
        ({"rigctl_port": 70000}, "rigctl_port"),
        ({"dump1090_http_url": "https://127.0.0.1/data.json"}, "plain loopback HTTP"),
        ({"dump1090_http_url": "http://example.com/data.json"}, "loopback"),
        ({"allow_legacy_dump1090_all_interfaces": "yes"}, "must be a boolean"),
        ({"dump1090_path": "relative/dump1090"}, "absolute path"),
        ({"dump1090_path": "/definitely/missing/dump1090"}, "does not exist"),
        ({"recordings_dir": "relative/recordings"}, "absolute path"),
        ({"recordings_dir": "/definitely/missing/recordings"}, "does not exist"),
        ({"receiver": {"latitude": 10}}, "both be set"),
        ({"receiver": {"latitude": 91, "longitude": 0}}, "latitude"),
        ({"receiver": {"latitude": 0, "longitude": -181}}, "longitude"),
        ({"unknown": 1}, "Unknown"),
    ],
)
def test_invalid_config_fails_closed(config, message):
    with pytest.raises(ConfigError, match=message):
        load_config(root(config))


def test_malformed_plugin_config_fails_closed():
    with pytest.raises(ConfigError, match="must be a mapping"):
        load_config({"plugins": {"entries": {"hermes-radio-operator": {"config": []}}}})


@pytest.mark.parametrize(
    "preset",
    [
        {"frequency_hz": 100, "mode": "AM"},
        {"frequency_hz": True, "mode": "AM", "bandwidth_hz": 10_000},
        {"frequency_hz": 100, "mode": "INVALID", "bandwidth_hz": 10_000},
        {"frequency_hz": 100, "mode": "AM", "bandwidth_hz": 0},
        {"frequency_hz": 99_999, "mode": "AM", "bandwidth_hz": 10_000},
        {"frequency_hz": 2_000_000_001, "mode": "AM", "bandwidth_hz": 10_000},
        {"frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 99},
        {"frequency_hz": 100_000_000, "mode": "AM", "bandwidth_hz": 500_001},
    ],
)
def test_malformed_preset_fails_closed(preset):
    with pytest.raises(ConfigError, match="preset"):
        load_config(root({"presets": {"bad": preset}}))


def test_malformed_preset_name_fails_closed():
    with pytest.raises(ConfigError, match="preset names"):
        load_config(
            root(
                {
                    "presets": {
                        "bad name": {
                            "frequency_hz": 100,
                            "mode": "AM",
                            "bandwidth_hz": 10,
                        }
                    }
                }
            )
        )


def test_result_envelopes_are_json_strings():
    import json

    success = json.loads(success_result({"value": 1}, ["notice"]))
    failure = json.loads(error_result("bad_input", "Fix it."))
    assert success == {"ok": True, "data": {"value": 1}, "warnings": ["notice"]}
    assert failure == {
        "ok": False,
        "error": {"code": "bad_input", "message": "Fix it."},
        "warnings": [],
    }
