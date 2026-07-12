# Plan 002: Implement verified SDR++ status, tuning and presets

> **Executor instructions**: Read Plan 001's frozen contracts, implement only
> SDR++ control, and keep all tests hardware-free.
>
> **Drift check**: `git diff --stat HEAD -- plugin.yaml __init__.py schemas.py tools.py radio_operator tests`
> Compare registration/config contracts to Plan 001; mismatch is a STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED — SDR++ warns its Rigctl command handler is not thread-safe
- **Depends on**: Plan 001
- **Category**: feature / correctness
- **Planned at**: `9b2c73e` (Plan 001 metadata HEAD), 2026-07-12

## Why this matters

Live tests proved remote frequency, mode, bandwidth, stop/start and readback.
This plan turns that proof into the deterministic control foundation reused by
recording and ADS-B restoration. It must verify observed state rather than equate
a sent command with success.

## Verified protocol

SDR++ v1.2.1 Rigctl Server listens on loopback port 4532. Proven commands:

```text
f -> frequency Hz
m -> mode newline bandwidth
F 102600000 -> RPRT 0
M WFM 180000 -> RPRT 0
F 124550000 / M AM 10000 -> RPRT 0
\start and \stop -> no response body
```

Modes: `FM`, `WFM`, `AM`, `DSB`, `USB`, `CW`, `LSB`, `RAW`; accept user-facing
`NFM` as alias for protocol `FM`. Rigctl does not expose waterfall, FFT, audio,
volume, squelch, gain, AGC, sample rate or arbitrary UI state.

## Required behavior

- `radio_status`: finish within three seconds; report process detection,
  reachability, observed tuning, dump1090 HTTP reachability, plugin-owned child
  status, evidence-based `active_consumer` and warnings. Never mutate state.
- `sdrpp_tune`: integer `frequency_hz` 100 kHz–2 GHz; enum mode; integer
  bandwidth 100–500 kHz; optional `start_reception=true`. Serialize the whole
  start/mutate/readback transaction. Require both `RPRT 0` and exact fresh
  readback; return requested and observed values.
- `radio_preset`: load a named config preset containing exactly frequency, mode
  and bandwidth; call the same internal tune service, not another model tool.

## Scope

Create/modify only:

- `radio_operator/rigctl.py`, `radio_operator/status.py`
- `schemas.py`, `tools.py`
- `tests/test_rigctl.py`, `tests/test_status.py`, `tests/test_presets.py`
- Plan 001 parity tests if required by implemented handlers

No process orchestration, recording, shell commands, GUI automation, hardware
tests, Hermes config edits or new dependencies.

## Steps

1. Implement a synchronous client with `socket.create_connection`, newline
   framing, bounded connect/read timeouts and explicit maximum response size.
2. Parse fragmented TCP responses correctly. Distinguish no-response commands,
   `RPRT 0`, protocol error, malformed response, refusal and timeout.
3. Protect mutation/readback sequences with one process-local lock. Do not hold
   it during unrelated status checks longer than necessary.
4. Implement status using injected process/HTTP probes. Report uncertainty;
   process-name matching alone cannot prove tuner ownership.
5. Implement tuning validation, command sequence and exact readback. Never claim
   the user can hear a station.
6. Implement strict preset resolution and reuse the tune service.
7. Replace only the three corresponding placeholder handlers with thin JSON
   envelope adapters.

## Test plan and verification

Use a local fake TCP server, not mocks of the parser itself. Cover WFM/AM
round-trips, NFM alias, fragmented reads, no-response start/stop, `RPRT 1`,
oversized/malformed response, timeout, refusal, mismatch readback, concurrent
mutations (serialized), non-mutating status and invalid presets.

```bash
python3 -m pytest -q tests/test_config.py tests/test_registration.py \
  tests/test_rigctl.py tests/test_status.py tests/test_presets.py
python3 -m compileall -q .
git diff --check
```

Expected: all pass without SDR++ or hardware.

## Done criteria

- [x] Three tools implement their frozen contracts and always return JSON strings.
- [x] `verified:true` appears only after exact readback.
- [x] Mutations serialize and all sockets/timeouts close deterministically.
- [x] Status separates observation from inference.
- [x] Unsupported SDR++ capabilities are absent from schemas.
- [x] Full Plan 001 tests still pass.

## STOP conditions

- Protocol behavior contradicts the verified source/live responses.
- Correctness requires Hamlib, `nc`, shell interpolation or GUI automation.
- Status cannot remain read-only or bounded.
- A required change breaks Plan 001's five-tool/config contract.

## Maintenance notes

Recording and ADS-B restoration must consume this adapter rather than duplicate
TCP code. Keep serialization even if light manual tests appear stable.

## Completion record

- Initial implementation: `7a29aa5`
- Independent-review contract hardening: `c2a9cd3`
- Verification after review: 62 targeted tests and 65 full-suite tests passed;
  compileall and diff checks passed without live radio or runtime access.
