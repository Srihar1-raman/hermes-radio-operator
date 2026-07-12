"""Thin JSON-envelope handlers for Hermes Radio Operator tools."""

import subprocess

from radio_operator.config import (
    MAX_BANDWIDTH_HZ,
    MAX_FREQUENCY_HZ,
    MIN_BANDWIDTH_HZ,
    MIN_FREQUENCY_HZ,
    MODES,
    ConfigError,
    load_config,
)
from radio_operator.results import error_result, success_result
from radio_operator.rigctl import RigctlClient, RigctlError, Tuning
from radio_operator.status import inspect_status


def _not_implemented(tool_name: str) -> str:
    return error_result(
        "not_implemented",
        f"{tool_name} is registered but will be implemented in a later plan.",
    )


def radio_status(args: dict, **kwargs) -> str:
    try:
        config = kwargs.get("config") or load_config()
        data, warnings = inspect_status(
            config,
            client=kwargs.get("client"),
            sdrpp_process_probe=kwargs.get("sdrpp_process_probe"),
            dump1090_process_probe=kwargs.get("dump1090_process_probe"),
            dump1090_http_probe=kwargs.get("dump1090_http_probe"),
            subprocess_runner=kwargs.get("subprocess_runner") or subprocess.run,
        )
        return success_result(data, warnings)
    except ConfigError as exc:
        return error_result("invalid_config", str(exc))
    except Exception:
        return error_result("internal_error", "radio_status failed unexpectedly.")


def sdrpp_tune(args: dict, **kwargs) -> str:
    try:
        config = kwargs.get("config") or load_config()
        client = kwargs.get("client") or RigctlClient(config.rigctl_host, config.rigctl_port)
        frequency = args["frequency_hz"]
        bandwidth = args["bandwidth_hz"]
        mode = args["mode"]
        start_reception = args.get("start_reception", True)
        if isinstance(frequency, bool) or not isinstance(frequency, int) or not MIN_FREQUENCY_HZ <= frequency <= MAX_FREQUENCY_HZ:
            raise ValueError("frequency_hz is outside the supported integer range")
        if isinstance(bandwidth, bool) or not isinstance(bandwidth, int) or not MIN_BANDWIDTH_HZ <= bandwidth <= MAX_BANDWIDTH_HZ:
            raise ValueError("bandwidth_hz is outside the supported integer range")
        if not isinstance(mode, str) or mode.upper() not in MODES:
            raise ValueError("mode is unsupported")
        if not isinstance(start_reception, bool):
            raise ValueError("start_reception must be a boolean")
        requested = Tuning(frequency, mode.upper(), bandwidth)
        observed = client.tune(requested, start_reception=start_reception)
        return success_result(
            {
                "requested": {
                    "frequency_hz": requested.frequency_hz,
                    "mode": requested.mode,
                    "bandwidth_hz": requested.bandwidth_hz,
                },
                "observed": {
                    "frequency_hz": observed.frequency_hz,
                    "mode": observed.mode,
                    "bandwidth_hz": observed.bandwidth_hz,
                },
                "verified": True,
            }
        )
    except ConfigError as exc:
        return error_result("invalid_config", str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        return error_result("invalid_arguments", str(exc))
    except RigctlError as exc:
        return error_result(exc.code, str(exc))
    except Exception:
        return error_result("internal_error", "sdrpp_tune failed unexpectedly.")


def radio_preset(args: dict, **kwargs) -> str:
    try:
        config = kwargs.get("config") or load_config()
        preset = config.presets.get(args["name"])
        if preset is None:
            return error_result("unknown_preset", f"Unknown radio preset: {args.get('name', '')}")
        return sdrpp_tune(
            {
                "frequency_hz": preset.frequency_hz,
                "mode": preset.mode,
                "bandwidth_hz": preset.bandwidth_hz,
                "start_reception": args.get("start_reception", True),
            },
            config=config,
            client=kwargs.get("client"),
        )
    except ConfigError as exc:
        return error_result("invalid_config", str(exc))
    except (KeyError, TypeError) as exc:
        return error_result("invalid_arguments", str(exc))
    except Exception:
        return error_result("internal_error", "radio_preset failed unexpectedly.")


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
