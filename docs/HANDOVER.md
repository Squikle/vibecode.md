# Handover: the state of the work and how a batch is built

## 1. Built so far

| Batch | What it gave |
|---|---|
| (`integrate.py` adds a row per merged batch) | |

## 2. Open batches

`docs/BACKLOG.md`, in order. Read only your batch's spec and the specs it depends on. A row marked `needs grooming` is not built. A name no longer in the backlog is built: skip it. The owner's ask in your session goes before the table's top row; a row under a later tier's rows is a red in `tools/work/order.py check`, unless the owner's word placed either one. A parked batch (its third `CHANGES NEEDED`) is left alone: the next row branches from `main`, never from it.

## 3. The batch loop

1. **Start:** your worktree's branch is cut by the coordinator from `main`, which it keeps current (a lane never fetches: its agent refuses `git fetch`). Read the spec. Write a short plan in `.work/<id>/plan.md` (git-ignored, kept: nothing to delete; a task list, 40 to 60 lines) and keep a ledger in `.work/<id>/progress.md`: what is done, what is next, commits, numbers, and **a `NOW:` line** (what you are doing this minute; update it at each step). The ledger is how a fresh session resumes after a cutoff, and how the coordinator tells a silent session from a busy one.
2. **Build, task by task,** one commit per task. Logic test-first (seen red). **A probe** (a mutant, a scratch file) lives in `.work/<id>/` or is undone by editing it back: never `git checkout -- <path>`, `restore` or `stash`, never a delete outside `.work/` (`git-guard` refuses both). Every number a named constant. **A rule of "What must be true" with no test that failed before the change doesn't ship:** each rule gets a test seen red, or a report line on why no test can hold it (the reviewer checks that one by hand).
3. **Cheap checks:** types, unit tests, and the API tests if you touched the API.
4. **Docs:** `docs/ARCHITECTURE.md` (the map), `docs/DECISIONS.md` (a new decision is `DNEW-<branch>`, your branch's name, which code and docs may cite; `integrate.py` numbers it everywhere at the merge), `docs/QUESTIONS.md`, `docs/MEASUREMENTS.md`; the spec stays put (`integrate.py` moves it to `done/`).
5. **Report** in `.work/<id>/report.md`: `## <id>`, **What changed**, **Try it** (steps for them; a command names the absolute folder to run it from, else the merge refuses it: `RELATIVE TRY`), **Taken without asking** (each with the file or constant to change), **Skipped**, **Removed tests** (only when a test name is gone, each with why; else the merge refuses: `TEST GONE`; a case dropped from a table is named there too, unread by the check), **No test** (only when code changed and no test file did, with why, such as a rename; else the merge refuses: `NO TEST`), **Gate** (numbers; whoever runs the gate fills them), and one "Built so far" row. Commit.
5b. **Review before the slow tests** (every batch): answer the coordinator `READY FOR REVIEW <id> base=<commit you cut from> head=<commit>`, go on with your next batch up to its own READY, then end your session. The review lands in `.work/<id>/review.md` (round 2 `review-2.md`, and so on; the latest counts).
   - **No blocker or major** (`GREEN`, `GREEN WITH NOTES`): the **reviewer** fixes its own minors and nits in the executor's worktree (a trivial major too, such as a one-line test fix), runs the gate (step 6) and answers `READY TO MERGE <id> head=<sha>`, that line last in its review file; the executor is not resumed. `integrate.py` merges a batch that owes a review only on the head that line names (`NOT REVIEWED`): a commit after it gets a delta review.
   - **A real blocker or major** goes back to the executor, who knows the design (the coordinator resumes it, or starts a fresh one with a pointer brief): fix it, or answer it in one line under "Builder's answers" with your reason, and answer READY FOR REVIEW again. The **same** reviewer then finishes: it checks only the delta (`git diff <old head>...<new head>`) and writes `review-2.md`. A fresh one looks a second time only at a mend of the owner's data, of keys, of what leaves the machine, or of guard, permission, gate or merge code.
6. **The gate:** first `python3 -I -X utf8 tools/work/flow.py ready-check <id>` (fix each FAIL: a gate or a merge would trip on it later), then `python3 -I -X utf8 tools/ci/gate.py run <head>` in the foreground with a long timeout (`tools/ci/README.md`; `gate.py plan <head>` says what it would run and why). It runs unit and API in full, reruns each red alone and prints one `GATE` line. **Gate the last commit:** `integrate.py` merges only a head whose own gate passed (`NO GATE ON HEAD`; a later commit, `git merge main` too, needs its own). Then `git diff <base>...HEAD` against the spec's "What must be true", rule by rule. Run by the reviewer for a reviewed batch, by the builder for one without a review. `BUSY`: the machine is busy; run it again later. `WAITED`: a lock stayed held `wait_minutes` and nothing ran: no red, run it again later. `KNOWN-RED`: listed in `tools/ci/known-reds.json`; one marked `alone` (passed alone, in no list) is a new flaky: list it there and in `docs/QUESTIONS.md`. A `NEW-RED` is the batch's: fix it, test first, then `gate.py run <head> --only <file>`. If a red forces a major change (a new approach, a rewrite, a change the owner sees), stop and say so to the coordinator before going on.
7. **Done:** answer the coordinator `DONE <id> head=<sha>` with the gate numbers in at most 8 lines (a reviewed batch: the reviewer's `READY TO MERGE` is the signal). The coordinator merges.

### How to build

- **The spec's `## How to build`** (the architect's) wins; deviate only with a line in the report.
- **The smallest complete change.** Take the first that fully works: not needed at all (say so in one line) → already in this codebase (reuse it the way the code around it does) → the platform or an installed dependency → one line a reader gets at a glance → the least new code. Finish every caller, test and fixture it touches. Deletion beats addition.
- **Rules live in the domain:** a product rule is a plain function in the domain modules `docs/ARCHITECTURE.md` names, in the product's words; UI, routes and IO call it.
- **No speculative structure (YAGNI, KISS).** No option, wrapper, layer or seam for a case that does not exist; a new seam for the second case of a kind is the architect's call. Merge near-copies of code at the third copy (DRY; a test is never merged away), never by coupling things that change for different reasons.
- **A bug fix fixes the cause:** reproduce it first, find every caller of what you change (`git grep -n` finds a name in a string too), fix it once in the shared code. A fix that failed twice is researched, not tried a third time. A brief's fix shape is a guess: first find what makes the failing thing and what holds it.
- **Errors and logs:** nothing swallowed; at a boundary fail with a message the user can act on, and log once there with the ids; never in a hot loop.
- **Trust boundaries:** validate what comes from files, users, agents and URLs; no shell strings built from input; paths stay inside their root.
- **A shortcut with a known limit** gets a comment: `shortcut: <the limit>, <when to upgrade>`.
- **Done means seen:** say a thing works only from a command's output in this session.

## 4. Running and testing

The first batch fills this section with the commands the project already runs; the gate's are in `tools/ci/ci.json`.

| What | Command |
|---|---|
| Run the app for the owner | |
| Types | |
| Unit (one file / all) | |
| API (one file / all) | |
| Doc budgets and start reads | `python3 -I -X utf8 tools/work/check-docs.py` |
| The gate (any sha; ship `main`'s gated head) | `python3 -I -X utf8 tools/ci/gate.py run <sha>` · `gate.py ship <sha> --batch <id> --what ".." --try ".."` (the parts' commands: `tools/ci/ci.json`) |


## 5. What to update when a batch is merged

The backlog row goes; a "Built so far" row and the report's section come in; `NEW` decisions get numbers; the spec is in `done/`; `docs/ROADMAP.md` gets a dated "What's new" part and its marks.

**A release of the kit** (a tag on `main`) waits for the word of `security`, on the commit that gets the tag: start it with the last tag, that commit and `Result: .work/security/vibecode-<tag>.md`. It looks at the whole difference, not at `core/guard/` alone: a hole of 3.0.0 stood in `machine/command/vibecode_cli.py`. `stop`, or no report on that commit: no tag.

**While this repository runs the older kit, it has no agent `security`:** a fresh agent gets `core/roles/briefs/security.md` as its brief, for a release and for each batch that changes `core/guard/` or `wall()` in the engine (then with the lane, base, head and `Result: .work/<batch>/security.md`). Whoever starts the reviewer of such a batch starts it too. Its `stop`, or no report on these files as they now stand, is a must fix of the review.

## 6. Unattended runs, cutoffs and wrap-up

- **Start of a session:** `git pull --ff-only` when the repository has a remote; if it cannot fast-forward, stop and tell the owner.
- **What a later session must know goes into these docs:** no skill, memory entry, global rule or agent setting about the project lives outside its folder, so the folder can be copied or deleted whole.
- **Unattended:** never wait for a person. Decide what is cheap to get wrong and record it; skip a part whose guess is costly and note it; skip a batch only when nothing of it can be built.
- **A usage limit, a cutoff or a crash:** when the plan's usage limit stops the sessions, the owner types `continue` after the reset and the coordinator resumes each session. A session resumes from its progress file and `git status`, never from memory: check for a half-done edit and a stale lock first.
- **"Wrap up":** commit the work in progress (`WIP: ...`), write the next steps in the ledger, start nothing new; the coordinator writes `.work/RESUME.md` with every session's head and next step.
