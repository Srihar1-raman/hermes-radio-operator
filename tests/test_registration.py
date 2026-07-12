from __future__ import annotations

import json
from pathlib import Path

import schemas
import tools
from radio_operator import __version__

EXPECTED = {
    "radio_status",
    "sdrpp_tune",
    "radio_preset",
    "radio_record",
    "adsb_snapshot",
}
AUTHOR_PLACEHOLDER = "REPLACE_WITH_OPERATOR_AUTHOR_BEFORE_COMMIT"


class FakeContext:
    def __init__(self):
        self.tools = []
        self.skills = []

    def register_tool(self, **kwargs):
        self.tools.append(kwargs)

    def register_skill(self, name, path, description=""):
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(path)
        self.skills.append((name, path, description))


def manifest_tools():
    # Avoid adding a runtime YAML dependency: this manifest subset is line-oriented.
    lines = Path("plugin.yaml").read_text().splitlines()
    start = lines.index("provides_tools:") + 1
    return {line.strip()[2:] for line in lines[start:] if line.strip().startswith("- ")}


def manifest_scalar(key):
    prefix = f"{key}:"
    line = next(line for line in Path("plugin.yaml").read_text().splitlines() if line.startswith(prefix))
    return line.split(":", 1)[1].strip().strip('"')


def test_manifest_schema_registration_and_handlers_have_exact_parity(plugin_module):
    context = FakeContext()
    plugin_module.register(context)
    registered = {entry["name"] for entry in context.tools}
    schema_names = {schema["name"] for schema in schemas.ALL_SCHEMAS}
    handler_names = {name for name in EXPECTED if callable(getattr(tools, name))}
    assert manifest_tools() == schema_names == registered == handler_names == EXPECTED
    assert {entry["toolset"] for entry in context.tools} == {"radio_operator"}
    assert all(entry["schema"]["name"] == entry["name"] for entry in context.tools)


def test_skill_is_registered_at_namespaced_contract(plugin_module):
    context = FakeContext()
    plugin_module.register(context)
    assert len(context.skills) == 1
    name, path, _description = context.skills[0]
    assert name == "radio-operator"
    assert path.name == "SKILL.md"
    assert path.is_file()
    assert "hermes-radio-operator:radio-operator" == f"hermes-radio-operator:{name}"


def test_later_plan_placeholders_return_not_implemented():
    for name in {"radio_record", "adsb_snapshot"}:
        result = json.loads(getattr(tools, name)({}))
        assert result["ok"] is False
        assert result["error"]["code"] == "not_implemented"
        assert result["warnings"] == []


def test_manifest_author_is_not_placeholder():
    author = manifest_scalar("author")
    assert author
    assert author != AUTHOR_PLACEHOLDER


def test_manifest_and_package_versions_match():
    assert manifest_scalar("version") == __version__


def test_exact_frozen_argument_contracts():
    by_name = {schema["name"]: schema for schema in schemas.ALL_SCHEMAS}
    modes = ["AM", "FM", "NFM", "WFM", "DSB", "USB", "LSB", "CW", "RAW"]

    assert by_name["radio_status"]["parameters"] == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }

    tune = by_name["sdrpp_tune"]["parameters"]
    assert set(tune["properties"]) == {
        "frequency_hz", "mode", "bandwidth_hz", "start_reception"
    }
    assert tune["required"] == ["frequency_hz", "mode", "bandwidth_hz"]
    assert tune["additionalProperties"] is False
    assert tune["properties"]["frequency_hz"]["minimum"] == 100_000
    assert tune["properties"]["frequency_hz"]["maximum"] == 2_000_000_000
    assert tune["properties"]["mode"]["enum"] == modes
    assert tune["properties"]["bandwidth_hz"]["minimum"] == 100
    assert tune["properties"]["bandwidth_hz"]["maximum"] == 500_000
    assert tune["properties"]["start_reception"]["default"] is True

    preset = by_name["radio_preset"]["parameters"]
    assert set(preset["properties"]) == {"name", "start_reception"}
    assert preset["required"] == ["name"]
    assert preset["properties"]["start_reception"]["default"] is True

    record = by_name["radio_record"]["parameters"]
    assert set(record["properties"]) == {
        "duration_seconds", "frequency_hz", "mode", "bandwidth_hz", "restore_tuning"
    }
    assert record["required"] == ["duration_seconds"]
    assert record["additionalProperties"] is False
    assert record["properties"]["duration_seconds"] == {
        "type": "integer", "minimum": 1, "maximum": 60
    }
    assert record["properties"]["frequency_hz"]["minimum"] == 100_000
    assert record["properties"]["frequency_hz"]["maximum"] == 2_000_000_000
    assert record["properties"]["mode"]["enum"] == modes
    assert record["properties"]["bandwidth_hz"]["minimum"] == 100
    assert record["properties"]["bandwidth_hz"]["maximum"] == 500_000
    assert record["properties"]["restore_tuning"]["default"] is True

    adsb = by_name["adsb_snapshot"]["parameters"]
    assert set(adsb["properties"]) == {"observation_seconds", "limit", "restore_sdrpp"}
    assert "required" not in adsb
    assert adsb["additionalProperties"] is False
    assert adsb["properties"]["observation_seconds"] == {
        "type": "integer", "minimum": 5, "maximum": 60, "default": 20
    }
    assert adsb["properties"]["limit"] == {
        "type": "integer", "minimum": 1, "maximum": 50, "default": 20
    }
    assert adsb["properties"]["restore_sdrpp"]["default"] is True


def test_radio_record_rejects_partial_optional_tune_tuple():
    partials = (
        {"frequency_hz": 100_000_000},
        {"mode": "WFM", "bandwidth_hz": 180_000},
        {"frequency_hz": 100_000_000, "bandwidth_hz": 180_000},
    )
    for args in partials:
        result = json.loads(tools.radio_record({"duration_seconds": 5, **args}))
        assert result["ok"] is False
        assert result["error"]["code"] == "invalid_tune_tuple"

    complete = json.loads(
        tools.radio_record(
            {
                "duration_seconds": 5,
                "frequency_hz": 100_000_000,
                "mode": "WFM",
                "bandwidth_hz": 180_000,
            }
        )
    )
    assert complete["error"]["code"] == "not_implemented"
