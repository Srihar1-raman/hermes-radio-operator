"""Plan 001 placeholder handlers for the frozen V1 tools."""

from radio_operator.results import error_result


def _not_implemented(tool_name: str) -> str:
    return error_result(
        "not_implemented",
        f"{tool_name} is registered but will be implemented in a later plan.",
    )


def radio_status(args: dict, **kwargs) -> str:
    return _not_implemented("radio_status")


def sdrpp_tune(args: dict, **kwargs) -> str:
    return _not_implemented("sdrpp_tune")


def radio_preset(args: dict, **kwargs) -> str:
    return _not_implemented("radio_preset")


def radio_record(args: dict, **kwargs) -> str:
    tune_fields = {"frequency_hz", "mode", "bandwidth_hz"}
    supplied = tune_fields.intersection(args)
    if supplied and supplied != tune_fields:
        return error_result(
            "invalid_tune_tuple",
            "frequency_hz, mode, and bandwidth_hz must be supplied together or all omitted.",
        )
    return _not_implemented("radio_record")


def adsb_snapshot(args: dict, **kwargs) -> str:
    return _not_implemented("adsb_snapshot")
