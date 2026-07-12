import re
from pathlib import Path

import schemas


README = Path("README.md").read_text()
SKILL = Path("skills/radio-operator/SKILL.md").read_text()
EXAMPLE = Path("examples/config.yaml").read_text()
TOOL_NAMES = {
    "radio_status",
    "sdrpp_tune",
    "radio_preset",
    "radio_record",
    "adsb_snapshot",
}
CONFIG_KEYS = {
    "rigctl_host",
    "rigctl_port",
    "dump1090_path",
    "dump1090_http_url",
    "allow_legacy_dump1090_all_interfaces",
    "recordings_dir",
    "receiver",
    "presets",
}


def test_public_tools_and_namespaced_skill_are_documented_consistently():
    schema_names = {schema["name"] for schema in schemas.ALL_SCHEMAS}
    assert schema_names == TOOL_NAMES
    for tool in TOOL_NAMES:
        assert tool in README
        assert tool in SKILL
    assert 'skill_view(name="hermes-radio-operator:radio-operator")' in README


def test_complete_generic_config_is_documented_without_local_material():
    for key in CONFIG_KEYS:
        assert key in README
        assert key in EXAMPLE
    assert "fm_example" in README and "fm_example" in EXAMPLE
    assert "/absolute/path/to/" in EXAMPLE
    # Keep the repository-wide sensitive scan useful by not embedding its exact
    # needles in this test file.
    forbidden = (
        "/" + "Users/",
        "Del" + "hi",
        "124" + ".55",
        "AIC" + "281",
        "AIC" + "2362",
    )
    assert not any(item in README + SKILL + EXAMPLE for item in forbidden)


def test_example_uses_actual_hermes_plugin_enablement_shape():
    # The plugin id belongs in plugins.enabled. An `enabled` key nested under
    # plugins.entries.<id> is ignored by Hermes.
    assert re.search(
        r"(?m)^plugins:\n  enabled:\n    - hermes-radio-operator\n  entries:\n"
        r"    hermes-radio-operator:\n      config:\n",
        EXAMPLE,
    )
    assert not re.search(
        r"(?m)^    hermes-radio-operator:\n      enabled:",
        EXAMPLE,
    )
    assert re.search(
        r"(?m)^plugins:\n  enabled:\n    - hermes-radio-operator\n  entries:\n"
        r"    hermes-radio-operator:\n      config:\n",
        README,
    )


def test_legacy_dump1090_exposure_is_prominent_and_fail_closed():
    combined = README + SKILL
    for port in ("8080", "30001", "30002", "30003"):
        assert port in combined
    assert "all interfaces" in combined
    assert "fails closed by default" in README
    assert "trusted, firewall-protected network" in combined
    assert "security.user_owned_decoder_binding_not_verified" in combined
    assert "loopback-capable decoder" in combined
    architecture = README.split("## Architecture", 1)[1].split(
        "The plugin supplies", 1
    )[0]
    assert "client connects to 127.0.0.1" in architecture
    assert "server may listen on every interface" in architecture
    assert "disabled by default" in architecture
    assert "ports 8080/30001/30002/30003 by default" in SKILL
    assert "custom managed HTTP port replaces default 8080" in SKILL


def test_documented_gateway_restart_command_matches_hermes_cli():
    assert "hermes gateway restart" in README


def test_capability_and_recovery_boundaries_are_explicit():
    combined = (README + SKILL).lower()
    for phrase in (
        "receive-only",
        "one tuner",
        "waterfall",
        "requested state",
        "observed state",
        "restoration",
    ):
        assert phrase in combined
    assert "wav" in combined and "proves creation" in combined
    for prohibited in ("transmit", "jamming", "spoofing", "decryption"):
        assert prohibited in combined


def test_schema_descriptions_are_sufficient_for_tool_choice_without_skill():
    descriptions = {schema["name"]: schema["description"] for schema in schemas.ALL_SCHEMAS}
    assert "without changing" in descriptions["radio_status"]
    assert "verify readback" in descriptions["sdrpp_tune"]
    assert "named preset" in descriptions["radio_preset"]
    assert "new WAV file" in descriptions["radio_record"]
    assert "aircraft observations" in descriptions["adsb_snapshot"]
    assert "running local" in descriptions["adsb_snapshot"]
    assert "restore SDR++" in descriptions["adsb_snapshot"]
