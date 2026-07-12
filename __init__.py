"""Hermes Radio Operator plugin registration."""

from pathlib import Path

if __package__:
    from . import schemas, tools
else:  # Direct source-tree import used by the local test runner.
    import schemas
    import tools


TOOLSET = "radio_operator"
TOOL_BINDINGS = (
    ("radio_status", schemas.RADIO_STATUS, tools.radio_status),
    ("sdrpp_tune", schemas.SDRPP_TUNE, tools.sdrpp_tune),
    ("radio_preset", schemas.RADIO_PRESET, tools.radio_preset),
    ("radio_record", schemas.RADIO_RECORD, tools.radio_record),
    ("adsb_snapshot", schemas.ADSB_SNAPSHOT, tools.adsb_snapshot),
)


def register(ctx) -> None:
    """Register the frozen V1 tool surface and bundled operating skill."""
    for name, schema, handler in TOOL_BINDINGS:
        ctx.register_tool(
            name=name,
            toolset=TOOLSET,
            schema=schema,
            handler=handler,
        )

    ctx.register_skill(
        "radio-operator",
        Path(__file__).parent / "skills" / "radio-operator" / "SKILL.md",
        description="Operate supported receive-only radio tools safely.",
    )
