# Hermes Radio Operator

Hermes Radio Operator is a standalone, receive-only Hermes plugin that gives an
agent a small, verified control surface for SDR++ and structured ADS-B
observations from dump1090. It controls proven local tools; it does not perform
DSP, understand audio, or inspect SDR++'s waterfall.

## Architecture

```text
Hermes (desktop or Telegram)
        |
        v
Hermes Radio Operator
  |-- Rigctl over loopback --> SDR++ --> RTL-SDR
  `-- client connects to 127.0.0.1 --> dump1090 -'
      (legacy server may still bind every interface)
          one tuner; one active consumer
```

The HTTP client is loopback-only, but original Antirez dump1090 `--net` is
not: its server may listen on every interface. Managed launch therefore remains
disabled by default; read the critical network warning before enabling it.

The plugin supplies five tools and a namespaced operating skill:

| Capability | V1 support |
|---|---|
| Inspect SDR++, Rigctl, dump1090 and likely tuner ownership | `radio_status` |
| Tune SDR++ and verify frequency/mode/bandwidth readback | `sdrpp_tune` |
| Apply a configured SDR++ preset | `radio_preset` |
| Record 1–60 seconds and verify one new non-empty WAV | `radio_record` |
| Query a running dump1090 or perform a managed single-tuner ADS-B handoff | `adsb_snapshot` |
| Transmit, jam, spoof, decrypt or interfere | **Not supported** |
| Read waterfall/FFT, signal strength, volume, squelch, gain or audio content | **Not supported** |
| Identify routes, infer missing aircraft fields or prove recording content | **Not supported** |

## Prerequisites

- Hermes Agent with standalone plugin support.
- Python 3.11 or newer in the Hermes runtime.
- SDR++ with its **Rigctl Server** module enabled for `127.0.0.1:4532`.
- A supported receive-only SDR. V1 is tested around a single RTL-SDR-class
  tuner; it does not claim universal hardware support.
- For recording: an SDR++ **Recorder** instance configured for audio WAV output.
- For ADS-B: original Antirez dump1090 with `data.json`, or a compatible
  user-owned local HTTP endpoint. V1's managed process arguments target the
  original Antirez build only.

## Install and enable

Place the complete repository at:

```text
~/.hermes/plugins/hermes-radio-operator
```

For development, that path may be a symlink to the checkout. Then enable it:

```bash
hermes plugins enable hermes-radio-operator
hermes plugins list
```

Copy the complete `plugins` block from
[`examples/config.yaml`](examples/config.yaml) into `~/.hermes/config.yaml` and
replace the placeholders. After enabling or changing the plugin, restart an
installed gateway service from a shell outside the gateway:

```bash
hermes gateway restart
```

Restart the desktop app separately if that is the active Hermes process. To
disable the plugin:

```bash
hermes plugins disable hermes-radio-operator
```

The bundled skill is namespaced and is not guaranteed to appear in the global
skill index. Its instructions can be loaded explicitly with:

```text
skill_view(name="hermes-radio-operator:radio-operator")
```

Tool schemas are intentionally self-contained so Hermes can select the tools
without first loading the skill.

## Configuration

```yaml
plugins:
  enabled:
    - hermes-radio-operator
  entries:
    hermes-radio-operator:
      config:
        rigctl_host: "127.0.0.1"
        rigctl_port: 4532
        dump1090_path: "/absolute/path/to/dump1090"
        dump1090_http_url: "http://127.0.0.1:8080/data.json"
        allow_legacy_dump1090_all_interfaces: false
        recordings_dir: "/absolute/path/to/sdrpp/recordings"
        receiver:
          latitude: null
          longitude: null
        presets:
          fm_example:
            frequency_hz: 100000000
            mode: WFM
            bandwidth_hz: 180000
