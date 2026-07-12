"""Thin JSON-envelope handlers for Hermes Radio Operator tools."""

import subprocess
import time

if __package__:
    _base = f"{__package__}.radio_operator"
else:
    _base = "radio_operator"

# Hermes loads this file as part of a namespaced plugin package, while the test
# suite also imports it directly. Import through the resolved package in both
# environments so we do not accidentally bind two copies of shared state.
import importlib

_config = importlib.import_module(f"{_base}.config")
_adsb = importlib.import_module(f"{_base}.adsb")
_orchestrator = importlib.import_module(f"{_base}.orchestrator")
_results = importlib.import_module(f"{_base}.results")
_recording = importlib.import_module(f"{_base}.recording")
_rigctl = importlib.import_module(f"{_base}.rigctl")
_state = importlib.import_module(f"{_base}.state")
_status = importlib.import_module(f"{_base}.status")

MAX_BANDWIDTH_HZ = _config.MAX_BANDWIDTH_HZ
MAX_FREQUENCY_HZ = _config.MAX_FREQUENCY_HZ
MIN_BANDWIDTH_HZ = _config.MIN_BANDWIDTH_HZ
MIN_FREQUENCY_HZ = _config.MIN_FREQUENCY_HZ
MODES = _config.MODES
ConfigError = _config.ConfigError
load_config = _config.load_config
AdsbError, utc_now = _adsb.AdsbError, _adsb.utc_now
snapshot_data, take_adsb_snapshot = _orchestrator.snapshot_data, _orchestrator.take_adsb_snapshot
error_result, success_result = _results.error_result, _results.success_result
RecordingError, record_audio = _recording.RecordingError, _recording.record_audio
RigctlClient, RigctlError, Tuning = _rigctl.RigctlClient, _rigctl.RigctlError, _rigctl.Tuning
OperationBusyError, operation_coordinator = _state.OperationBusyError, _state.operation_coordinator
inspect_status = _status.inspect_status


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
    try:
        tune_fields = {"frequency_hz", "mode", "bandwidth_hz"}
        supplied = tune_fields.intersection(args)
        if supplied and supplied != tune_fields:
            return error_result(
                "invalid_tune_tuple",
                "frequency_hz, mode, and bandwidth_hz must be supplied together or all omitted.",
            )
        config = kwargs.get("config") or load_config()
        client = kwargs.get("client") or RigctlClient(config.rigctl_host, config.rigctl_port)
        requested = None
        if supplied:
            frequency = args["frequency_hz"]
            bandwidth = args["bandwidth_hz"]
            mode = args["mode"]
            if isinstance(frequency, bool) or not isinstance(frequency, int) or not MIN_FREQUENCY_HZ <= frequency <= MAX_FREQUENCY_HZ:
                raise ValueError("frequency_hz is outside the supported integer range")
            if isinstance(bandwidth, bool) or not isinstance(bandwidth, int) or not MIN_BANDWIDTH_HZ <= bandwidth <= MAX_BANDWIDTH_HZ:
                raise ValueError("bandwidth_hz is outside the supported integer range")
            if not isinstance(mode, str) or mode.upper() not in MODES:
                raise ValueError("mode is unsupported")
            requested = Tuning(frequency, mode.upper(), bandwidth)
        result = record_audio(
            client=client,
            recordings_dir=config.recordings_dir,
            duration_seconds=args["duration_seconds"],
            requested_tuning=requested,
            restore_tuning=args.get("restore_tuning", True),
            coordinator=kwargs.get("coordinator") or operation_coordinator,
            sleeper=kwargs.get("sleeper") or time.sleep,
            monotonic=kwargs.get("monotonic") or time.monotonic,
            settle_seconds=kwargs.get("settle_seconds", 1.0),
            settle_interval=kwargs.get("settle_interval", 0.1),
        )
        return success_result({
            "path": str(result.path),
            "size_bytes": result.size_bytes,
            "duration_seconds": result.duration_seconds,
            "recorded_tuning": {
                "frequency_hz": result.recorded_tuning.frequency_hz,
                "mode": result.recorded_tuning.mode,
                "bandwidth_hz": result.recorded_tuning.bandwidth_hz,
            },
            "restored_tuning": None if result.restored_tuning is None else {
                "frequency_hz": result.restored_tuning.frequency_hz,
                "mode": result.restored_tuning.mode,
                "bandwidth_hz": result.restored_tuning.bandwidth_hz,
            },
            "verified": True,
        })
    except ConfigError as exc:
        return error_result("invalid_config", str(exc))
    except OperationBusyError as exc:
        return error_result(exc.code, str(exc))
    except RecordingError as exc:
        return error_result(exc.code, str(exc), list(exc.warnings))
    except RigctlError as exc:
        return error_result(exc.code, str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        return error_result("invalid_arguments", str(exc))
    except Exception:
        return error_result("internal_error", "radio_record failed unexpectedly.")


def adsb_snapshot(args: dict, **kwargs) -> str:
    try:
        config = kwargs.get("config") or load_config()
        client = kwargs.get("client") or RigctlClient(config.rigctl_host, config.rigctl_port)
        result = take_adsb_snapshot(
            client=client,
            dump1090_path=config.dump1090_path,
            http_url=config.dump1090_http_url,
            receiver_latitude=config.receiver.latitude,
            receiver_longitude=config.receiver.longitude,
            observation_seconds=args.get("observation_seconds", 20),
            limit=args.get("limit", 20),
            restore_sdrpp=args.get("restore_sdrpp", True),
            allow_legacy_dump1090_all_interfaces=(
                config.allow_legacy_dump1090_all_interfaces
            ),
            coordinator=kwargs.get("coordinator") or operation_coordinator,
            fetcher=kwargs.get("fetcher"),
            popen=kwargs.get("popen") or subprocess.Popen,
            sleeper=kwargs.get("sleeper") or time.sleep,
            monotonic=kwargs.get("monotonic") or time.monotonic,
            clock=kwargs.get("clock") or utc_now,
            startup_timeout=kwargs.get("startup_timeout", 5.0),
            poll_interval=kwargs.get("poll_interval", 0.25),
            observation_interval=kwargs.get("observation_interval", 1.0),
            child_wait_timeout=kwargs.get("child_wait_timeout", 2.0),
        )
        return success_result(snapshot_data(result), list(result.warnings))
    except ConfigError as exc:
        return error_result("invalid_config", str(exc))
    except OperationBusyError as exc:
        return error_result(exc.code, str(exc))
    except AdsbError as exc:
        return error_result(
            exc.code,
            str(exc),
            list(exc.warnings),
            getattr(exc, "partial_data", None),
        )
    except RigctlError as exc:
        return error_result(exc.code, str(exc))
    except (TypeError, ValueError) as exc:
        return error_result("invalid_arguments", str(exc))
    except Exception:
        return error_result("internal_error", "adsb_snapshot failed unexpectedly.")
