# Plan 006: Install into existing Hermes and pass desktop/Telegram acceptance

> **Executor instructions**: This is installation and verification only. Do not
> patch implementation during live testing; record a failure and return it to
> the owning plan.
>
> **Drift check**: `git status --short --branch && python3 -m pytest -q`
> Expected: only intentional repository changes and a fully green suite.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED — touches live Hermes/gateway and real receiver state
- **Depends on**: Plan 005
- **Category**: integration / release
- **Planned at**: unborn `main`, 2026-07-12; replace with Plan 005 SHA when executed

## Why this matters

V1 is not complete until the user's existing Hermes desktop app and Telegram
gateway discover the standalone plugin and successfully operate the real NESDR.
This plan proves installation, tool selection, cleanup and restoration without
modifying Hermes core or publishing private artifacts.

## Known environment

- Repository: `/Users/s/Documents/hermes project`.
- Hermes CLI: `/Users/s/.local/bin/hermes`.
- Installed source/runtime: `/Users/s/.hermes/hermes-agent` (read-only).
- User plugins: `/Users/s/.hermes/plugins/`.
- SDR++ Rigctl: loopback `4532`, manually proven.
- dump1090: `/Users/s/dump1090/dump1090`, manually proven.
- The existing desktop app and Telegram gateway were running during discovery.

## Scope

Allowed state changes after explicit user confirmation at execution time:

- Create `~/.hermes/plugins/hermes-radio-operator` symlink if absent.
- Enable/disable this plugin through Hermes CLI.
- Add only the documented plugin entry to Hermes `config.yaml`, preserving all
  unrelated settings and never printing secrets.
- Restart the existing Hermes gateway/app through normal user workflow.
- Operate SDR++/dump1090 through implemented tools.
- Create gitignored `test-results/live-acceptance.md`.

Do not overwrite an existing plugin path, edit Hermes source, install packages,
publish/push, commit recordings, expose ports, or kill user-owned processes.

## Steps

1. Re-run the complete automated gate and sensitive-artifact scan.
2. If plugin target is absent, create a symlink from the user plugin directory
   to this repository. If Hermes does not follow it, remove only that symlink
   and use a documented copy excluding `.git`, plans, caches and test results.
3. Run discovery, enable plugin, inspect debug logs for registration errors and
   confirm exactly five tools plus one skill. Check whether Telegram's enabled
   toolset filter includes `radio_operator`; change only documented config after
   showing the user.
4. Restart gateway/app and call `radio_status` from desktop.
5. Save original tuning. Tune an operator-approved broadcast FM station and
   require exact readback; user separately confirms audible reception.
6. Record five seconds; require returned contained non-empty WAV. Do not play,
   transcribe, publish or commit it.
7. Request 20-second ADS-B snapshot. Verify SDR++ releases, dump1090 acquires,
   response is normalized, exact owned child exits and SDR++ restores even with
   zero aircraft.
8. Repeat status, tune and ADS-B prompts from Telegram; confirm natural-language
   tool selection and readable failures.
9. With permission, briefly make Rigctl unavailable and confirm bounded useful
   failure; restore immediately. Do not manufacture process crashes.
10. Confirm no dump1090 child remains, SDR++ is restored, ports are loopback and
    acceptance artifacts are ignored.

## Verification

```bash
/Users/s/.local/bin/hermes plugins list
/Users/s/.local/bin/hermes plugins enable hermes-radio-operator
HERMES_PLUGINS_DEBUG=1 /Users/s/.local/bin/hermes plugins list
python3 -m pytest -q
pgrep -af '/dump1090( |$)' || true
git status --short
git check-ignore test-results/live-acceptance.md
```

Expected: plugin enabled with five tools/one skill; tests pass; no plugin-owned
dump1090 remains; only intended source/docs/plans appear in Git; acceptance file
is ignored.

Record timestamped PASS/FAIL for discovery, desktop status, tune, recording,
ADS-B cleanup/restore, Telegram selection and failure recovery. Never include
secrets, exact private coordinates, WAV contents or unnecessary live aircraft
history.

## Done criteria

- [ ] Existing Hermes app and Telegram gateway use all appropriate V1 tools.
- [ ] No Hermes core file changed.
- [ ] Tune and recording are verified by readback/filesystem evidence.
- [ ] ADS-B works or honestly reports zero aircraft while cleanup/restoration pass.
- [ ] Failures are bounded/actionable and leave hardware usable.
- [ ] No owned decoder process remains and SDR++ ends at saved state.
- [ ] Sanitized acceptance record exists and is ignored by Git.
- [ ] Publication remains a separate explicitly authorized action.

## STOP conditions

- Plugin target already exists or installation would overwrite user data.
- Hermes cannot expose the toolset without undocumented/core edits.
- Rigctl/dump1090 endpoints are non-loopback.
- SDR++ fails to release/reacquire the tuner reliably.
- Cleanup would require killing by name/PID search rather than retained child.
- Recording cannot be uniquely proven or restoration fails.
- Any credential, recording or precise receiver location would enter Git/output.

## Maintenance notes

Failures map back to owning plans: discovery/config → 001; tuning/status → 002;
recording → 003; ADS-B lifecycle → 004; instruction mismatch → 005. Do not fix
them ad hoc in this acceptance plan.
