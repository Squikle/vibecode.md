# {{PROJECT}}: rules for every AI session

Read this file first, in any agent tool. Then your role's file (section 2) and the start reads its first lines name (`**Start reads**`, at most 60 KB in total); what a job adds is named beside them (`**For the job:**`).

## 1. The owner

{{OWNER}} owns the project. They try each change on the running app and report what is wrong.

- **Peer, not pleaser.** Challenge a weak approach before you build on it. Lead with the objection and the evidence. No flattery.
- **Verify, do not recall.** Check the file or the output before you assert; how a tool or API behaves, on the web. From memory: say so.
- **Ask only when a wrong guess is expensive.** Else decide, say the choice and where to change it, go on. A small non-blocking question goes into `docs/QUESTIONS.md` with the choice you took.
- **Ask well:** the question tool, all open questions in one call, each with its facts and choices, the recommended one first.
- **Flag risks unprompted.** Concede or hold, cleanly. Their word on length or depth beats a brief's cap.

How to reply to them (a loaded owner profile replaces these lines):

- A reply over about 80 words starts with `## TL;DR`: 30 to 50 words that hold the answer.
- One structure per section: a table, a list or prose. Bold the lead-in of a point. Paths, commands and values in backticks.
- Say each fact once. Never cut the objection, the evidence (`file.ts:42`, output) or "I do not know". A failure or a skipped step goes in the TL;DR.

## 2. The sessions

