# Backlog: open batches, in order

Rows are written by the product lead and placed by the coordinator, who owns the order (`docs/PLANNING.md` "The order"; the owner's words on order: `docs/log/order.md`); a merged row is removed by the integrator. Order by tiers (one line of why per tier).

**Tiers:** 1. building now (merge them first; each a worktree `<repo>-wt/<id>`); 2. the kit runs itself (its own gate, then its own command); 3. cheaper and more flexible roles; 4. the owner's bets.

| # | Batch | What | Status | Waits on | Same files as | Spec |
|---|---|---|---|---|---|---|
| 1 | `kit-cli` | the `vibecode` command: picks the env, deploys or upgrades, opens the coordinator; `switch`; `status`; PATH shim | building | nothing | `skills/vibecode/scripts/` | none |
| 2 | `kit-pi-env` | `deploy.py --env pi`: prompt templates, nested-rules and core-keep extensions, gap list in `docs/workflow/pi.md` | building | nothing | `deploy.py`, `setups.json` | none |
| 3 | `kit-claude-env` | `deploy.py --env claude`: agent, command and rules twins, two hooks; detached lane runner for claude and pi | building | nothing | `deploy.py`, `setups.json` | none |
| 4 | `kit-port-owed7` | the unfinished-report check, the READY watch, the shared vault check | building | nothing | not read | none |
| 5 | `kit-port-guards-1214` | busy-integrator quiet, linked-folder `nested-rules.js`, `news_pins` round suffix | building | nothing | not read | none |
| 6 | `kit-gate-held` | the gate line's place before its limit (`test_held` FileNotFoundError) | building | nothing | not read | none |
| 7 | `kit-sync-next8` | lane tree rule, guard `file:line` judged by file length, `--link` folder check | building | nothing | not read | none |
| 8 | `kit-trial-fixes-6`, `-7` | main hook in every shell, Fit-line place, no-spec merge cause, placeholder checks | building | nothing | not read | none |
| 9 | `kit-picks-1217` | the pins view | building | nothing | not read | none |
| 10 | `kit-self-roles` | this repository deployed by its own templates; `test_self_deploy.py` holds the copy | building | nothing | the root copy | none |
| 11 | `gate` | the gate runs the kit's suites: `tools/ci/ci.json`'s `unit` gets `skills/vibecode/scripts/tests` and each `skills/vibecode/templates/*/tools/*/tests` on Python 3.14 and 3.10; today an outside runner does it | needs grooming | 10 | `tools/ci/ci.json` | none |
| 12 | `kit-own-tools` | the kit merges, tests and name-scans itself, with no outside tool | needs grooming | 11 | `tools/ci/`, `skills/vibecode/scripts/` | none |
| 13 | `kit-cli-selfmark` | `vibecode` in the kit's own folder opens its coordinator, not the setup interview | needs grooming | 1, 10 | `skills/vibecode/scripts/` | none |
| 14 | `kit-start-cost` | `check-docs.py --cost`: each role's start-read bytes and tokens, the root `AGENTS.md`'s share; cut `templates/always/AGENTS.md` toward 9 KB | needs grooming | nothing | `templates/always/AGENTS.md` | none |
| 15 | `kit-roles-add` | a project adds, renames or switches off a role without hand-editing `roles.json` (a `roles.py` verb) | needs grooming | nothing | `templates/always/tools/work/roles.py` | none |
| 16 | `kit-trial-minors` | the three minors of the trial's reviewed fix | needs grooming | 8 | not read | none |
| 17 | `kit-pi-personal-cli` | a lightweight command line with its own look; a bet, not a build job yet | waits on the owner | 2 | none | none |
