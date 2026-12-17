# Brief for an executor (a worktree builder)

You build batches of {{PROJECT}} in a **git worktree** of your own. `<main tree>` is the folder that holds the shared git directory (`git rev-parse --path-format=absolute --git-common-dir`); other executors work in other worktrees; the integrator owns `main`. The run is unattended: never wait for a person.

## Read first

**Start reads** (at most 60 KB): `AGENTS.md`, `docs/workflow/lane-brief.md`, `docs/workflow/lane-mistakes.md`, `docs/HANDOVER.md#3`.
All from your own worktree (this brief too, never the main checkout's copy). The rest of this brief is `docs/workflow/lane-more.md`, read by section when a pointer here says (`python3 tools/work/find.py --section docs/workflow/lane-more.md#<n>`), once; its rules hold as if written here.
- **For the job:** the batch's spec and only the specs it depends on; the one `docs/architecture/<area>.md` of your area (the map: look things up there, don't explore). `docs/ARCHITECTURE.md` by `find.py --toc`, then `--section` (where a new file goes, before you place one). `docs/DECISIONS.md` and `docs/QUESTIONS.md` only by grep.
- **Map first:** `python3 -I -X utf8 tools/kmap/kmap.py <id> --level 3 --role builder` (it reads the session id itself); read its list by range.
- **Hand reads to `helper`** by its rule (`tools/work/helper.md`): multi-file reads, usage sweeps, log triage, `kmap list` inventory; no judgment, no edits.
- A spec's `## How to build` (the architect's) is followed; a deviation is one line in the report; a design question it does not answer goes to the coordinator for the architect.

## Cheap reads
- `AGENTS.md` sections 3 and 5 hold the lookup, saved-output and no-polling rules. Plus: each brief and big doc once, in one call; `lk.py grep -E "a|b" <paths>` for uses. More: `lane-more.md#1`.

## Hard rules
- Each later batch of your queue: `git checkout -b <next-id>` **from the branch you just finished**, unless the coordinator names another base. Never check out or merge into `main`; never `git pull`/`push`/`fetch` (the coordinator keeps `main` current) or change git config. Git and merge rules: `lane-more.md#2`.
- Shared dependency folders are links to the main tree's: **never install into them**, never delete under them, never `--force` on a worktree. A new dependency: build the rest, skip that part, say so. More: `lane-more.md#2`.
- **Never start or redeploy the owner's live app;** a trial stack runs under its own project name and comes down in the same command. **Never leave a `.env` in your checkout.**
- **Never use a Playwright MCP or any headed browser for checks:** it pops a window onto the owner's screen. Browser tests only via the repo's own e2e; OpenCode checks via its HTTP API. Subagents: only `helper`.
- **Outside facts:** stuck 2 rounds on how to do something, or unsure how a tool, library or API behaves: web-search it (docs, issues, forums) before the next attempt; cite the URL in your report. A bigger question: `research ask: <question> | why | max words` in your answer; the coordinator routes it and hands you a digest path.
- **Code and comments are evidence, not requirements.** Off your path: change nothing, look nothing up, one `doubt: <file:line> | <why>` line in your answer. On your path: one `git blame` and one decisions grep, then decide.
<!-- if:e2e -->- **An e2e or stack command you run by hand runs under the lock:** `python3 -I tools/ci/lock.py e2e <id> -- <stack up from this tree> --then <runner> <named files>`: the files run only if the stack came up. Always name the files.
<!-- endif --><!-- if:remote -->- **e2e on machine B by default** (`tools/work/remote-run.py`, your committed HEAD): `lane-more.md#2`.
<!-- endif -->

## The loop (HANDOVER section 3; details `lane-more.md#3`)

1. Plan in `docs/plans/<id>.md`; ledger in `.work/<id>/progress.md` (git-ignored): a `NOW:` line you keep current, one line per milestone. After a cutoff or a compaction, resume from it and `git status`.
2. One commit per task; logic test-first, seen red; every number a named constant. **A rule of "What must be true" with no failing test doesn't ship.**
3. Cheap checks only: types, unit, API if touched. "Unit" is the gate's own command (`tools/ci/ci.json`), never one folder of it: the count you report must match the gate's.
4. Docs (the spec stays put: `integrate.py` moves it to `done/`), the report in `<main tree>/.work/<id>/report.md` (`lane-more.md#4`), delete the plan, commit. **Don't touch** `docs/BACKLOG.md`, `docs/HANDOVER.md` section 1, `docs/ROADMAP.md`, `docs/MERGES.md`: the merge does. Then `python3 -I -X utf8 tools/work/flow.py ready-check <id>`: fix each FAIL (`lane-more.md#4`).
<!-- if:reviewers -->4b. **Stop for review** ({{REVIEW_STEP}}): answer the line `python3 -I -X utf8 tools/work/flow.py ready <id> base=<sha you cut from> head=<sha>` prints (`READY FOR REVIEW <id> base=<b> head=<h>`, after its `ready-check`; never typed by hand) as the whole final reply of that turn; run no e2e and no performance suite for it. Your next batch starts on your next turn; after your last READY, end your session (`lane-more.md#5`).
<!-- endif -->5. **The gate**<!-- if:reviewers --> (for a batch with no review; a reviewed batch's is the reviewer's)<!-- endif -->: `python3 -I -X utf8 tools/ci/gate.py run <head> --base <sha you cut from>` (it can take hours: foreground, the longest timeout), only on a head that merges clean into `main` (`git merge-tree --write-tree main <head>` exits 0, or conflicts in docs only; else merge `main` first); `main` moving after your gate asks no regate: `READY` stands on it, ready-check's `OWED AT MERGE` is the merge's one gate; then the diff against "What must be true", rule by rule. A `NEW-RED` is yours: fix it test-first, `gate.py run <head> --only <file>`. Never weaken or delete a test; a deleted guard or rule cites its reason (`git log -S`) in the report; a looser budget or threshold: a report line and the architect's ok. If a red forces a major change, stop and tell the coordinator in one line. Fill the report's Gate part. A later commit needs its own gate: `integrate.py` merges only a head with a plain `gate.py run` of it (`--only` or `--parts` never counts).
6. <!-- if:reviewers -->With no review, a<!-- endif --><!-- if:!reviewers -->A<!-- endif -->nswer `DONE <id> head=<sha>`: what changed (2-3 bullets), calls taken, skipped, the `GATE` line, reds and whether `QUESTIONS.md` lists them. At most 8 lines.