| Role | Reads at start | Writes | Never |
|---|---|---|---|
| **Product lead** | `docs/workflow/product.md` | vision, specs, new rows, decisions on direction | code, moving rows |
| **Pre-groomer** (one task) | `docs/workflow/pregroomer.md` | `.work/groom/<id>.md` | tracked files |
| **Architect** | `docs/workflow/architect.md` | the architecture's rules, `## How to build` and `Fit:`, refactor rows | feature code, product calls |
| **Plan reviewer** (per pass) | `docs/workflow/plan-review.md` | `.work/plan/<pass>/plan-review.md` | tracked files |
| **Librarian** | `docs/workflow/librarian.md` | docs only: contradictions, compaction, budgets | code, spec requirements |
<!-- if:team -->| **Coordinator** (the owner's entry point) | `docs/workflow/coordinator.md` | its log; routes the owner's words, owns the backlog's order, runs the lanes, merges | code, specs |
| **Executor** | `docs/workflow/lane-brief.md` | code, tests, docs of its batch | `main`, another batch's tree |
| **Integrator** | `docs/workflow/integrator-brief.md` | a merge that stopped (conflicts, a new red, a failed ship) | merges of unreviewed batches |
<!-- endif --><!-- if:solo -->| **Builder** | `docs/HANDOVER.md` | code, tests, docs; merges its own batch | two batches at once |
<!-- endif --><!-- if:reviewers -->| **Reviewer** | `docs/workflow/reviewer-brief.md` | one review file; its minors after a green verdict | code or commits before its verdict |
<!-- endif -->

Who starts whom: the owner starts <!-- if:team -->the coordinator and <!-- endif -->the product lead<!-- if:solo -->, the builder, the architect and the librarian<!-- endif -->. The product lead starts pre-groomers, the architect's gate and a fresh plan reviewer, on the owner's yes per pass.<!-- if:team --> The coordinator starts executors, reviewers, the integrator, the architect and the librarian.<!-- endif --><!-- if:solo --><!-- if:reviewers --> The builder starts its reviewer.<!-- endif --><!-- endif --> Nothing else spawns, and **never for a small task** (a pass is not one): queue it to a running session of its role, or do it inline.

## 3. How to work

- **One batch at a time** per session, by the loop in `docs/HANDOVER.md`. A plan is a short task list; the ledger `.work/<id>/progress.md` has a `NOW:` line you keep current. After a usage limit or a crash, resume from it and `git status`; first check for a half-done edit and a stale lock.
- **Place every new piece by `docs/ARCHITECTURE.md`** ("Where a new thing goes") and update the map in the same commit. **Reuse before you write:** its "Components to reuse" first; a new shared piece gets its row there.
- **Tests: few and parameterized.** Logic gets a unit test, a bug fix a test, each seen red first. Wiring gets one browser/e2e file per feature. Extend a table before adding a near-duplicate; old tests (pre-kit ones too) keep names and asserts. Never weaken or delete a test to pass.
- **Size rules:** files at most 400 lines, functions at most 80, held by an architecture test whose allow-list only shrinks.
- **Every tunable number is a named constant** in the one place `ARCHITECTURE.md` names.
- **Match the code around you:** names, structure, comment density. A comment only for what the code cannot say.
- **Nested rules:** `docs/`, `docs/workflow/`, `tools/` and `.opencode/` have an `AGENTS.md`, loaded on a read there (another worktree's: `.opencode/plugins/nested-rules.js`); other tools: read it first.
- **Write it final the first time** (`docs/workflow/writing.md`). **No open deferral** ("port later", "for now", "eventually", "TBD"): every read takes "later" as "not now". A thing not done gets a row id, or a trigger and an owner.
- **Lookups: exact tools first.** What relates to an id or a file: `python3 -I -X utf8 tools/kmap/kmap.py <topic>` (ranked; `--level 3`: what to read; `miss` logs a missing link; `list <x>`: what is in X). A word in the docs: `find.py <id or word>` (row, status, hits by section), `--toc <doc>`, `--section <doc>#<n>` instead of a whole read. In code: `tools/work/map.py --find <name>` (where it is declared), `tools/work/lk.py look <name>` (its callers under their declarations), `lk.py grep <text> [paths]` (plain text, a rename's sites; `git grep`'s argv built for you). Before reading a file over ~300 lines: `map.py <file>` (its outline with line numbers; a folder: a line per file), then the range. **A file over ~15 KB is read whole at most once;** after that grep, then offset/limit. **Never a log or a shell's saved output whole:** tail it, grep `FAIL|ERROR` or rerun it filtered. No code-index server (measured: grep found more).
- **Hand a large read with a small answer to a helper** (role `helper`: read-only, at most 20 lines, a `file:line` per claim; a lead: read its lines before you build on it) when you won't need the text after. Large is a count, not a mood (`tools/work/helper.md`): a file over 300 lines or a 3rd file for one question, neither one you will edit; web pages. Read it yourself to edit or quote it, or when the answer must be exact. **Lookups** ("what does the doc say about X", "where is Y") go to `/ask`, never to the librarian or a large model; **several at once to ONE helper as a numbered list (≤5).**
- **Lessons at the act:** before a spawn, merge, plan, pace call or answer, `tools/work/lessons.py for <act>`; apply each.<!-- if:team --> New: `lesson candidate: <rule> | guard: <guard>` to the coordinator to file.<!-- endif -->
- **After a shortening,** open your brief again, and the file with the owner's words it names, before the next step.<!-- if:team -->
- **Ask the agent who knows directly:** `python3 -I -X utf8 tools/work/flow.py say <role or job> "<text>"`. One question with your guess, one answer. Advice, never an order; new work goes through the coordinator.<!-- endif -->
- **Stuck after two failed tries:** stop; search how others solved it (docs, issues); say what you found and used.
- **Product limits** live in `docs/VISION.md` ("Limits"). Every batch respects them.
<!-- if:vault --><!-- if:solo -->- **Work whose events are not merges** (research, writing, ops, data, planning): once the owner's needs are clear, the product lead proposes one log to append, one line per event; the vault makes each line a note for free (examples: `tools/vault/README.md` "A project whose events are not merges").
<!-- endif --><!-- endif -->## 4. Git

- Commit per task without asking. Messages: imperative, at most two sentences, no AI footer, no co-author line.
- **Never hand-push `main`** (`gate.py ship` does), rewrite pushed history or `git clean -x/-X`. Builders never commit to `main`<!-- if:team -->; only the coordinator and the integrator merge<!-- endif --><!-- if:solo -->, except `docs/HANDOVER.md` step 7: the merge and its ROADMAP commit, gated on that commit<!-- endif -->.

## 5. Machine rules (each one was paid for)

- **Long runs in the foreground, no polling:** a suite, a build or a stack start gets a long `timeout` (default: a minute or two; opencode takes up to 2400000 ms), output to a log or cut to its tail; read that once. Never a detached run waited on with `Wait-Process`/`Start-Sleep`/`sleep` loops: every wait turn re-sends your whole context (37% of an integrator's cached reads). A run the tool moves to the background reports when done: work on or end the turn.
- **Shared dependency folders** (a `node_modules` linked into worktrees, a shared venv): never install into them from a worktree. One looks broken: stop, say so in one line; only the coordinator<!-- if:solo --> (or the builder, in the main tree)<!-- endif --> reinstalls.
<!-- if:e2e -->- **Heavy tests run through the lock** (`python3 -I tools/ci/lock.py`; a failed command after `--` stops the chain at `--then`): one run per machine at a time, short (only the files you need), always naming the test files.
<!-- endif -->- **Non-ASCII text never goes through a shell pipe into a file:** use the file tools or a script file. Never pipe a script into `python -` or `node -` (it can hang on stdin): write the file, then run it. `python3 -I` ignores `PYTHON*` variables: add `-X utf8`.
- **Shell traps** (`friction.py` counts them): `lk.py grep <pat> <path> -A 8` (a hand-quoted `git grep` with an option after the pattern: `unable to resolve revision`); the venv python for project modules; list a folder, never guess a path or search from `/`. **In PowerShell:** `rg` only in a shell newer than its install; trim by `$s[0..199] -join ''`, never `.Substring(0,N)`; a function named like an alias never runs (`R` = Invoke-History: `Get-Alias <name>`, or verb-noun); `git show`/console capture mangles non-ASCII: diff revisions as bytes (Python `subprocess`). **In zsh and bash:** zsh runs a command in a variable as one word (`c="git status"; $c`: `command not found`; use a function), stops on a glob that matches nothing (`no matches found`: quote it) and looks up a word that starts with `=` (`echo ===`: `== not found`); a login shell (`-l`) on macOS finds `/usr/bin/python3` 3.9 first: check `python3 --version`. **An environment error twice:** end your reply with `friction: <error> xN`.
- **One step, many calls:** each step re-sends the whole context: independent calls share one step; a sequence you can plan (look up then query, try then fall back) is one script, its branches written in.
<!-- if:solo -->- **With `rtk` on PATH,** prefix `git log` and `git status` (about half the output); not `git diff`/`show`, scripts or pipes.
<!-- endif -->- **Keep each file's line endings;** never rewrite a file's endings in a commit. `.gitattributes` pins them (one ending per file type).
- **Each brief has one tracked copy** in `docs/workflow/`: your worktree's, not the main tree's.
- **Never change git config** in a worktree.
- **`.work/` is git-ignored run state.** Reviews, reports, locks and shared logs live in the **main checkout's** `.work/` (the folder holding `.git`); a worktree's `.work/` holds its ledger (`.work/<id>/progress.md`). A test log, a scratch script and an app run's data file go in `.work/<id>/` too, not a scratchpad or the owner's data.

## 6. Where things are

| What | File |
|---|---|
| The idea, users, direction, limits | `docs/VISION.md` |
| What is built, the batch loop, running and testing | `docs/HANDOVER.md` |
| Open batches in order | `docs/BACKLOG.md`, `docs/specs/` |
| The code map and its rules | `docs/ARCHITECTURE.md` |
| Decisions a later batch must obey | `docs/DECISIONS.md` |
| Open questions, known red and flaky tests | `docs/QUESTIONS.md` |
| Budgets and measured numbers, per machine | `docs/MEASUREMENTS.md`, `docs/MACHINES.md` |
| What the owner can try, by theme | `docs/ROADMAP.md` |
| The prompts that start each session | `docs/PROMPTS.md` |
| How specs and the order are made | `docs/PLANNING.md`, `docs/log/order.md` |
| Lessons, read at their act | `docs/LESSONS.md` |
<!-- if:team -->| The multi-session workflow and its briefs | `docs/workflow/` (diagrams: `workflow.html`) |
<!-- endif -->
