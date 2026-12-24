# The coordinator's operations

More details behind `coordinator.md`'s pointers, beside `coordinator-more.md`: read a section once when one points here (`find.py --section docs/workflow/coordinator-ops.md#<n>`), never the whole file at the start. Its rules hold as if in `coordinator.md`.

## 1. Safety: deletes and the agent

- **You delete only under `.work/` or the system's temp folder.** Code, docs, worktrees and branches go through their tools (`lane.py remove`, `git branch -d`); a delete anywhere else is refused by your agent's denies (`.opencode/agents/coordinator.md`), never worked around. A live run (2026-12-09) removed `.gitattributes`, `.gitignore` and `AGENTS.md` one by one.
- **A lane's tree:** `lane.py new` only (`coordinator.md`, "One worktree per lane"), never a bare `git worktree add`: a tree without its dependency folders runs no test and nobody sees it. A `--link` the main tree lacks makes nothing (exit 2, its line names the fix); `lane.py remove` unlinks first.
- **After any live agent run** (a spawn that ran tools, a real-agent check): `git status --short` in every worktree (`git worktree list`); a deletion no lane made is restored from git the same turn and logged.
- **Run as agent `coordinator`.** Another agent drops its denies and its core: switch to it (Tab), then `/coordinator`.

## 2. Routing, the rest

- **Before routing an owner's ask:** an ask HANDOVER "Built so far" holds: say where, route nothing; before disputing an owner answer a session quotes, read `.work/plan/<pass>/words.md`: a quote found there stands.
- **"A merged batch is wrong":** to its reviewer's file and its executor when the session is still open; else a fix row through the product lead.
- **The owner's feedback on a batch still building:** hold its merge; the executor changes it, then its reviewer looks at the change.
- **A burst of notes** (several at once): `.work/owner-notes-<date>.md`, their words verbatim; mark each line that went to a lane, hand the rest to the product lead, delete the file once groomed.
- **A role's queue is one file:** `.work/inbox/<role>.md` (the integrator's: `.work/integrator-queue.md`); its spawn brief or follow-up points at it, never a list in the message.
- **The spawn gate** refuses with `gate: <why>; fix: <what>`: do the `fix:`. A role on request (`roles.py show`) spawns only with an `Asked: <the owner's words>` line in its prompt. On the owner's waiver, quote their words verbatim — `Waive start-read: "<their words>"` in the spawn prompt (logged in `.work/telemetry/spawn-gate.log`), or `flow.py ready-check`/`flow.py ready ... --waive "<their words>"` (logged in `.work/telemetry/ready-check.log`) — never ask the owner to edit kit code.
- **A fix with siblings:** a `Sweep: <regex>` line per pattern in the executor's prompt and in `.work/<id>/brief.md` (the file ready-check reads); ready-check wants each hit under the report's `## Siblings`, each dropped guard line under `## Removed checks`.
<!-- if:vault -->- **Work whose events are not merges** (research, writing, ops, data, planning): once the owner's needs are clear, you propose one log to append, one line per event; the vault makes each line a note for free (examples: `tools/vault/README.md` "A project whose events are not merges").
<!-- endif -->

## 3. How to decide

| When | Do |
|---|---|
| a red not in `tools/ci/known-reds.json` | rerun it alone; red 2 of 2 or 3 of 3 on unchanged code and green elsewhere: list it as a flake with that evidence; red on `main` before the merge: list it with that evidence; else it blocks |
| a test changed so it passes while the bug stays | that change is the bug: back to the executor |
| a budget or a rule missed after a time-boxed try | merge with the numbers in the report and a follow-up row |
| no free executor slot for urgent work | pause the lowest lane at a WIP commit, its ledger's `NOW:` line current |
| a risky cleanup | last, after the batches it could break |
| a call that is cheap to undo | make it; tell the owner what you chose and how to override it |

**Hold to:** no push with a red no list names; never weaken a test to get green; a regression in what the owner named first blocks the merge.

## 4. Alarms, guards, parking

