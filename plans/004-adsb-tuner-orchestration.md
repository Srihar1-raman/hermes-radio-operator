# Plan 004: Add live ADS-B snapshots with safe single-tuner orchestration

> **Executor instructions**: Implement the exact Antirez dump1090 backend and
> single-tuner lifecycle. Do not generalize for readsb or multiple radios.
>
> **Drift check**: `git diff --stat HEAD -- radio_operator/rigctl.py radio_operator/recording.py radio_operator/state.py radio_operator/config.py schemas.py tools.py tests`
> If Plan 002 control or Plan 003 ownership contracts changed, STOP and reconcile.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: HIGH — incorrect ownership/cleanup can strand the user's tuner
- **Depends on**: Plan 003
- **Category**: feature / correctness / security
- **Planned at**: `0f30790`, 2026-07-12

## Why this matters

Live testing proved the valuable system behavior: stop SDR++, let dump1090 own
the same NESDR, read real aircraft from localhost, terminate the exact decoder
process and restore SDR++. This plan makes that transition safe under timeout,
malformed data, cancellation and concurrent requests.

## Verified local source behavior

- Executable: `/Users/s/dump1090/dump1090` from Antirez dump1090.
- Invocation: `dump1090 --interactive --net`.
- HTTP: `http://127.0.0.1:8080/data.json`.
- Observed fields: `hex`, `flight`, `lat`, `lon`, `altitude`, `track`, `speed`.
- Unlike modern readsb JSON, this endpoint omitted `seen` and message count.
- Some terminal aircraft had zero/missing position; those are valid detections
  with unknown location, not coordinates near `(0,0)`.
- One dongle cannot serve SDR++ and dump1090 simultaneously.

## Frozen normalized aircraft

```text
icao, callsign, altitude_ft, speed_kt, latitude, longitude, track_deg
```

Missing values remain null. Trim callsigns. Validate ICAO and numeric ranges.
Only calculate great-circle distance/closest aircraft when receiver coordinates
are configured. Never infer route, type, airline identity, freshness or message
count from absent data.

The public snapshot counts describe the returned, post-limit aircraft list.
`positioned_aircraft_count` counts returned aircraft with latitude and longitude;
`closest_aircraft` is the complete normalized dictionary for the closest returned
aircraft (including `distance_km`) or null with an actionable warning.

## Scope

Create/modify only:

- `radio_operator/adsb.py`, `radio_operator/orchestrator.py`
- `schemas.py`, `tools.py`
- `tests/test_adsb.py`, `tests/test_orchestrator.py`, parity tests

Use standard-library `urllib.request` and `subprocess.Popen` with an argument
list and `shell=False`. No service installation, process-name killing, remote
endpoint, map UI, readsb/tar1090, external enrichment or real network in tests.

## Steps

1. Implement defensive JSON fetching/parsing with connect/read timeout, response
   size cap, list/object/type validation and sanitized errors.
2. Merge observation samples by normalized ICAO, keeping latest non-null fields;
   apply limit only after merge. Include source and UTC start/end timestamps.
3. Add receiver-distance calculation behind validated configured coordinates.
4. Acquire Plan 001's shared coordinator as `adsb`. A concurrent ADS-B or
   recording operation returns `radio_busy`; do not create a second lock.
5. If HTTP is already healthy, treat decoder as user-owned: query but never
   stop it or disturb SDR++ automatically.
6. Otherwise save readable SDR++ state, issue `\stop`, spawn the exact configured
   executable with `['--interactive','--net']`, retain its `Popen` object and
   poll HTTP readiness with a bounded startup timeout.
7. In `finally`, terminate only that exact child, wait, then child-only kill as
   last resort. When requested, restore saved tuning and `\start`. Return cleanup
   and restoration errors even when aircraft data exists.
8. Replace only `adsb_snapshot`; parameters are `observation_seconds` 5–60
   default 20, `limit` 1–50 default 20, `restore_sdrpp=true`.

Original Antirez dump1090 has no bind-address option: `--net` binds its HTTP,
raw and SBS listeners to all interfaces. Managed launch therefore fails closed
by default before touching SDR++. It requires the explicit boolean config opt-in
`allow_legacy_dump1090_all_interfaces: true`, returns a stable security warning,
and is appropriate only on a trusted, firewall-protected network. A user-owned
HTTP service is queried but never stopped; its listener binding cannot be proven
and is also reported as a warning.

## Test plan and verification

Cover exact observed JSON, blank/missing/malformed fields, `(0,0)`, invalid
coordinates, oversized/invalid HTTP, sample merging, optional distance, limit,
user-owned HTTP, child startup/early-exit/readiness timeout, exact-child
terminate, kill fallback, cleanup/restoration on every exception, restoration
failure, concurrent operation rejection and one integration-style orchestration
test using fakes at external boundaries—not mocking the method under test.

```bash
python3 -m pytest -q tests/test_adsb.py tests/test_orchestrator.py \
  tests/test_rigctl.py tests/test_registration.py
python3 -m compileall -q .
git diff --check
```

Expected: all pass without sleep, hardware, dump1090 or network.

## Done criteria

- [x] Normalization preserves unknowns and never fabricates unsupported fields.
- [x] Existing HTTP service is never terminated.
- [x] Only the retained plugin-owned child may be terminated/killed.
- [x] Cleanup and requested SDR++ restoration run in `finally`.
- [x] Hardware operations reject concurrency deterministically.
- [x] Partial observation success cannot hide cleanup/restoration failure.
- [x] Tests cover every lifecycle branch.

## STOP conditions

- Implementation requires parsing interactive ANSI output instead of JSON.
- Safe ownership would require `pkill`, PID-name matching or killing user processes.
- dump1090 needs non-loopback exposure or shell construction.
- SDR++ state cannot be saved/restored through Plan 002.
- A second backend abstraction is proposed without a second implementation.

## Maintenance notes

Add readsb later as a second parser behind this normalized model. Multiple tuners
require explicit device selection and a new ownership design; do not infer them.
