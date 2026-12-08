# RECAP 2026-12-08: PLM "Make tech pack" box worker (Engine PR C)

Mission: techpack-knit-print. Lead: lead-eng-techpack-knit-print. Brief: missions/techpack-knit-print/BRIEF-PRC-plm-worker.md.

## What this PR adds and why

- `scripts/plm_jobs.py` runs one tick per call and speaks plm #3021's `POST /api/agents/techpacks` route.
  - Each tick it follows the jobs it already holds, then claims new requests while it has room. Default is one build at a time. Room means `storage.py free-ok` plus governor `heavy-ok`.
  - **Family path**: used when a variant yaml matches the engine slug, e.g. `alabasta-tee-9a3288` → `families/tee/variants/alabasta.yaml`. It runs `family_build.py` through `heavy.sh` straight away, then uploads the PDF and completes. Revision is taken from the file name. `open_questions` is the "N values still [proposed" count. `cost_usd` is 0, a measured zero because no model is called.
  - **Model path**: used for anything else, and only when `USE_ANTHROPIC_API=true` and `--no-api` is absent. Otherwise the request fails with "model builds are off".
    - Steps: build worktree `tp-<slug>` → inbox + `intake.py apply` → `projects/<slug>/plm.json` and `inputs/notes_plm.md` → `dispatch.sh build`.
    - Later ticks read the board. A stage change is sent as progress. On `delivered` it picks the pack files from `out/` (`plm_delivery.json` first if present), uploads them and completes with `cost_usd` left unknown. If nothing is delivered after 5 h, the request is failed.
  - Every call after the claim echoes `attempt`. A 409 or 404 means another run owns the request: the worker stops and never retries.
  - Progress doubles as the heartbeat. It is resent at least every 25 min, under the 30 min the #3021 reviewer asked for.
  - A failed build calls `fail` once. A `fail` call that does not get through is retried alone; the build itself is never retried.
  - Secret handling: the secret comes only from a mode-600 file and never from env or argv. It is never logged (`say()` redacts it) and never passed to a child process. Redirects are refused.
- `scripts/fake_plm.py` is a stand-in for the route: same validation, stale-claim release, the 409 rules, the attempt fence and one-use signed uploads. It has `serve`, `seed` and `show` commands.
- `systemd/techpack-plm.{service,timer}` runs a oneshot every 5 min with `KillMode=process`, so `claude --bg` sessions survive the tick. **These units are not installed.**
- Companion plm PR #3038: `plm_sync.py` renames the `requested:<slug>` row on publish instead of inserting a second row.

## Verified

- `pytest tests/test_plm_jobs.py`: 25 passed.
  - The red run came first: 20 failed against a skeleton.
  - Mutations each turned a test red: secret leaking to the child env, no redaction, following redirects, a build fail not sent, dry-run acting, more than one build at a time, guessing cost as 0, the config-mode check removed, no attempt echo, no heartbeat, a 409 on fail being retried, and a 409 on progress being ignored.
- Real engine run against the fake (`--no-api`): CLAIM → built `alabasta_techpack_RevA.pdf` (3 s) → uploaded 364379 bytes → COMPLETE Rev A, open_questions=73, cost_usd=0.0. The second tick found the queue empty. The secret was not found in the logs, the state or the fake's log.

## Open / for the lead

- The `attempt` field name is provisional. #3021 head 1405cea1 returns `job.attempt` but does not yet check it on progress, complete or fail. The worker sends it anyway; the route ignores it today.
- Box facts to settle on install: where the engine checkout lives (the units assume `~/techpack-engine`), and the N2 secret file path and variable name. The defaults are `~/.config/haki/plm-agents-box.env` and `CRON_SECRET`, configurable through `PLM_SECRET_FILE` and `PLM_SECRET_VAR`.
- On a 409, the model path drops the job locally. The `claude --bg` session already started for it is NOT killed, and its worktree is kept.
- A builder session's spend is not metered per pack, so `cost_usd` is null unless the build writes `out/plm_delivery.json` with a measured cost.
