# What the kit does to spend fewer tokens

**vibecode** sets up a team of AI sessions in OpenCode: a coordinator, builder lanes, reviewers, a product lead, an architect and a librarian. Each one runs from a short brief and a set of scripts.
Most of the kit exists to make that team cheap: sessions read less, carry less, and hand work that needs no judgment to plain scripts that use no model.
**Headline numbers (measured):** −35% context per review · −38% cache reads from earlier compaction · −49% tokens on a spawned builder's first request · a clean merge with **no model call** · a 34× smaller first look at a big file.

Every number below was measured in the project this kit was taken from. Its source key is explained in [Where the numbers come from](#where-the-numbers-come-from). "Not measured" means just that.
Paths are relative to `skills/vibecode/templates/`. **Opt-in** features are off until you turn them on: the OpenCode plugins and metrics come with `deploy.py --global` into your OpenCode config (never into the project), autodeploy with one line in `.work/ci/machine.json`.

## 1. Read less

Every tool result a session reads is sent again on every later turn, so one big read costs many times over.

| Feature | What it does | Runs as | Measured |
|---|---|---|---|
| **Outline first** | Shows a file's declarations with their line numbers, so the session reads only the range it needs | `always/tools/work/map.py <file>` (also `--find <name>`) | an outline of 420 chars vs 14,462 for the whole file: **34× less** [CF] |
| **Doc finder** | For an id or a word: the row that defines it, its status, and its hits by section, capped at ~40 lines; `--toc` and `--section` read one section, not the whole doc | `always/tools/work/find.py` | a 29.7k-char doc → an 834-char table of contents + one section [FD] |
| **Lane kit** | One call per code question: grep hits grouped under their declaration, a log's tail, "is this the same diff as the tested one". Every answer stays under 4 KB | `always/tools/work/lk.py look\|tail\|samediff` | not measured |
| **Knowledge map** | A typed map of specs, decisions, modules, code, tests and git history, built by script with no model. It answers "what relates to X", ranked and cut to a budget, and checks its own recall at every merge | `always/tools/kmap/kmap.py <topic>` | builds in ~1.8 s (warm) for **0 tokens**; an answer is ~1.1 KB, where one `git grep` for a feature word returned 234k chars (~58k tokens) [KM]. Recall: the top 20 files hold 0.33 of what a merge changed [KR] |
| **Review pack** | Puts the diff, the spec's contract and the gate result in one file, which is the reviewer's first read | `reviewers/tools/work/review-pack.py` | **−35% context, −45% turns** per review (one pair of reviews) [RV] |
| **Compact git output** | `git log` and `git status` go through `rtk` when it is installed | `always/AGENTS.md` | `git log` −58%, `git status` −46% |

**Docs kept small, by script:**

- **Budgets per doc:** `always/tools/work/check-docs.py` fails a doc over its size cap. Registers such as the questions, decisions and roadmap files are searched, never read whole. Reading just three docs whole cost 2.15M tokens of re-reads in one audit [A].
- **Short briefs, the rest by section:** a brief is at most 40 lines, and its rarely needed parts sit in a second file read by section (`lane-more.md`, `coordinator-more.md`). The builder's brief went from 16.4 KB to 10.3 KB [Q], and is 4.4 KB today.
- **Live state stays small:** the integrator's queue file went from 54.5 KB to **3.7 KB** read at each start [Q], and old lines go to an archive no agent reads.

## 2. Carry less: spawning and session life

| Feature | What it does | Runs as | Measured |
|---|---|---|---|
| **Role registry and agent files** | One file sets each role's model, mode and budget. Agent files are generated from it, so a spawn never falls back to the generic agent. `roles.py may` checks before each spawn | `always/tools/work/roles.py`, `roles.json` | a builder's first request takes **10.1k tokens with its agent file vs 19.8k** on the generic one (**−49%**) [RL] |
| **Model per role** | The top model plans, a strong model builds and reviews, a mid model merges and delta-reviews docs, and the small model does lookups | the `{{M_*}}` slots in `always/dot-opencode/commands/`, `SKILL.md` | not measured |
| **Cheap lookups** | `/ask` sends up to 5 questions in one call to a read-only `helper` on the small model. Each answer is ≤10 lines with a `file:line` per claim | `always/dot-opencode/commands/ask.md`, `always/tools/work/helper.md` | not measured |
| **Sessions retire instead of growing** | The planning roles stop at `budget.retire`, before auto-compaction. An integrator retires after ~4 merges. Each review round gets a fresh reviewer | `always/docs/workflow/product.md`, `architect.md`, `team/docs/workflow/integrator-brief.md` | one integrator kept all day read **39M** cached tokens, ~73k per call |
| **Compaction at a set size** | Each model compacts at its own size (`SIZES` in `role_ctx.py`) and keeps a 4,000-token tail | `opencode-global/opencode.snippet.jsonc` (opt-in) | **−38% cache reads** (10.19M vs 16.75M) on a replayed coordinator session, compacting at ~70k vs by hand at ~120k [CP]. It costs detail: replaying a week of real chats at each size, 350k costs 6% more than the cheapest (225k) and shortens 55% less often, 120k costs 39% more. So 350k for Opus, Sonnet and Fable |
| **Keep-warm** | Decides per idle session whether a one-word ping is cheaper than a cold resume, and pings only those that have work coming | `always/tools/work/keepwarm.py`, `cache-ttl.py` | a ping reads the context at ~0.1× the input price; caches stayed warm through gaps of 5-60 min (7-10% cold) and were always cold after 60 [OPS] |
| **Coordinator checkpoint** | A fresh coordinator reads one small state file instead of resuming a long chat | `.work/coordinator-now.md`, `team/docs/workflow/coordinator-more.md` §5 | a 14.3 KB checkpoint + a 1.2 KB prompt (~4k tokens) instead of a chat at ~80k+ per turn |
| **ctxpick** (opt-in) | After a compaction it lists the summary's sections and big outputs with their token counts; you tick what stays, and it writes a trimmed new session | `opencode-global/tui-plugins/ctxpick/` | not measured |

## 3. Scripts instead of model calls

| Feature | What it does | Runs as | Measured |
|---|---|---|---|
| **Local gate** | Runs every check in one call and returns one JSON verdict (`GREEN`, `KNOWN-RED`, `NEW-RED`, `BUSY`, `WAITED`, `ERROR`). Known reds are listed in a file, and each failure keeps only its last 40 lines | `always/tools/ci/gate.py run`, `ci.json`, `known-reds.json` | mechanical work was **71%** of integrator cache reads before it [CI] |
| **No-model ship** | A clean merge runs merge, log, push, vault and deploy with no model at all and prints one `SHIP <sha> OK\|FAIL <step>` line. An integrator starts only on a conflict or a new red | `always/tools/ci/gate.py ship`, `always/tools/work/integrate.py`, `merge-log.py` | not measured; it removes the integrator session a clean merge used to need |
| **Foreground runs, no polling** | A long run is one call with a long timeout, its output cut to the tail. Nothing sleeps and checks | `always/AGENTS.md` §5 | polling was **37%** of integrator cache reads before it [CI]. With the small queue file, one merge took **1.73M vs 3.37M** context tokens summed (**−49%**, one comparable pair) |
| **Build order by script** | The owner's word on what comes first goes straight into the backlog, stamped and logged. No planning session wakes for it | `always/tools/work/order.py word\|check` | not measured |
| **Logs as a database** | Agents append one line per event. A script turns logs and docs into an Obsidian vault with table views, and no agent ever reads it | `always/tools/vault/vaultify.py`, its git hook | **0 model tokens**: 757 events from a ~450 KB ledger in ~1 s |
| **Autodeploy** (opt-in) | Every change on `main` redeploys the app in the background, with no session turn | `always/tools/ci/autodeploy.py` | not measured |

## 4. Meters and alarms

| Feature | What it does | Runs as | Measured |
|---|---|---|---|
| **Pacer** (opt-in) | Holds everything that would wake the coordinator for one period (60 s by default) and sends it as one model call. It also paces sessions against the 5-hour and 7-day usage limits | `opencode-global/plugins/pacer/`, `/pacer` | 7 h of one coordinator session: 53 items in 40 wake-ups, **13 calls saved**, ~1.05M cached tokens [PC] |
| **Prompt polish** (opt-in) | A cheap model fixes typos, translates to English and flags a self-contradiction before the main model reads the prompt | `opencode-global/plugins/prompt-polish/`, `/polish` | not measured |
| **Session audit** | Reports one retired session's tool use and one `SMELLS:` line (polling, repeated whole reads, wide greps) | `always/tools/work/session-audit.py` | it found the polling, the 54.5 KB queue file and the split briefs above |
| **Cost and reads** | `cost.py` prints spend per role in ≤15 lines. `reads.py` shows the KB each session read, by class. `tokens-since.py` shows spend since a given time | `always/tools/work/` | read-only, no model |
| **Role telemetry** | Counts per role the raw commands a kit tool already covers, whole reads of searched docs and helpers re-typed inline | `always/tools/work/role-telemetry.py` | 19-39% of each role's shell calls were replaceable over 7 days [RT] |
| **Friction and doubt scans** | `friction.py` clusters the errors lanes worked around. `doubt.py` finds code files lanes keep looking up the reason for. Each flags a pattern once (friction at 5+ sessions, doubt at 3+) | `always/tools/work/friction.py`, `doubt.py` | a 48-hour scan takes ~11 s and ~43 s, **0 model tokens** |
| **Coordinator self-audit** | A daily check of the coordinator's own sessions: spawns on the wrong agent, long spawn prompts, the helper's share of reads, gate errors, lessons with no guard | `team/tools/work/coord-audit.py` | **0 model tokens** |
| **Habits watch** | Every hour the watchdog audits the coordinator's own live session and raises `WATCH[habits]` when its last 200 turns are mostly one call per step, poll, or run a big mean context. Project config sets `experimental.subagent_depth` to 2, so a builder or reviewer (itself a child session) can still hand a read to `helper` | `team/tools/work/habit_watch.py`, `always/tools/work/roles.py` (`SUBAGENT_DEPTH`) | **0 model tokens**; in one project, 3 days of a coordinator at 3,567 of 4,167 one-call steps, 65 polling steps and ~174k context per step, with every lane's helper call refused at depth 1, went unseen before it |
| **Heartbeat and read rules** | One script call gives the coordinator its status instead of ~6 reads; no wide greps over `.work`, notes read by grep or offset | `team/tools/work/coord-beat.py` | the three read habits these replace cost **15.2M context tokens a day** [CA] |
| **Usage metrics** (opt-in) | Every 10 min a shell job appends token sums by hour, model and role, and redraws a chart page | `opencode-global/scripts/metrics/metrics.py` | 1.0 s per run, **0 model tokens** |

## Where the numbers come from

All of them come from the source project's own sessions, read from OpenCode's database or session exports.

| Key | Study |
|---|---|
| [A] | Tool audit of 16 sessions: 1,534 turns, 156.02M context tokens |
| [CI] | Local CI study: 7 integrator sessions, 12 merges, 22.07M cache reads |
| [CF] | Context study: code-index server vs `grep` vs outline, on the same lookups |
| [CP] | Replay of one long coordinator session (18.33M cache reads; the replay matched the real total within +2.8%) |
| [FD] | The lookups of a 111-grep planner session, rerun with the doc finder |
| [KM], [KR] | Knowledge map: a leave-one-out backtest over 181 merged specs; a recall replay over 80 merges |
| [RL] | A builder's first request with and without its agent file, one run each |
| [RV] | Two comparable reviews, with and without the pack |
| [PC], [OPS] | Pacer counters; cache lifetime measured with `cache-ttl.py` |
| [Q], [CA], [RT] | File sizes before and after; a coordinator audit of one day; role telemetry over 7 days and 466 sessions |

Every row, estimate, status and study in full: [docs/archive/optimizations-log.md](docs/archive/optimizations-log.md).