```

`fm_example` is only a format example. Replace its frequency with a locally
valid broadcast frequency; the plugin does not ship or invent regional
frequency data. Frequencies and bandwidths are integer hertz. Receiver
coordinates are optional; without both values the plugin cannot calculate the
closest aircraft. Do not publish precise private receiver coordinates.

All control and configured HTTP endpoints must be numeric loopback addresses.
Paths must be absolute and already exist. The plugin never installs programs,
rewrites SDR++ configuration or creates directories silently.

### Critical legacy dump1090 network warning

> **Original Antirez dump1090 `--net` binds its HTTP, raw and SBS listeners on
> all network interfaces: ports 8080, 30001, 30002 and 30003 by default. A URL
> containing `127.0.0.1` does not make those listeners loopback-only.**

For that reason, managed dump1090 launch **fails closed by default**. Setting
`allow_legacy_dump1090_all_interfaces: true` is an explicit opt-in and should be
used only on a trusted, firewall-protected network after you understand the
exposure. When the plugin queries a decoder process it did not start, it emits
`security.user_owned_decoder_binding_not_verified` because it cannot verify the
server's bind address.

A decoder that can bind every service to loopback is the recommended future
replacement. V1 does not install, migrate to, or claim support for one.

## SDR++ setup

1. Connect the receive-only SDR and select its source in SDR++.
2. Add/open **Rigctl Server**, select the intended **Controlled VFO**, enable
   **Tuning**, use `127.0.0.1` and port `4532`, then start listening.
3. For recording, add/open **Recorder**, configure audio WAV output and its
   directory, then select that Recorder under Rigctl Server and enable
   **Recording**. Set `recordings_dir` to the same directory.
4. Ask Hermes to run `radio_status` before changing state.

The Rigctl interface can tune, read frequency/mode/bandwidth, start/stop
reception and start/stop the selected Recorder. It cannot expose waterfall/FFT
pixels, audio samples, audio meaning, signal power, gain, volume or squelch.

## ADS-B and one-tuner behavior

An already-running user-owned endpoint is queried without stopping SDR++;
because the plugin cannot prove what hardware or bind address that process uses,
the result includes a security warning. If no endpoint is reachable and managed
launch is explicitly allowed, the plugin saves SDR++ tuning, stops reception,
starts the exact configured dump1090 child, observes for 5–60 seconds, stops
only that child, restores tuning and restarts reception by default.

One tuner cannot normally serve SDR++ and dump1090 at different frequencies at
the same time. Recording and managed ADS-B operations therefore share a
non-blocking ownership coordinator and may return `radio_busy`. Restoration and
cleanup failures are reported; success is never inferred from a requested
action alone.

Aircraft output preserves unknown values as `null`. Callsign, altitude, speed,
position and track are observations, not route or identity proof. `(0, 0)` from
the legacy decoder is treated as missing position. Each snapshot includes start
and end timestamps. Distance/`closest_aircraft` requires configured receiver
coordinates and decoded aircraft positions.

## Prompts

The same requests work in Hermes desktop chat or through a configured Telegram
gateway:

```text
Check the radio status and tell me what needs setup.
Tune SDR++ to 100.0 MHz WFM with 180 kHz bandwidth and verify it.
Apply my fm_example preset.
Record 10 seconds at the current tuning and return the verified WAV path.
Take a 20-second ADS-B snapshot, then restore SDR++ and summarize only observed facts.
Explain the difference between broadcast voice and ADS-B data.
```

Use a locally valid receive frequency rather than copying the example blindly.

## Troubleshooting

| Error/warning | Meaning and recovery |
|---|---|
| `invalid_config` | Fix the named config key/path; paths must exist and endpoints must be loopback. |
| `invalid_arguments` / `invalid_tune_tuple` | Use integer hertz and provide frequency, mode and bandwidth together where required. |
| `rigctl_unavailable` / `rigctl_timeout` | Start SDR++ Rigctl Server on the configured loopback port; check firewall and port. |
| `rigctl_protocol_error` / `verification_failed` | Confirm the controlled VFO and supported mode; retry status before mutation. |
| `unknown_preset` | Add the exact preset name under plugin config and restart Hermes. |
| `recording_not_configured` | Configure the SDR++ Recorder, controlled Recorder and matching existing directory. |
| `recording_unverified` | Check Recorder output type/path; a run must create exactly one new non-empty WAV. |
| `recording_cleanup_failed` | Recorder stop or tuning restoration failed; inspect warnings and SDR++ state manually. |
| `radio_busy` | Wait for the current recording or ADS-B operation to finish; do not kill unrelated processes. |
| `adsb_unavailable` | Start/check the configured endpoint, antenna and decoder, or review managed-launch requirements. |
| `adsb_invalid_response` | The endpoint is not returning the bounded Antirez-compatible aircraft list. |
| `legacy_dump1090_exposure_not_allowed` | Managed launch refused the all-interface legacy server. Keep it off, or opt in only on a trusted firewall-protected network. |
| `adsb_cleanup_failed` | Child cleanup or SDR++ restoration was incomplete; preserve partial data/warnings and inspect state. |
| `security.user_owned_decoder_binding_not_verified` | The plugin did not start the decoder and cannot verify its network binding. |
| `internal_error` | A sanitized unexpected failure occurred; run status and inspect local Hermes logs. |

If the SDR reports “device busy,” stop the other user-owned radio consumer
manually. The plugin never kills a process it did not start. After any failed
restoration, verify SDR++ frequency/mode/bandwidth and restart reception
manually before continuing.

## Honest three-minute demo

Prepare SDR++, Rigctl and Recorder beforehand. Use a locally valid FM station;
do not use the placeholder as a claim about local availability.

1. **Status (20 s):** “Check radio status.” Show Rigctl reachability, observed
   tuning and likely consumer; explain that status does not mutate anything.
2. **Tune (30 s):** request the local FM frequency in WFM with an appropriate
   bandwidth. Show requested and observed readback and the visible SDR++ change.
3. **Record (40 s):** request a bounded 10-second recording. Show the returned
   contained path, non-zero byte size and `verified: true`. State that this
   proves file creation—not intelligibility or content.
4. **ADS-B (70 s):** request a 20-second snapshot with restoration. If using
   managed legacy dump1090, disclose the trusted-network opt-in before the demo.
   Show timestamps, aircraft count, missing fields and restoration result. Do
   not invent routes or identities. If no aircraft appear, report the honest
   empty observation rather than substituting stored data.
5. **Explain (20 s):** ask Hermes to contrast analog voice reception with
   structured ADS-B broadcasts and restate the single-tuner limitation.

## Safety, privacy and legal boundary

This project is receive-only. Do not use it to transmit, jam, spoof, interfere,
decrypt protected communications or evade applicable rules. Recording can
capture private or regulated content; use a lawful public broadcast for demos,
do not republish recordings without authorization, and treat aircraft/location
data responsibly. Radio and recording rules vary by jurisdiction. This project
does not provide legal advice or permission.

## Tests

From the repository root with Python 3.11+ and pytest available:

```bash
python3 -m pytest -q
python3 -m compileall -q .
git diff --check
```

Tests use fake Rigctl/HTTP/process/filesystem boundaries; they do not tune real
hardware or launch user programs. Live installation and Telegram acceptance are
separate Plan 006 work.

## V1 limitations and possible future work

V1 supports one local SDR++ Rigctl controller and Antirez-compatible ADS-B JSON.
It has no GUI automation, map, DSP, spectrum scan, audio transcription,
automatic setup, remote radio control, multi-tuner scheduling or universal SDR
abstraction. A loopback-capable decoder backend, additional proven controllers
or carefully bounded spectrum observations may be evaluated later; none is a
commitment or part of V1 acceptance.
