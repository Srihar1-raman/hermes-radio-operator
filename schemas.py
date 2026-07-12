"""Complete JSON schemas for the frozen V1 public tool contract."""

MODES = ["AM", "FM", "NFM", "WFM", "DSB", "USB", "LSB", "CW", "RAW"]
MIN_FREQUENCY_HZ = 100_000
MAX_FREQUENCY_HZ = 2_000_000_000
MIN_BANDWIDTH_HZ = 100
MAX_BANDWIDTH_HZ = 500_000

RADIO_STATUS = {
    "name": "radio_status",
    "description": (
        "Inspect configured SDR++, Rigctl, dump1090, and plugin-owned child "
        "process state without changing radio or process state."
    ),
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}

SDRPP_TUNE = {
    "name": "sdrpp_tune",
    "description": (
        "Tune a locally running SDR++ Rigctl server to an exact frequency, "
        "demodulation mode, and bandwidth, then verify readback."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "frequency_hz": {
                "type": "integer",
                "minimum": MIN_FREQUENCY_HZ,
                "maximum": MAX_FREQUENCY_HZ,
                "description": "Requested receive frequency in integer hertz.",
            },
            "mode": {"type": "string", "enum": MODES},
            "bandwidth_hz": {
                "type": "integer",
                "minimum": MIN_BANDWIDTH_HZ,
                "maximum": MAX_BANDWIDTH_HZ,
                "description": "Requested demodulator bandwidth in integer hertz.",
            },
            "start_reception": {
                "type": "boolean",
                "default": True,
                "description": "Start SDR++ reception before tuning when needed.",
            },
        },
        "required": ["frequency_hz", "mode", "bandwidth_hz"],
        "additionalProperties": False,
    },
}

RADIO_PRESET = {
    "name": "radio_preset",
    "description": "Tune SDR++ using a named preset from the plugin configuration.",
    "parameters": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 128,
                "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]*$",
            },
            "start_reception": {"type": "boolean", "default": True},
        },
        "required": ["name"],
        "additionalProperties": False,
    },
}

RADIO_RECORD = {
    "name": "radio_record",
    "description": (
        "Record a bounded audio snippet through SDR++ and return only after a "
        "new WAV file inside the configured recordings directory is verified."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "duration_seconds": {"type": "integer", "minimum": 1, "maximum": 60},
            "frequency_hz": {
                "type": "integer",
                "minimum": MIN_FREQUENCY_HZ,
                "maximum": MAX_FREQUENCY_HZ,
            },
            "mode": {"type": "string", "enum": MODES},
            "bandwidth_hz": {
                "type": "integer",
                "minimum": MIN_BANDWIDTH_HZ,
                "maximum": MAX_BANDWIDTH_HZ,
            },
            "restore_tuning": {"type": "boolean", "default": True},
        },
        "required": ["duration_seconds"],
        "additionalProperties": False,
    },
}

ADSB_SNAPSHOT = {
    "name": "adsb_snapshot",
    "description": (
        "Return normalized live aircraft observations from a running local "
        "dump1090 endpoint, or safely hand off the single tuner to an explicitly "
        "allowed managed decoder, then restore SDR++ by default."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "observation_seconds": {
                "type": "integer",
                "minimum": 5,
                "maximum": 60,
                "default": 20,
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            "restore_sdrpp": {"type": "boolean", "default": True},
        },
        "additionalProperties": False,
    },
}

ALL_SCHEMAS = (RADIO_STATUS, SDRPP_TUNE, RADIO_PRESET, RADIO_RECORD, ADSB_SNAPSHOT)
