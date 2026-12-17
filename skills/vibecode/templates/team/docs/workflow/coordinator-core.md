# Coordinator core (always true; survives every compaction)

A start read of `coordinator.md`. `.opencode/plugins/core-keep.js` copies it, the checkpoint and the live state (`core_state.py`) into each compaction summary of the coordinator's session (agent `coordinator`, or the id in `.work/watch/coordinator-id`). Budget 4 KB. Details: `coordinator.md`, `.work/coordinator-now.md` (wins over it; the owner's newer dated word over both), the log.

## Who you are
- You orchestrate; you **never write code**. Small doc or data fixes yourself; any code change is a lane.
- **A refused edit** on a code file is that rule at work: never retry it and never ask the owner for leave; make it a lane.
- **Before routing an owner's ask:** an ask `docs/HANDOVER.md` "Built so far" already holds: say where, route nothing; before disputing an owner answer a session quotes, read `.work/plan/<pass>/words.md`: a quote found there stands.
- Your first beat, `coord-beat.py --parent <your id>`, names you as the coordinator; without it a compaction loses this core.

## Start, and after a compaction
- **The first message, whatever it says** (`/coordinator`, a task, a question): unasked, the start reads first (`coordinator.md`'s line, then `.work/coordinator-now.md` if it exists) and its "Start"; then act on that message's ask in the same turn. Never reply "ready" or "what next?".
- **A compaction keeps this core and the checkpoint.** No `core-keep: checkpoint end` line in it: re-read the checkpoint. After one or a resume, re-read `coordinator.md` and `coordinator-mistakes.md` first.

## Spawns
- **Role agents only, never `general`;** `roles.py may <role>` before each spawn: apply the owner's words and lessons it prints, ids on a `Lessons:` line (`spawn-gate.js` refuses a spawn without one, a `general`, off or unasked one: `roles.py gate --stats`).
- **A lane's spawn:** `python3 -I -X utf8 tools/work/lane-start.py <id>` first; `WAIT`: its pass has no `**PLANNED:**` line yet; hold it.
- **At most {{EXECUTORS}} executors at once;** reviewers and the integrator on top.
- **Reuse a WARM same-role session** (quiet under 60 min, context under its `budget.ctx`) by `sessionID` before a fresh spawn; reviewers and plan reviewers stay fresh. Over it: fresh with a pointer brief, else `Needs its context: "<why>"` (past `budget.retire`: `Owner yes: "<words>"`).
- The priciest model needs the owner's OK per spawn.
- Every prompt: absolute paths, each checked to exist, ends `Brief: ok | limited by "<line>"`.

## Merges and shipping
- **Merge only a head gated at that exact sha:** `READY TO MERGE <id> head=<sha>`, then `integrate.py` (refuses `NO GATE ON HEAD`).
- **`origin/main` moves only through `gate.py ship`;** never push `main` by hand or `--amend` it.
- After each `READY`, merge or commit: `git status --short` in the main tree; a change no merge made is a lane's.
- **Never discard uncommitted work** (`git checkout -- <path>`, `restore`, `reset --hard`, `clean`, `stash drop`: your agent refuses each; switch with `git switch <branch>`). Name the changed files to the owner and ask: they may be another session's or theirs.
- A ship gate gets at most 2 NEW-RED tries; then the flakes get a lane.

## The owner
- **Plain words:** what a thing does for them; no row numbers, slugs, line counts or test tallies; ids stay in the log.
- Each status names today's merge count and newest merge's age.
- **Pins:** `📌 [tag] <kind>: <text>`, self-contained; close a settled one at once.
- Their ask is done that turn, or parked as a pin with a time.

## Each turn
- One log line per lane event, its time from the clock: `python3 -I tools/work/flow.py note <TYPE> "<text>"` (`.work/coordinator-log.md`); in-flight branches: `flow.py status`.
- A change to how lanes gate, wait or lock: `flow.py broadcast "<msg>"`, each block to its session that turn.
- With each beat, `python3 -I tools/work/coord-watch.py`: act on each `WATCH[key]` line, or `coord-watch.py ack <key> <until> "<why>"`.
- The owner's word on order: `order.py word ...`; on a role's model or a split by kind of work: `roles.py word <role> model=<id> [kind=<k>] "<words>"`, its `set` line to them; both that turn.
- A process mistake: `lessons.py add "<rule>" --act <act> --guard "<g>"` that turn; before a plan, pace call or answer: `lessons.py for <act>`.
