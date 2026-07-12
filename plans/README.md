# Hermes Radio Operator V1 — Implementation Plans

Generated with `/improve` on 2026-07-12 and split after a cold review of the
original monolithic handoff. Execute in order. Each plan must leave the tree
green and updates only its own status row when complete.

The repository has an unborn `main`: Git metadata exists, but there are no
commits or remotes. Plans therefore use `git status` drift checks until Plan 001
creates the baseline commit.

## Execution order and status

| Plan | Deliverable | Priority | Effort | Depends on | Status |
|---|---|---:|---:|---|---|
| [001](001-bootstrap-plugin-contract.md) | Standalone repository, configuration, schemas, registration skeleton | P1 | M | — | DONE (`e6c5298`) |
| [002](002-sdrpp-rigctl-control.md) | Tested SDR++ status, tuning and presets | P1 | M | 001 | DONE (`7a29aa5`, review fix `c2a9cd3`) |
| [003](003-verified-audio-recording.md) | Bounded recording with filesystem proof and restoration | P1 | M | 002 | DONE (`33dc8fd`) |
| [004](004-adsb-tuner-orchestration.md) | Live dump1090 snapshots with safe single-tuner handoff | P1 | L | 003 | DONE (`30086a8`, review fixes `cfd528a`, `a0ec416`, `0b1a335`) |
| [005](005-skill-docs-demo.md) | Operating skill, setup guide and honest demo documentation | P1 | M | 003, 004 | DONE (`150f170`, review fix `3c6e02b`) |
| [006](006-local-install-live-acceptance.md) | Existing Hermes/Telegram installation and end-to-end acceptance | P1 | M | 005 | TODO |

Status values: `TODO`, `IN PROGRESS`, `DONE`, `BLOCKED (reason)`, or
`REJECTED (reason)`.

## Dependency rationale

- 001 freezes names, config and result contracts before adapters implement them.
- 001 creates the first local baseline commit so every later plan can perform a
  real SHA-based drift check. It does not configure a remote or push.
- 003 reuses 002's verified Rigctl client and Plan 001's shared operation coordinator.
- 004 follows 003 so ADS-B and recording can be proven to reject each other
  through that same coordinator rather than through unrelated locks.
- 005 documents only behavior proven by 003 and 004.
- 006 installs and exercises the complete documented product; it must not become
  a place to patch untested code directly.

## Git workflow for every executor

- Before editing, replace provisional `Planned at` text with the actual short
  SHA produced by the preceding completed plan and run the plan's drift check.
- Make one local conventional commit per completed plan:
  `feat: add SDR++ Rigctl control`, `feat: add verified radio recording`,
  `feat: add ADS-B tuner orchestration`, `docs: add radio operator workflow`,
  or `test: verify local Hermes radio integration` as appropriate.
- Never configure a remote, push, publish, open a PR or modify Hermes core
  without a separate explicit user instruction.
- If automated or live verification is not complete, do not mark the plan DONE
  or create its completion commit.

## Cross-plan invariants

- Standalone plugin only; never modify `/Users/s/.hermes/hermes-agent`.
- Receive-only. No transmit, jamming, spoofing, decryption or interception
  features.
- Rigctl and plugin client endpoints remain loopback-only. Original Antirez
  dump1090 cannot bind its server to loopback; managed launch is a documented,
  default-off explicit legacy exception with a security warning.
- One RTL-SDR has one active consumer; hardware mutations are serialized.
- A requested action is not a success until observed state or a created file
  verifies it.
- Stop/kill only the exact dump1090 child created by this plugin.
- Preserve missing ADS-B data as unknown; never fabricate freshness, distance,
  route or identity.
- No shell interpolation, GUI automation, silent installation, config rewriting,
  recordings, precise receiver coordinates, secrets or local logs in Git.

## Rejected or deferred

- Hermes fork/core PR, MCP, universal SDR abstraction, waterfall/FFT inspection,
  audio transcription, maps/dashboard, regional frequency database, Gqrx,
  readsb, rtl_433, rtl_power and rtl_fm: not required for V1 and unsupported by
  current evidence. Revisit only after V1 acceptance.
- A loopback-capable modern ADS-B decoder is preferred later; V1 retains the
  proven Antirez backend only through an explicit all-interface exposure opt-in.

## Review record

- **Executor POV**: split the 690-line plan into bounded deliverables with a
  green verification gate after each.
- **Architecture POV**: public contracts land before implementations; no generic
  adapter ABC exists until a second backend is real.
- **Failure POV**: recording and ADS-B each own cleanup/restoration tests; live
  acceptance cannot conceal cleanup failures.
- **Security/privacy POV**: loopback, subprocess ownership, path containment and
  artifact exclusions are cross-plan gates.
- **Hackathon POV**: every plan produces demonstrable value; optional radio
  experiments cannot displace the five V1 tools.
