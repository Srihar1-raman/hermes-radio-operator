# Plan 001: Bootstrap the standalone plugin and freeze its V1 contracts

> **Executor instructions**: Execute only this plan. Run every verification.
> Stop on a STOP condition; do not implement Rigctl, recording or dump1090 yet.
>
> **Drift check**: `git status --short --branch && find . -maxdepth 2 -type f -not -path './.git/*' -print | sort`
> Expected: unborn `main`, `plans/**`, and a harmless pre-existing `.DS_Store`.
> Anything else overlapping Scope is a STOP condition. Ignore, do not delete,
> `.DS_Store`.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW
- **Depends on**: none
- **Category**: direction / DX
- **Planned at**: unborn `main`, 2026-07-12

## Why this matters

Hermes already provides the right extension surface; the risk is contract drift
between manifest, schemas, handlers, configuration and later adapters. This plan
creates a standalone, testable skeleton and freezes the five V1 tool contracts
before hardware logic is written.

## Evidence and conventions

- Official local guide:
  `/Users/s/.hermes/hermes-agent/website/docs/developer-guide/plugins/index.md`.
- Registration API:
  `/Users/s/.hermes/hermes-agent/hermes_cli/plugins.py:389` and `:1196`.
- Compact exemplar:
  `/Users/s/.hermes/hermes-agent/plugins/spotify/__init__.py:56`.
- User plugins require `plugin.yaml`, `__init__.py`, explicit enablement, handler
  signature `handler(args: dict, **kwargs) -> str`, JSON-string results and
  `ctx.register_skill()` for namespaced bundled skills.
- Hermes policy requires third-party integrations to ship standalone, not in
  its core repository.

## Frozen V1 public contract

Exactly these tools under toolset `radio_operator`:

| Tool | Purpose |
|---|---|
| `radio_status` | Read-only SDR++/Rigctl/dump1090/plugin-owned-child status |
| `sdrpp_tune` | Set frequency, mode and bandwidth with exact readback |
| `radio_preset` | Resolve a user-configured preset and use the same tune service |
| `radio_record` | Record 1–60 seconds and prove a new contained WAV exists |
| `adsb_snapshot` | Safely hand off one tuner and return normalized live aircraft |

Every result uses one envelope:

```json
{"ok":true,"data":{},"warnings":[]}
```

or

```json
{"ok":false,"error":{"code":"stable_snake_case","message":"actionable text"},"warnings":[]}
```

Behavioral config lives under
`plugins.entries.hermes-radio-operator.config` in Hermes `config.yaml`:

```yaml
rigctl_host: "127.0.0.1"
rigctl_port: 4532
dump1090_path: "/absolute/path/to/dump1090"
dump1090_http_url: "http://127.0.0.1:8080/data.json"
recordings_dir: "/absolute/path/to/sdrpp/recordings"
receiver: {latitude: null, longitude: null}
presets: {}
```

Reject non-loopback endpoints, invalid types/ranges, executable/path mistakes
and malformed presets. Do not mutate config or use `.env`.

## Scope

Create only:

- `plugin.yaml`, `__init__.py`, `schemas.py`, `tools.py`
- `radio_operator/__init__.py`, `radio_operator/config.py`,
  `radio_operator/results.py`, `radio_operator/state.py`
- `skills/radio-operator/SKILL.md` (valid minimal placeholder describing V1;
  Plan 005 completes it)
- `tests/conftest.py`, `tests/test_config.py`, `tests/test_state.py`,
  `tests/test_registration.py`
- `pyproject.toml`, `.gitignore`, `LICENSE`, `README.md` (skeleton only)
- `examples/config.yaml`

Do not touch installed Hermes, SDR++, dump1090 or user configuration. Do not
create a nested repository, remote, symlink or implementation adapter.

## Steps

1. Create an MIT-licensed Python repository with pytest restricted to `tests/`.
   Runtime code must use only the standard library and installed Hermes APIs.
2. Write `plugin.yaml`: name `hermes-radio-operator`, version `0.1.0`, kind
   `standalone`, concise receive-only description and exactly five tools. Ask
   the operator for author/handle if unknown; do not invent it.
3. Implement strict read-only config loading with safe defaults and warnings.
   Import Hermes config lazily so unit tests can inject dictionaries.
4. Implement one shared non-blocking hardware-operation coordinator in
   `radio_operator/state.py`. It identifies the owner (`recording` or `adsb`),
   rejects competitors with `radio_busy`, and releases in a context-manager
   `finally` path. It contains no radio logic.
5. Define complete JSON schemas for the five frozen contracts. Handlers remain
   thin `not_implemented` envelopes in this plan; they must never report success.
6. Register the five tools and skill. Test manifest/schema/registration parity
   with a fake context.
7. Add ignore rules for `.DS_Store`, recordings, IQ/raw media, logs, caches, `.env`, local
   acceptance evidence and build artifacts.
8. After all verification passes, review the staged file list and create the
   repository's baseline commit with message
   `chore: bootstrap Hermes Radio Operator plugin`. Include the plans and
   skeleton, but no local config or runtime artifact. Do not add a remote or
   push. Record the resulting short SHA in `plans/README.md`; executors of Plans
   002–006 replace their provisional planned-at marker with the actual preceding
   plan SHA before editing.

## Verification and tests

Cover valid/missing/malformed config, loopback enforcement, coordinates, preset
shape, JSON envelope serialization, manifest parity and skill-path existence.

```bash
python3 -m pytest -q tests/test_config.py tests/test_state.py tests/test_registration.py
python3 -m compileall -q .
git diff --check
git status --short
```

Expected: all tests pass, compile/diff checks exit 0, and five handlers return
explicit `not_implemented` errors. Before the baseline commit, status lists only
the intended Scope and plan files; afterward it is clean.

## Done criteria

- [ ] Manifest, schemas and registration contain exactly the same five names.
- [ ] Plugin skill resolves as `hermes-radio-operator:radio-operator`.
- [ ] Invalid/non-loopback config fails closed with actionable errors.
- [ ] Recording and ADS-B share one tested operation-coordinator contract.
- [ ] No runtime third-party dependency or hardware call exists.
- [ ] No local path, coordinate, secret, recording or log is tracked.
- [ ] Verification commands pass.
- [ ] Baseline commit exists locally; no remote or push was created.

## STOP conditions

- Installed Hermes signatures differ from cited APIs.
- Existing files overlap Scope or a plugin path would be overwritten.
- Config access requires a Hermes core edit or secret/environment variable.
- Any test attempts real hardware/network access.

## Maintenance notes

Plans 002–004 may replace only their corresponding placeholder handlers. New
tools or config keys require an explicit contract revision and parity tests.
