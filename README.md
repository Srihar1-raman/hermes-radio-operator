# Hermes Radio Operator

Hermes Radio Operator is a standalone, receive-only Hermes plugin for basic
SDR++ control and structured live ADS-B observations. Version 0.1.0 currently
contains the frozen plugin contracts and safe configuration foundation; radio
adapters are implemented in subsequent plans.

## V1 contract

- `radio_status`
- `sdrpp_tune`
- `radio_preset`
- `radio_record`
- `adsb_snapshot`

The plugin never transmits. It does not claim waterfall, spectrum, or audio
understanding. Full installation, configuration, operating guidance, and demo
instructions are completed in Plan 005.
