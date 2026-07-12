# Plan 003: Add bounded SDR++ audio recording with filesystem proof

> **Executor instructions**: Implement only recording. Reuse Plan 002's Rigctl
> adapter and do not weaken verification because Rigctl returned `RPRT 0`.
>
> **Drift check**: `git diff --stat HEAD -- radio_operator/rigctl.py radio_operator/config.py schemas.py tools.py tests`
> Contract or adapter drift is a STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED — cleanup and file attribution are correctness boundaries
- **Depends on**: Plan 002
- **Category**: feature / correctness / privacy
- **Planned at**: unborn `main`, 2026-07-12; replace with Plan 002 SHA when executed

## Why this matters

The live recorder accepted remote commands and created a valid 48 kHz, 16-bit
stereo WAV, but the first broad file search missed it. This proves command
acknowledgement alone is insufficient. V1 must locate and validate the exact new
file, stop recording on every exit path and avoid escaping the configured folder.

## Verified behavior and contract

- Rigctl commands: `\recorder_start` and `\recorder_stop`, both observed as
  `RPRT 0` when Recorder was selected and recording enabled.
- SDR++ default output is `<SDR++ root>/recordings`; filenames are generated at
  runtime and must not be predicted.
- Tool `radio_record` accepts `duration_seconds` 1–60; optional all-or-none
  tune tuple; `restore_tuning=true` by default.
- Success requires exactly one new, non-empty, regular `.wav` resolved inside
  the configured recordings directory.

## Scope

Create/modify only:

- `radio_operator/recording.py`
- `schemas.py`, `tools.py`
- `tests/test_recording.py`, relevant parity tests
- `.gitignore` only if a recording exclusion is missing

Do not play, analyze, transcribe, publish or commit audio. Do not edit SDR++
Recorder configuration. No real sleeping or filesystem outside temporary test
directories in automated tests.

## Steps

1. Validate duration, complete tune tuple and a configured existing recordings
   directory. Resolve it once as the containment root.
2. Save readable tuning state; optionally tune through Plan 002 and verify.
3. Snapshot existing WAV identity/metadata without following escaped symlinks.
4. Start recording, wait using injected monotonic clock/sleeper, and always send
   stop in `finally`, including cancellation/error paths.
5. Diff the directory after the writer settles for a short bounded interval.
   Validate regular file, resolved containment and positive size.
6. On zero/multiple candidates, return an unverified error plus sanitized
   candidate metadata. Never choose the newest file heuristically.
7. Acquire Plan 001's shared coordinator as `recording`; competing recording or
   ADS-B work receives `radio_busy`. Release it in `finally`.
8. Restore saved tuning in `finally` when requested. Report restoration failure
   separately even if recording succeeded.
9. Replace only the `radio_record` placeholder handler.

## Test plan and verification

Inject Rigctl, clock and sleeper. Cover success, no file after `RPRT 0`, empty
file, multiple files, pre-existing modified file, wrong extension, symlink
escape, start failure, exception during wait, mandatory stop, restoration on all
branches, restoration failure, tune tuple validation and coordinator contention
between recording and ADS-B.

```bash
python3 -m pytest -q tests/test_recording.py tests/test_rigctl.py \
  tests/test_registration.py
python3 -m compileall -q .
git diff --check
```

Expected: all pass quickly without real waiting or hardware.

## Done criteria

- [ ] Success returns absolute path, size, duration and tuning facts.
- [ ] `RPRT 0` without a proven WAV is an error.
- [ ] Stop and requested restoration execute on every branch.
- [ ] Paths cannot escape the configured folder.
- [ ] Concurrent recording is rejected deterministically.
- [ ] No audio artifact is tracked by Git.

## STOP conditions

- Verification requires predicting SDR++ filenames or scanning the whole home directory.
- Cleanup/restoration cannot be guaranteed in `finally`.
- Implementation needs SDR++ config mutation, GUI automation or audio parsing.
- Any test writes outside a temporary directory.

## Maintenance notes

This tool proves file creation, not audible or semantic content. Keep that
distinction in schemas, README and future reviews.