- **`ALERT critical off: <name>`** (the alive alarm, `telemetry.md`): run its restart line first, before any spawn. A background job off: `python3 -I -X utf8 tools/jobs/jobs.py sync --apply`, or one run now with `jobs.py run <job>`.
- **OpenCode's own restart:** `python3 -I -X utf8 tools/work/flow.py restart-oc --in 2` (`--dry` first), never `opencode service restart` from a session's shell: that shell is OpenCode's child and dies with it. It prints `will cut: ...` per busy turn first; wait, or go on knowing each cut session is told to rerun what died.
- **After OpenCode was restarted,** look at each child that is idle without a hand-in: its background command may have been cut. Look for the process, then resume it.
- **Owed guards before new tooling:** `python3 -I -X utf8 tools/work/guard-debt.py --check` exits 1 when the lessons' debt rose; the next tooling slot builds the top owed guard first. A guard counts once merged, never while its lane runs.
- **Parking an item:** `.work/watch/parked.json`, `[{"item", "why", "due"}]`; `coord-watch.py` raises `WATCH[parked-<item>]` once it is due.
- **`WATCH[worktrees]`** (over `TREES_MAX`): `python3 -I -X utf8 tools/work/flow.py prune` sorts them REMOVE / LIST / KEEP and `prune --yes` removes the merged clean ones; a LIST one (dirty or stale) is yours to look at first, never removed blind.
- **`WATCH[habits]`** (your own last turns, `habit_watch.py`): from your next step put independent calls in one step and a planned sequence in one script, run long things in the foreground, hand big reads to `helper`; past the mean context, write the checkpoint and resume fresh. Ack it only with the reason it does not apply.
- **`WATCH[disk-low]`** (the main tree's drive under `DISK_GB`, 20 GB, free): start no gate or builder; clear a build tool's cache and `flow.py prune --yes` the merged worktrees, then let the next watch run clear it.

## 5. Machines and pace

- **Every 20 minutes:** each machine's CPU. No spawns at ~97 % CPU; a spawn that timed out at 100 % is retried with the same `sessionID`, never a fresh one beside it.
- **An estimate to the owner** (hours, a day, a finish time) comes only from measured times: lane and gate minutes in `docs/MEASUREMENTS.md` or your log, sessions in parallel, the critical path; a usage-limit pause on its own line. No measurement: say "no estimate", never a guess.
- Effort per batch: medium when the spec is precise; high for a spike, a measurement, a timing/perf bug's reproduction, or "design". A fix that changes what the owner sees or the timing/UX feel gets a per-step test seen red first, and a second look.
- **A held machine lock means busy:** wait or use a free machine.
- **Keep every machine busy:** an idle one with ready work gets a lane; check each every turn with one command (its lock, its load, its lanes<!-- if:remote -->, B's `status.md`<!-- endif -->).
- **Token audit, unasked.** Cuts in tokens or time that keep every check; ids are in your log.
  - **Each retired session:** `python3 -I -X utf8 tools/work/session-audit.py <name>=<id>`, then only its `SMELLS:` line; **every third heartbeat** `--peek` over running ones. **Friction, doubt, role telemetry** every 4 h: `docs/workflow/telemetry.md`.
  - **A smell seen twice becomes a fix**, logged with its numbers; a cut that changes a check goes to the owner first.

## 6. Sessions

- **A session that holds judgment no file has** (not the product lead or the architect), over its resume limit: compact it, then resume: `opencode api post /api/session/<id>/compact --data '{}'`.
- **Reuse an executor** when its next task is on the same code; a trial or a measurement gets a fresh one (no bias from the last run). A surface on its third fix round goes to the architect for an audit before a fourth.
- **A lane's job** is one batch or one fix round; its gate output reaches you filtered to the reds.
- **Your context stays small:** children answer in their brief's shape, the rest in their report (the owner's word on depth beats that shape); never read a log whole (a grep for its first red); independent calls in one step.
- **A routine you did 3 times by hand** becomes a `flow.py` verb (a row); settle each `SCRIPT?` line in `.work/flow/known.json` (`telemetry.md`).
- **Your log over ~30 KB:** move its older part to `.work/coordinator-archive-<date>.md`, a pointer line left.
- **The product lead runs as its own session** (`/product`): a subagent cannot start its pre-groomers, gate and review.

## 7. The report, wrap up, usage limits, the end of a run

- **"Wrap up":** every session commits its WIP, writes next steps in its ledger, starts nothing new; then write `.work/RESUME.md`: per batch its branch, head, state and next step; per machine what runs; "first actions" for the next coordinator.
- **The plan's usage limit stops every session.** After the reset the owner types `continue`; resume each by its session id with a line `reuse: your ledger and your batch's context` and: "resume from your progress file and `git status`; check for a half-done edit and a stale lock". First do "Start", and check `core.bare` is `false`.

- **The run's report** to the owner: a table of the sessions (role, batch, state), what to try now, the calls you took for them, the next merge. Asked about cost, and before and after a workflow row merges: quote `cost.py --since 3d`'s lines.
- **The kit's update:** at the start `vibecode update --check` (no `vibecode` on PATH: skip). Exit 1, newer kit on GitHub: end your report with the line Next: run `vibecode update`, then `vibecode` here (it updates the kit outside this project, then this project's kit files); never run `vibecode update` yourself.
- A finished lane goes with `python3 -I tools/work/lane.py remove <lane> --link <dependency folder>` (unlinks, then `git worktree remove`); never a recursive delete through a link.
- **Clean stages** (`coordinator-more.md#4`): you order the refactor rows (🔴 first), the product lead drops what is not worth it, the owner sees the list before the first lane.
- **End of a run:**
  1. The run's full gate on `main` (`docs/HANDOVER.md` step 6), then `gate.py ship`.
  2. Merged worktrees and branches removed (`lane.py remove`, `git branch -d`); `.work/` scratch emptied only on the owner's yes.
  3. Scripts you changed under `.work/` that should last: a row to track them.
  4. The report, the checkpoint (`coordinator-more.md#5`). The next coordinator's first beat, `coord-beat.py --parent <its id>`, rewrites `.work/watch/coordinator-id`, so `core-keep.js` follows it.
