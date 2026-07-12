# Plan 005: Complete the operating skill, documentation and demo contract

> **Executor instructions**: Document only implemented and tested behavior from
> Plans 001–004. Do not add code features to make prose sound better.
>
> **Drift check**: `git diff --stat HEAD -- plugin.yaml schemas.py tools.py radio_operator tests`
> Run the full tests before writing; failures or schema drift are a STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW, with HIGH reputational cost if capabilities are overstated
- **Depends on**: Plans 003 and 004
- **Category**: docs / product / safety
- **Planned at**: Plan 004 metadata `c855419`, 2026-07-12
- **Status**: DONE (`150f170`, review fix `3c6e02b`)

## Why this matters

The plugin must be usable by Hermes without this conversation and credible to
hackathon judges. The skill teaches setup, tool choice, interpretation and
recovery; the README gives humans reproducible installation and a short demo.
Neither may imply universal SDR support or capabilities Rigctl cannot provide.

## Scope

Modify only:

- `skills/radio-operator/SKILL.md`
- `README.md`, `examples/config.yaml`
- schemas only to correct a demonstrably inaccurate description (no parameters
  or behavior changes)
- tests for skill/README required-content checks

No runtime feature, website, map, screenshot fabrication, package installer,
regional frequency catalog, legal conclusion or upstream submission.

## Required skill content

- Receive-only boundary and refusal of transmit/jamming/spoofing/decryption.
- Detect/setup SDR++, Rigctl Server, controlled VFO, Recorder and dump1090.
- One-tuner ownership and safe mode switching.
- Use status before mutation; requested vs observed state.
- General mode/bandwidth guidance without inventing local frequencies.
- ADS-B versus voice, missing fields, timestamp and observation vs inference.
- Recording privacy caution; a WAV proves creation, not content.
- Recovery for device busy, unavailable endpoints and failed restoration.
- Explicit unsupported SDR++ capabilities.
- Use plugin tools; do not duplicate implementation as shell recipes.

Because plugin skills are namespaced and not automatically listed in Hermes'
global skill index, schemas must remain sufficient for automatic tool choice;
README may show explicit `skill_view('hermes-radio-operator:radio-operator')`.

## Required README content

1. Honest pitch and architecture diagram.
2. Supported/unsupported table.
3. Prerequisites and standalone installation into `~/.hermes/plugins`.
4. Enable/disable and gateway restart.
5. Complete placeholder `config.yaml`; no real username/coordinates.
6. SDR++ Rigctl/Recorder setup and dump1090 one-tuner behavior. Prominently
   state that original Antirez dump1090 `--net` exposes HTTP/raw/SBS ports
   8080/30001/30002/30003 on all interfaces, managed launch fails closed by
   default, opt-in is only for a trusted firewall-protected network, and a
   loopback-capable decoder is the recommended future replacement.
7. Desktop and Telegram prompt examples.
8. Troubleshooting matrix tied to stable error codes.
9. Receive-only safety/privacy/legal disclaimer without legal advice.
10. Automated test commands.
11. Three-minute demo: status → FM tune/readback → bounded recording → ADS-B
    snapshot/restore → explanation.
12. V1 limitations and a short, explicitly noncommittal future section.

## Steps

1. Run full tests and extract the actual public schemas/error codes.
2. Replace the placeholder skill with concise operating instructions.
3. Complete README and generic example config. Use `fm_example` only as a
   placeholder and tell users to choose a locally valid frequency.
4. Add lightweight tests/lint assertions that five tool names, namespaced skill,
   config keys and critical limitations appear consistently.
5. Scan for local/sensitive/demo-specific material.

## Verification

```bash
python3 -m pytest -q
python3 -m compileall -q .
git diff --check
rg -n '/Users/s|AIC281|AIC2362|Delhi|124\.55' --glob '!plans/**' .
rg -n -i 'transmit|waterfall|one.*tuner|loopback|restore' README.md skills/radio-operator/SKILL.md
```

Expected: tests/compile/diff pass; sensitive scan has no matches; final scan
shows honest boundary/recovery coverage.

## Done criteria

- [x] A new user can install/configure without this conversation.
- [x] Hermes can choose tools from schemas even if the skill is not preloaded.
- [x] Demo steps map one-to-one to tested behavior.
- [x] Unsupported capabilities and single-tuner limitation are prominent.
- [x] No local identity, aircraft sample, receiver coordinate or recording is included.
- [x] Future ideas do not expand V1 acceptance.

## STOP conditions

- Documentation requires behavior not covered by passing tests.
- A local frequency, legal rule or hardware claim cannot be sourced/qualified.
- Skill loading behavior differs from cited Hermes namespace contract.
- Fixing prose would require changing runtime behavior; create a follow-up instead.

## Maintenance notes

Treat capability language as an API. Update README, skill, schemas and tests
together whenever a tool contract changes.
