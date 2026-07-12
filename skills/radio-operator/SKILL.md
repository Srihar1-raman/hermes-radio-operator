---
name: radio-operator
description: Operate Hermes Radio Operator's receive-only SDR++ tuning, verified recording, and ADS-B observation tools safely.
---

# Radio Operator

Use the `radio_operator` toolset for supported receive-only work. Never assist
with transmitting, jamming, spoofing, interference, decryption or evasion of
applicable rules. Do not represent this skill as legal advice.

## Operating sequence

1. Call `radio_status` before a mutation. Report Rigctl/decoder reachability,
   likely active consumer and warnings. Process presence alone does not prove
   tuner ownership.
2. Use `sdrpp_tune` for an explicit frequency/mode/bandwidth or `radio_preset`
   for an operator-configured preset. Frequencies and bandwidths are integer
   hertz. Treat tool readback as observed state; never report requested state as
   success without `verified` readback.
3. Use `radio_record` for a bounded 1–60 second audio WAV. Optional frequency,
   mode and bandwidth must be supplied together. A verified non-empty file
   proves creation only—not intelligibility, signal identity or content.
4. Use `adsb_snapshot` for a bounded live observation. It may query an existing
   endpoint or, only with explicit legacy exposure opt-in, hand the single tuner
   from SDR++ to plugin-owned dump1090 and restore SDR++ afterward.
5. Report warnings, timestamps, cleanup/restoration state and unknown fields.
   Preserve partial observations when cleanup fails.

Do not replace plugin tools with shell commands, GUI automation, arbitrary
process killing or configuration rewriting. The tools own validation, timeout,
serialization, exact-child cleanup and readback.

## Setup and diagnosis

- SDR++: select the intended source and VFO. In **Rigctl Server**, use configured
  loopback host/port, select the Controlled VFO, enable Tuning and start
  listening.
- Recording: configure an SDR++ **Recorder** for audio WAV output, select it as
  Controlled Recorder, enable Recording and make `recordings_dir` match.
- ADS-B: configure an Antirez-compatible `data.json` endpoint. A user-owned
  decoder produces `security.user_owned_decoder_binding_not_verified` because
  its bind address and hardware ownership cannot be proven.
- Managed original Antirez dump1090 is disabled by default: `--net` exposes
  HTTP/raw/SBS ports 8080/30001/30002/30003 by default on all interfaces. A
  custom managed HTTP port replaces default 8080, while the raw/SBS defaults
  remain unless independently configured outside this plugin. Allow it only
  via `allow_legacy_dump1090_all_interfaces` on a trusted, firewall-protected
  network. Recommend a loopback-capable decoder for future replacement.

For `radio_busy`, wait for the current recording/ADS-B operation. For a device
busy error, identify and manually stop the user-owned consumer; never claim the
plugin killed it. For unavailable endpoints, check configuration and status.
After cleanup or restoration errors, surface every warning and ask the operator
to verify SDR++ tuning and reception manually.

## Radio guidance

Choose mode and bandwidth from the known signal type and local band plan; do
not invent a local frequency. Typical categories include AM voice, narrow FM,
wide FM broadcast and USB/LSB, but the operator must supply a locally valid,
lawful receive frequency and suitable bandwidth. If uncertain, explain the
uncertainty rather than guessing.

ADS-B is structured aircraft broadcast data; analog voice reception is audio.
Do not infer an aircraft's route, identity, proximity or freshness from missing
fields. Preserve missing fields as unknown. Distance and closest-aircraft facts
require configured receiver coordinates plus decoded aircraft positions.
Snapshot start/end timestamps bound the observation; they are not per-aircraft
freshness values.

Use a lawful public broadcast for recording demonstrations. Do not republish
captured audio or expose precise private receiver coordinates without authority.

## Unsupported capabilities

Rigctl does not expose SDR++ waterfall/FFT pixels, signal discovery, reliable
signal strength, audio samples/content, gain, volume, squelch, sample rate or
the full GUI. The plugin does not transmit, perform DSP, transcribe audio,
enrich aircraft routes, install software, provide a map, support simultaneous
different-frequency reception on one tuner or guarantee universal SDR support.
