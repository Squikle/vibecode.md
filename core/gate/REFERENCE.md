# The local CI gate (`core/gate/`)

One call per sha: it runs what the diff needs on a clean checkout of that sha, reruns each red alone, and prints **one
status line**. Stdlib Python only; Windows, macOS and Linux. The project's stack lives in `ci.json`, not in the code.

`gate.py` is the command; its code sits in `gate_*.py`, `hosts.py`, `shares.py` and `skips.py` beside it; the main ones, each importing only those before it: `gate_core.py`
(config, `run`, `git`, pid liveness), `gate_slots.py` (CPU slots, precheck), `gate_queue.py` (gate slots, the gate line, the urgent gate), `gate_hold.py` (the ship
gate's hold), `gate_part.py` (one part, its JUnit), `gate_base.py` (the base check), `gate_reds.py` (reruns, the cap, the verdict), `gate_line.py` (the run loop), `gate_history.py` (the history
log, fail-first order), `gate_pick.py` (the test pick), `gate_cache.py` (part reuse, the carry), `gate_ship.py`
(`take`, `wait`, `status`, `ship`), `gate_cancel.py` (`cancel`). `kit deploy` brings all of them, and `lock.py` too.

## How it is called

```
kit gate plan <sha>              # what would run, and why (no run)
kit gate run <sha>               # the gate (foreground, one call, long timeout)
kit gate status <sha>            # the newest run's line again (or that it runs or died), the gate slots, the line
kit gate wait <sha> [--only]     # silent while its gate lives, then its lines (<= 15) and exit
kit gate cancel <sha>           # its live gate's tree killed, its own slots, tickets and locks freed
kit gate ship <sha> [--dry-run]  # `main` published at the sha, its gate passed
kit gate run --only unit tests/test_x.py   # a lane's quiet run: <= 15 lines, never shippable
kit gate run <sha> --stack 2     # each locked part on the 2nd lock of its `lock` list
kit gate run <sha> --queue       # all gate slots taken: wait in the line, not HELD
kit gate run <sha> --fresh       # reuse no part; what runs green is stored
kit gate hosts                   # each other machine reached, or its refusal and its fix
```

- **A stranger's commit runs nothing:** `run` refuses one that no branch, tag or open job holds (exit 2), as `kit start --from` does. A pull request comes in by `kit pulls take`. The branches of a remote that the owner added count as theirs: after `git fetch fork` a commit of that fork runs.
- **Status line:** `GATE <sha8> <VERDICT> 2m52s | types ok | unit 3593/0 | e2e 151/5 (known 4, alone 1, new 0) | shipped: no`.
  Each new red follows on its own line: part, test id, `alone g/n`, first error line, log. The classes count failed
  tests, so `known + alone + waited + old + new` is the part's red count; one id failing twice in a run (two projects or
  browsers, a loop) is one red, rerun and judged once, with `tests: 2` in the json.
- **Verdicts** (exit 0 for the first two, 3 for `STOPPED`, else 1):
  - `GREEN`: nothing red.
  - `KNOWN-RED`: every red is listed in `known-reds.json`, or green alone 2 of 2 (3 of 3 for a listed `flake`).
    Alone counts only when the report of that run shows this very test passed: a `rerun` that matches no test leaves
    the red a red, and the line says to correct it.
    An unlisted red green alone 2 of 2 is named **new-flaky** (in the line, the json and the ship's line): whoever ships has it listed in `known-reds.json` as a `flake`, by `kit own`, with its `docs/QUESTIONS.md` row.
  - `NEW-RED`: a red the batch owns.
  - `WAITED`: a part's lock or CPU slot stayed taken past `wait_minutes` (180) and the part never ran: `WAITED e2e: 180 min for e2e,
    held by <who> since <time>` under the line. No test counted red; run again when the holder is done. A wait of the
    runs alone does the same: their reds are `unjudged` (`e2e 5/2 (known 1, waited 1, new 0)`), never NEW.
  - `BUSY`: a `heavy` part was skipped (a listed process runs). Run again later.
  - `ERROR`: the gate or a runner broke (no JUnit report, a report in which no test ran, a timeout, exit non-zero with
    no red, no `cmd` set; files of the commit gone from the checkout at the end: a lint over no files says ok). Read the log. A part that has no tests says so: `"no_tests": true`.
  - `STOPPED`: a newer head of the same branch started its gate (stop-older, below), or its branch moved on or went
    while it waited in the line (stale head, below), or it ran 5 h 30 min, the longest a gate may (its mark reads as
    dead at 6 h); the parts run so far are kept.
- **Its end ends what it started** (`gate_end.py`): the time limit of a part, Ctrl+C (`GATE <sha8> STOPPED - by Ctrl+C`,
  exit 3, no result), `kit gate cancel`, a kill by the pid in `gate.pid`, and its normal end: a server a test left
  running goes too, at the gate's end and not before. On macOS and Linux two things stay: a process that left the process
  group of its command (a daemon with a session of its own), and everything after `kill -9`. So end a gate with
  `kit gate cancel`: it asks the gate to end first, and kills it after 10 s.
- **Every wait ends:** a git call after 10 min, and then the gate or the ship says so and ends: no answer is not a "no".
  A lock whose process is gone is taken at once, one without a pid after `lock_minutes`.
- **Refused before any part** (nothing run, nothing judged):
  - `GATE <sha8> HELD - ...`, exit 3: every gate slot taken and no `--queue`, or `gate_wait_minutes` in the line.
  - `GATE <sha8> PRECHECK - ...`, exit 6, nothing queued: the precheck (below) refused, its fix on the line.
- **Gate slots and the line:** a whole gate (not `--only`) with a local part not marked `light` holds one of `gate_slots`
  (2) slots, `.work/ci/gate/slot<k>`, from its first part to its end. Why (the source project, 713 gates): a whole
  gate took a median 31 min alone, 36 beside 1 other, 54 beside 2, so 3 at once end no more gates an hour than 2. With
  `--queue` it waits first-come in `.work/ci/line/`, says its place when it changes, at most `gate_wait_minutes`
  (300), and leaves the line once it has its slot: the next one takes the other slot as soon as it is free. 0 slots: off.
- **Stop-older:** a lane that commits a fix while its gate waits or runs starts a second gate of one branch. The newer
  whole `run` writes `stop` into the folder of each live whole gate of its branch whose sha is an ancestor of its own;
  that gate ends `STOPPED` at its next wait or part. Never on `main`, never by or to an `--only` run.
- **Urgent:** `kit gate run <sha> --urgent --why "<reason>"` (`--queue` implied; no `--why`: exit 2) ranks its ticket
  `1` in the gate line (`gate_queue.py`): after a ship gate's `0`, before every other gate's `2` whatever its start; a
  ship gate begun before it still holds its heavy parts. One at a time: `.work/ci/urgent` (`<who> <time>`, `pid <n>`,
  `why <reason>`); a second while it lives is `HELD`, exit 3; a dead one's is taken over; `cancel` frees it. Each reason
  goes to `.work/ci/urgent.log`; `status` names the urgent gate. A ticket of a gate begun before the ranks sorts after
  `0` and before `1`.
- **Stale head:** a gate still waiting in the gate line whose branch moved on or is gone gates a head no one merges.
  A caller finds each (`gate_slots.stale_queued`) and stops it (`stop_stale`): it ends `STOPPED` in the line, nothing
  run. Never a gate
  holding a slot, an `--only` run or `main`.
- **The precheck** (a lane's whole gate; skipped for `--only` and a sha already in `main`) refuses in seconds when:
  - `--base` is older than the sha's fork with local `main` (the plan would run main's own changes too; it names the
    `--base` to use);
  - `ci.json`'s `precheck` command fails in the worktree whose HEAD is the sha (the caller's first: main's `gate.py`
    run from a lane's folder checks the lane), within `precheck_minutes` (2); skipped when no worktree's HEAD is the
    sha, that tree has uncommitted changes, or it times out. Empty (the default): no command.
- **Mass reds:** a first pass with more new reds than max(`wide_least` 20, `wide_share` 5% of the part's tests) is not
  rerun red by red: the whole part runs once more on a quiet machine (no other CPU or software slot held, CPU under
  `quiet_cpu` 60%, waited at most `quiet_minutes` 20, then retried anyway). Still over: `NEW-RED` with `wide break`,
  none rerun alone. The first pass's log stays as `<part>-first.log`. Why: a CPU-starved browser suite gave 40-129
  "new" reds a run in the source project, 110-180 min a gate of runs alone.
- **Red history:** each NEW line says what earlier gates saw of that test: `[NEW in 5 gates since 3c5a6ad0]`, or
  `[red in 2 gates, never NEW]` (known there). Read from the per-sha results `.work/ci/<sha8>.json` (never `.only`),
  oldest first by their `at`; the sha judged now is left out. No file of its own, nothing to set. Why (the source
  project): 65 of 83 NEW reds of three parts had been NEW in an earlier gate too, and nothing said so.
- **Lines** (`gate_line.py`): each machine's parts run in a line of their own, each other machine's (a host's
  parts, the old `remote` parts) in a thread beside this one's, each in the plan's order; each part's reds run alone (and its mass-red retry)
  right after its own first pass in its line, not after every part's. The base check and the cap's whole rerun stay
  after all parts. With no remote part: one line, the same order, logs and verdict as one loop. Why (the source
  project): every rerun waited for the second machine's browser suite, 21-25 min of wall time per whole gate.
- **Reuse** (`gate_cache.py`): a part that ran whole and `GREEN` under 12 h ago, on the same machine and the same
  inputs (the blob ids of the sha's tracked files matching its `inputs`, else its `paths`), with the same
  `core/gate` code, the sha's compose file, config, plan options and planned part (never `.kit/`'s known reds), does not run again, a push in between or not: the line shows `unit 3593/0 (reused 3c5a6ad0 41m)`. A
  docs-only commit after a green gate reruns nothing whose `inputs` it misses. A file counts with its mode. A file that
  is no part's (in no part's `inputs`, nor in `docs_only`) counts for every part, here and in the carry: a change of it
  reruns them all. A part that ends red drops what was stored for the same inputs on its machine. **A red ends only by its own
  part** (`core.reds`): see the next point. Stored: only a part that ran whole
  and green; never one with a red, an error, a wait, BUSY, a stop cap, old reds or a reuse, so the
  cache never holds a judgement. An `--only` run may reuse a whole run's part, never the other way. One file a key
  in `.work/ci/cache/`, written whole (temp file, rename), swept after 24 h; a cache fault is a miss.
  `--fresh`: reads nothing, drops what is stored for its parts, stores what runs; `"cache": false`: off.
  - **A part of a `host`** is reused only while that host is the same: its entry in `hosts`, and the name, system, release and
    processor it says of itself (`uname -srmn`), asked once a gate. It does not say: its parts run and are not stored; one line
    says so. An old `remote` part is never reused: nothing asks which machine that is.
  - **A part whose result hangs on more than the files** says `"cache": false` itself: it is never reused and never carried,
    the others are. Such is one that reads a commit's message or mail, the clock or the network: two commits of the same files differ in these.
- **Open reds** (`.work/ci/<sha8>.red`, which only grows): each run of a commit, an `--only` run of one file too, writes a
  line per part that was red or broke, with its red files. The red stays open until a later run of the same commit ran
  that part, with those files in it, and it passed (known reds do not count, as in the verdict). A split part is one
  part: every share must pass. A blind test's red ends when it is no longer blind. A part that never reached its machine
  (unreachable, the tree not sent) is no red: nothing of it ran.
  - **While one is open** the next plain gate of the commit, and every one after it, runs that part whole: never off by
    its `paths` or `--base`, never picked, carried or reused. A passed result does not count: the gate, `wait` and
    `status` put `NOT-GREEN` over it and end with 1, `ship` refuses, and `core.ended` (what `kit merge` asks) says no.
  - **A passed gate that began before a red** does not count again once that red has ended: run a new one.
  - **An old red** (red at the base too, below) is noted as well, and ends only when the part passes with none old in it. It
    passes in the gate that judged it, so `kit merge` takes that, but every later plain gate of the commit runs the part
    and judges the red again, at its own base. So `ship` finds it in the result, with its `old_base`: red where
    `origin/main` meets the sha, it goes out as known; green there, it is NEW.
  - **Its part is gone** from the config, or left out here: `GATE <sha8> PRECHECK - an earlier run of this commit was red
    in <part> ...`, exit 6, nothing ran, the red stays open. The line names what fits: run without `--no-remote`, name the
    `remote` or the part again; or, always, make a new commit.
  - **What ships is a range:** a gate also runs each part that its `paths` leave off and that has an open red, an old one
    too, in a commit of `since..sha`: whole. Its result there decides; the line below stays and never blocks. One that
    its `paths` run anyway is never picked then, and carries the files that were not red. What was red runs in each gate of
    the range, also once it was mended: its cause may be none of the part's inputs, a document too, so nothing tells when
    it is back. With it runs each test file that changed since that red: the red test may be in it now. Only a pass since
    that red stands for a run, of a commit with the very same files: the same commit again, a merge that changed nothing.
  - **The red test may be in another part now** (its part renamed, split, or gone and its name taken): a red is held against
    its own part and against each part of this gate that the gate which noted it had not (its line names them). Each of them whose
    machines this machine's config names runs whole in each gate of the range, until it is published. No other part runs
    for it, so one that cannot pass here holds nobody up; one that is new in the range does: give it a `host` and another name by `kit own`, or, on the owner's yes, take it out until the range is published. A `host` alone is not enough: its own red asks for it by name.
    When its line is of an older kit, which did not name them, and the red part is gone: every part, as for a line that
    cannot be read, and then one that cannot pass here does hold the range up; the same two ways lead out.
  - **Not seen: a test moved into a part that the red commit had already,** or two parts that exchanged their names.
  - **Not seen: a mending taken back after the ship.** The red commit is published then, so it is in no range.
    A red noted in a commit below after the gate was planned: `ship` refuses, `NOT-GREEN: a commit below it, <sha8>, is red
    in <part> ...`; gate the sha again, that gate knows it. Closed since: no refusal. The result's `below` lists the lines
    (`[sha8, line]`) its gate knew; an older result has none, so an open red below asks for one more gate.
  - **A line that cannot be read** (a gate killed while it wrote) is an open red of every part: a plain gate that runs
    them all green ends it. In a commit below: of every part whose machines this machine's config names.
  - Cost: an `--only` run that only broke (a wrong filter) makes that part run whole once more.
- **Carry** (`gate_cache.py`; a part with `files_cmd`, `match` and `junit`, run on this machine): a lane's later head
  runs only the test files its fix touched and carries the rest from the newest earlier gate of the lane that ran
  them. A file is carried when that gate's sha is an ancestor of this one, under 12 h old, with the same `core/gate`
  code, compose file, config and planned part; its part ran whole (no error, wait, BUSY, stop, cap, wide break,
  unjudged red or reuse); the file held no red there, nor in a later run of this commit or one below it (`<sha8>.red`, and "What ships is a range" above); and the diff since touches neither the file nor a non-test file
  of the part's `inputs` (one does: every file runs). `plan` names it: `carry=(1 run: tests/t_b.py; 2 carried from
  3c5a6ad0)`; the line: `unit 41/0 (carried 3c5a6ad0, 2 files)`. All carried: no run, the counts of the gate it came
  from. Only green files carry, so no judgement is carried; the reds of the files that run are judged as any first
  pass's. A carried file keeps the sha it ran at, so a third head carries it from there. Never on `--only`, a sha in
  the base, `--fresh` or `"cache": false`. Why (the source project): a lane's fix re-gate ran the whole part to rerun
  one red test file.
- **Pick** (`gate_pick.py`; a part with `pick`, `files_cmd`, `match` and `junit`, run on this machine): an `auto`
  gate runs only the test files the diff reaches, by the project's map file (the part's `pick`, read at the gated sha):
  `{"whole": [globs], "map": [{"paths": [globs], "tests": [globs]}], "imports": true}`. A changed test file runs
  itself; a changed file of the part's `inputs` (else `paths`) runs the tests of each `map` row it matches, each test
  file named by a part of its path (`src/ui/legend.py` runs `tests/test_legend.py` and `e2e/legend.spec.ts`), and
  with `imports` each Python test file importing it. A `whole` hit, a file no rule takes, no map, a map error or an
  empty pick runs the part whole, never empty. `plan` names it: `pick=(3 of 41 files: tests/test_ui.py ...)` or
  `pick=(no rule takes src/x.c: runs whole)`. The order then sorts the picked files; the cap and the base check run on
  them unchanged. A picked part did not run whole, so reuse never stores it; a carry takes only files it ran.
  `--parts` and `--only` never pick. Why (the source project): its API tests ran whole for every diff.
- **Hold** (`gate_hold.py`; a `heavy` part, run on this machine): a ship gate (a whole `run`, not `--only`, of local
  `main`'s head) and any other gate never run their heavy parts at once; the gate begun first goes first. A ship gate
  holds `.work/ci/ship-gate` (`<sha8> <time>`, its pid, its start) from its start to its end and, before its first
  part, waits for each gate with a heavy part begun before it (`.work/ci/hold/`), at most `wait_minutes`
  (`gate_wait_minutes` with `--queue`), else `HELD`, nothing run. Another gate's heavy part held by it runs after the
  rest (the log: `held: perf waits for the ship gate 3c5a6ad0 since <time>`), then waits at most `wait_minutes` and
  runs as planned, or is `WAITED`: never fewer tests, never GREEN while held. `uncapped`, the wide rerun and the base
  check's runs of a heavy part wait the same way. A dead gate's marker or ticket is dropped at the next look.
  `kit gate hold` prints the ship gate running now. Why (the source project): a lane's chained gates
  ran their browser suites inside a ship gate and starved its suite into a 60-min timeout.
- **Fail-first order** (a part with `"order": true`): its tracked files matching `match` run as two runs of
  `files_cmd`: first the files of its tests red in the last 20 gates (most gates first) and the files the diff changed,
  then the rest, so a real red shows in minutes. Its own run, since a runner may sort the files it is given. Every file
  still runs: one count, one red list, the part's `timeout` for both; run 2 logs to `<part>.run2.log`. Nothing red
  before and nothing changed: its `cmd`, once. `plan` shows it: `order=(1 red before, 2 changed first of 140 files; 3
  then 137 files)`; a part missing a key says `not ordered: ...` and runs whole.
- **A lane's stop cap** (a part with `stop_flag` and `junit`): a lane's first pass gets the flag with `{n}` = `stop_reds`
  (5) plus the `known-reds.json` entries of that part, so a broken lane hears it in minutes; across ordered runs the
  cap left carries over. Never on `main` or a detached tree, a sha already in the base, a remote part, runs alone or
  the rerun below. `plan.txt` shows `stop=7`. Stopped with a new red: `NEW-RED`, and `CAP <part>: stopped at 7 reds
  ...` under the line. Stopped with none new, after the base check below (a red it made old counts as none new): the
  part runs whole once more without the cap in the same gate (its known, green-alone or old reds say nothing of the
  tests it never ran) and that run is judged, its new reds base-checked again; the capped pass's flakes and old reds
  carry over; the capped log stays as `<part>-capped.log`. A run that ends with exactly `{n}` reds counts as stopped (the gate cannot see unrun tests).
- **Old reds (the base check):** each NEW red runs alone 2 times more by its part's `rerun`, in an export of the base
  (the sha's merge-base with local `main`; a head on `main`: with `origin/main`), its `junit` report read each time.
  Red there 2 of 2 at the same `at` with the same first error line: **old**, not the branch's. It leaves `new` for the
  part's `old` (`unit 0/1 (known 0, old 1, new 0)`, so `KNOWN-RED`), with `OLD <part> <id>: ...` under the line and
  a ready `known-reds.json` entry and `docs/QUESTIONS.md` row as its `listing` in the json. Anything less stays NEW with
  the base's words on its line (`; at the base <sha8> run 1: green: new`): green once, another line or error, a bare
  test timeout, a red with no `at`. A red's `at` is `<file>:<line>`, the last line of its own test file in the failure
  text. It runs only where it can spare a re-gate: at most 3 NEW reds, no part ERROR or wide break, every red with an
  `at`, each part with `rerun` and `junit` on this machine, and the gate's minutes at least 3 times the base runs' (the
  `setup` plus 2 runs per red at its own time alone; no such bound for a part whose red of this commit is open: its
  re-gate reuses the rest and is short, so it could never be known). `BASE <sha8>: 1 NEW red(s) run there alone, 1 old` or `BASE not
  run: <why>` under the line; the json keeps `base_run` and, with an old red, `old_base`. Why (the source project): 65
  of 83 NEW reds of three parts in whole gates were old, found again at each retry of 100-160 min.
- **Options:** `--parts a b` (these parts whatever the diff), `--all`, `--base <rev>` (what the diff is measured against;
  default: ci.json's `base`, else local `main`, else `origin/main`: merges land on local main, pushed late), `--no-remote` (this machine only), `--keep` (keep the export), `--stack N` (below). Unknown
  arguments are an error.
- **Locks and the clock:** a locked part takes its lock by trying, never by looking first; its `timeout` starts once
  it holds it, so a wait of any length leaves it its whole budget. The wait has its own limit, `wait_minutes`. While it
  waits, the console (stderr) says who holds it and since when, once per holder: `e2e: waiting for e2e, held by
  lane-b since 2026-11-24T10:00:00`. Its own hold is kept fresh, so a part longer than `lock_minutes` is never taken
  over as stale; a stale one is dropped only while it is still the hold judged stale. It frees only its own hold (a
  timeout too). Its command gets `CI_LOCK_HELD`, so a `core/gate/lock.py` inside it runs without waiting.
- **CPU admission:** each local part not marked `light` runs in one of `cpu_slots` (3) slots, and beside another
  such run only with the CPU under `cpu_max` (90%); a `renderer: "software"` part (a browser drawing on the CPU, as in
  a container) first takes one of `software_slots` (1). Slots are `.work/ci/cpu|software/slot<k>`; a dead gate's slot
  (pid gone or reused) is taken over. A reused pid is seen by its process's start, later than the slot (`lock.started`: on
  macOS and Linux by `ps`); where that cannot be read the slot stays taken until `SLOT_STALE_S` (6 h). The wait counts as the
  wait (`wait_minutes`, WAITED), not the part's `timeout`.
  Remote parts take none. Why: too many gates at once turn into timeout reds (`gate.py`).
- **Waits on record:** each wait and each command's start (`$ <part>`) also go to `.work/ci/<sha8>/gate.log`, the
  gate's pid (and `OPENCODE_SESSION_ID`) to `gate.pid`. That mark is taken exclusively: a second `run` of the same commit and
  mode while it lives prints one `RUNNING` line naming `kit gate wait <sha8>` and exits 4, the live gate's logs left whole. Console lines print on any code page (`?` for what it lacks).
- **Stacks:** a part whose `lock` is a list (`["e2e", "e2e2"]`: two copies of a test stack) takes the first free one,
  first tried first (`MOVED e2e: e2e held by ...: ran on e2e2` under the line); both held, the first freed. `{lock}`
  and `{stack}` (1, 2) in its commands, and `CI_LOCK`/`CI_STACK`, say which it got. `--stack N` pins the Nth (a part
  with fewer keeps its first).
- **Results:** `.work/ci/<sha8>.json` (parts, reds, skipped, `line`, `shipped`) and the logs in `.work/ci/<sha8>/`, in the
  main checkout. Read the line or `status`; open a log only for a red you fix, and then its tail.
- **Wait for a gate started elsewhere:** `kit gate wait <sha>`, one call instead of a sleep loop and a read of the json:
  silent while the gate lives, then its lines (at most 15) and its exit. Without `--only` it takes the later of the
  full and the `--only` run. A result older than the call starts `no live gate: the result of <HH:MM:SS>, <n> min ago`;
  its gate dead with no result after its mark: `DEAD` naming its folder; neither: `NONE`; both exit 1.
- **Cancel a live gate** (`gate_cancel.py`): `kit gate cancel <sha>` kills each live gate of the sha (whole and
  `--only`) with its process tree, frees only the holds stamped with its pid (`gate`/`cpu` slots, `ship-gate`, the
  `hold/` and `line/` tickets, a `.work/*.lock`), writes `<run>/cancelled` (`by`, `at`, `ship`, `pid`) and a line in
  `.work/ci/cancel.log`, and says one `CANCELLED` line each. `status` and `wait` then say `CANCELLED`, exit 1.
  **It stops this run, not the job:** the tick starts the gate of a job or of `main` once more by itself (rule `regate`); `kit drop <job>` stops the job.
  No gate lives: `status`'s lines, nothing changed. The next `run` of the sha clears the mark. It ends no process that
  may be another program with a dead gate's number: begun after the mark, the gate is dead; start not known,
  `NOT CANCELLED`, exit 1.
- **Flow** (`gate_flow.py`, reads only): `kit gate flow [--days 7] [--until "2026-12-07 20:40"]`
  prints one row per day, then `all`: gates finished and per hour, the median wait from `run` to its first part (the
  result's `queued_s`), merges on `main`, a narrow (`auto`) gate's median minutes without and with a `heavy` part,
  READY to merged (a merged branch's first GREEN or KNOWN-RED gate to its merge: median, 90th, over 10 h apart as
  `overnight`), `no pass` (merged heads with no passing gate of their own), and the NEW and old reds. A sha counts
  once (its whole run over its `--only` run); a STOPPED gate never.

## Whose `.kit/` counts

| From | What |
|---|---|
| the gated commit's `.kit/ci.json` | `parts`, `docs_only`, `precheck`, `precheck_minutes`, `setup`, `setup_timeout`, `stop_reds`, `docker`: a batch may move a folder or rename a test command. A key it lacks has its default |
| the main checkout's `.kit/ci.json` | every other key, so no lane lifts a limit all lanes share |
| the main checkout | `known-reds.json`, `blind-ok.json`: no branch excuses its own red |
| `.git/vibecode/machine.json`, this computer's own | over all of them |

- **Which other machines get the code** (`hosts`, `remote`) only this computer's own file says. In `.kit/ci.json` the two
  count for nothing and are named on stderr: a `git pull` can bring that file.
- **Why in git's own folder:** a pull, a merge or a checkout writes nothing there, nor does one that breaks off. The file
  is one for all worktrees, and `git clone` does not copy it. Not so where the owner made git's folder a plain folder
  of the project (`git init --separate-git-dir`): a pull can then write git's own settings too.
- **An older `.work/ci/machine.json` is not read;** each `kit gate` names it. `kit gate take-over` shows all of it and where the
  code would go, and moves it with `--yes`: only the owner does that, or their `build` chat when they ask there. It refuses, exit 1, and changes nothing: a file that git tracks, whose content git holds (a
  merge that broke off leaves one) or that a commit had; one that is no JSON object; and when the new file is there.

- A commit without `.kit/ci.json`: main's is used, one line on stderr says so.
- One that does not parse, or has no `parts` list while main's has parts: `GATE <sha8> PRECHECK - .kit/ci.json: <error>`, exit 6, nothing ran.
- **A new project:** no part named in main or the commit, and the diff is not `docs_only`: the same exit 6. The line says
  that this batch adds the project's own test commands, and shows the shortest valid file. No file, an empty one, one that
  is no JSON object and an empty `parts` list are the same here. `ship` refuses main's file that is no JSON object
  (`CONFIG`): its deploy is not known.
- main's file is read also when a sparse checkout hides it. Gone from the checkout, or no object there, though a good one is
  committed: exit 2, its fix named.
- `ship` reads its settings from the main checkout.

**A gate of the project's own:** with `"gate": "<command>"` in the main checkout's `.kit/kit.json` every word goes to that command (`ship` looks for secrets first), run in the caller's folder; its exit code comes back unchanged. A file it names is the main checkout's. `run`
gets `--attached`. A command that does not start, or a `kit.json` that does not parse: exit 2, never this gate instead.

## `ci.json`: the parts

A new project starts from `kit deploy`'s; its first batch fills a `cmd` left empty. A part:

| Key | Meaning |
|---|---|
| `name`, `cmd` | the part and its shell command, run in the sha's export: the commit's whole tree, whatever a sparse checkout or `git replace` shows, in a detached worktree under `.work/ci/src/`. At the end only that worktree is cleared up, by its name |
| `paths` | globs (fnmatch, `*` crosses folders) of changed files that make it run; `["*"]` = always |
| `inputs` | globs of the tracked files its result depends on, for reuse (above); unset: its `paths` |
| `cache` | `false`: never reused, never carried (Reuse, above): it runs in each gate that plans it. Any value but `true` counts as `false` |
| `junit` | glob of the JUnit XML it writes (relative to the export). Without it the part is one test: exit 0 or red; never list such a part in `known-reds.json`: its one red would hide every later one (fix it, or give it a `junit`) |
| `no_tests` | `true`: this part may end with no test run. Without it a `junit` part whose report shows no test passed or failed is `ERROR`, and so is a part of another machine that names no `junit`. With it such a part's exit 0 counts once its log has the line that only a shell which ran the command writes |
| `rerun` | the command for one red alone: `{id}`, `{name}`, `{classname}`, `{file}` from the report; the base check and the count of green runs alone read its `junit` report, so it writes one |
| `files_cmd`, `match` | `--only` with files: a file matching `match` runs `files_cmd` with `{files}`; `file:<line>` (one test by its line) matches as the file and is passed as given |
| `order` | `true`: the fail-first order (above); needs `files_cmd`, `match`, `junit`, and a part on this machine |
| `pick` | the map file's path in the repository (`core/gate/pick.json`): the test pick (above); unset: no pick |
| `stop_flag` | the runner's stop flag with `{n}` (pytest `--maxfail={n}`, Playwright `--max-failures={n}`): a lane's cap (above); empty: never capped |
| `timeout` | minutes; past it the part's process tree is killed and the part is ERROR |
| `lock` | a machine lock name (the same `.work/<name>.lock` a hand run takes with `core/gate/lock.py`, the one module both use), or a list of them (stacks, above); waits up to `wait_minutes` |
| `heavy` | BUSY instead of a run while a process in `busy.processes` runs (a game, a render, another benchmark); never at once with a ship gate's heavy parts (Hold, above) |
| `light` | takes no CPU slot (a type check, a lint: little CPU) |
| `renderer` | a browser part's: `software` (takes a software slot), `gpu`, or `any` (no browser; the default). A known red's `renderer` limits it to those parts |
| `docker` | run inside the compose service (`docker.compose`, `docker.service`), the export mounted at `/src`, `TMPDIR=/tmp` |
| `remote` | run on the second machine over ssh (`remote`: `name`, `ssh`, `repo`, `git`); the sha is pushed there first. ssh never prompts (`BatchMode`) and gives up on an unreachable host in 20 s; git's pushes and fetches get the same bounds (`GIT_SSH_COMMAND`, unless you set your own) |
| `host` | run on that host of `hosts` (Hosts, below): the sha's tree is sent, its `junit` comes back |
| `split` | host names: the part's test files cut among them, one part per host (Split, below); needs `files_cmd`, `match`, `junit` |
| `suite` | parts running one test suite on different machines share it: a test each of them skipped is BLIND (below) |

Top level: `base`, `lock_minutes` (50: a hold older is stale), `wait_minutes` (180: a longer wait is WAITED), `cpu_slots`, `cpu_max`, `software_slots` (above; 0 slots: off), `gate_slots`, `gate_wait_minutes`, `precheck`, `precheck_minutes`, `wide_least`, `wide_share`, `quiet_cpu`, `quiet_minutes`, `stop_reds` (above; 0: no cap), `cache` (reuse, above; `false`: off), `setup` (once per export, e.g. installing dependencies), `docs_only` (globs of a
diff that redeploys nothing), `ship.deploy` (the command that redeploys the owner's app), `ship.health` (a URL that
must answer 200 after it). This machine's overrides, which the owner writes or asks for in OpenCode's `build` chat, stand in `.git/vibecode/machine.json` (merged over `ci.json`):
`name`, `busy`, `remote`, `hosts` (below), `ship` (above), `timeouts` per part, the slot keys.

Most runners write JUnit with one flag: pytest `--junitxml`, vitest/jest/Playwright a `junit` reporter, `go test` via
`go-junit-report`, cargo-nextest `--profile ci`. Write it under `.work/junit/` so it never lands in git.

## Ship

`kit gate ship <sha>` publishes `main` at exactly that sha, once it has passed its gate. `main` may have moved on since:
what stands above the sha is not pushed, and `HEAD` is not looked at (but for a deploy, below).
- main's `.kit/ci.json` is there but empty or no JSON object: `CONFIG`, exit 1, nothing done; correct it by `kit own`, then ship again.
- It needs a git remote `origin`: with none it refuses, `NO REMOTE`, nothing done.
- `main` here is the project's main branch: `master` where there is that one and no `main`.
- **The newest run of the sha counts,** never an older green one: it runs: `NOT-NOW`, exit 3; it was killed, cancelled or
  its json cannot be read: `NOT-GATED`; a red of it is open, or came after that gate began, an `--only` run's too: `NOT-GREEN` (Open reds, above). A run is known by the name in its
  `gate.pid` and its json (`run`), not by the files' times. A gate that begins during the ship stops it before the push.
- **A secret** in any commit that origin lacks, also one that a later commit takes out: `SECRET`, exit 1, nothing pushed. By its name or
  as a key in a line, as `kit send` looks for it (`../branch/README.md`). Asked last, of a sha that may go out else. What holds none, such
  as a `.env.example`, the owner pushes by the line that it prints; then the same ship once more: it does the deploy, which is owed by then.
  Before a project's own `gate` it is asked first, and names no line: whether the sha may go out only that gate knows.
- After a fetch it refuses, exit 1, nothing pushed: `NOT-IN-MAIN`; `NOT-GATED` (no gate of this sha, or not
  every part of its `ci.json` ran, below); `NOT-GREEN`; `NO MAIN` (origin has none); `PUSH-URL` (a push to `origin` goes to
  another repository than a fetch from it); `MOVED` (origin/main moved:
  merge it and gate again); `UNTESTED` (the gate's diff starts at `since`, which origin/main lacks: a merge below the
  sha was never tested).
- **Which part may be missing:** one the plan itself skipped (`no file of its paths changed`), in a gate whose `since`
  is the very commit `origin/main` stands on. So gate what you ship with `kit gate run <sha> --base origin/main`. Ship
  reads the diff again and does not trust the reason in the json. Any other gap is refused: `--only`, `--parts`,
  `--no-remote`, another base, no reason. A reused part did run.
- **A path no part has in its `paths`** makes the plan run nothing for it. Ship then refuses, also when every part ran for
  other paths, and names the path: give it to a part by `kit own`, or gate with `--all`. Paths in `docs_only` need no part. A
  `ci.json` without parts ships only those.
- Old reds ship only judged at the sha's merge-base with `origin/main` as fetched (`old_base`): a gate run before the
  fast-forward onto `main` judged them at local main's tip, where another branch's unshipped red is old too. Else
  `NOT-GREEN: 1 old red(s) judged at <sha8>, not at origin/main's <sha8>: gate it again`. Shipped, the line names them,
  `old=<part>:<id>`: whoever ships has each `listing` put in: the entry by `kit own`, its row by a commit in `docs/`.
- Then: the push of that one commit to that one branch, never forced, no tag, whatever git's settings add, and a look that
  origin holds it now; the deploy (`ship.deploy`, not for a docs-only diff) and its health check; the remote's
  fast-forward. What `ship.deploy` prints stands in `.work/ci/deploy.log`, its errors in `deploy.err.log`; if it fails, the line names both.
- **Again is safe.** A sha in `origin/main` already, as origin says now: `OK in origin/main already`, exit 0, nothing pushed.
- **Published and deployed are two facts.** From before the push until they worked, the deploy and the other machine's
  fast-forward are owed, in `.work/ci/ship-owed`, whatever later gates say. The next ship of that sha, or of one above
  it, does what is owed, also for a docs-only diff: `OK in origin/main already: deploy=yes`. It does not deploy, and says that
  it is in origin/main with its deploy still owed, when the newest gate was red (`NOT-GREEN`) or runs (`NOT-NOW`). A gate
  that was killed says nothing against it.
- **With an `up` in `.kit/app.json`** (`core/app/README.md`) `ship.deploy` and `ship.health` are not used: the app restarts by it, once,
  together with a merge just before. When nobody can say which version runs then: `NOT-SURE` and why, exit 1, the deploy still owed.
- **A deploy needs the checkout at the sha.** `main` moved on: `NOT-NOW`, exit 3, nothing pushed; the newer one needs its own gate, and the owner's word or their `ship` at `auto`.
- One line: `SHIP <sha8> OK pushed=.. deploy=yes|no remote=ok|skip [new-flaky=..]` or `SHIP <sha8> FAIL <step>: <reason>`.
- Documents a merge must change are the project's: `before_merge` and `after_merge` in `.kit/profile.py`.

## Hosts: parts on other machines

`hosts` in `.git/vibecode/machine.json` lists the machines a part can run on: `{"name": "box", "ssh": "<ssh target>",
"folder": "<folder under its home>", "os": "linux"}`. A part with `"host": "box"` runs there (`hosts.py`).
- Each run sends the sha's tree (`git archive`, over ssh stdin) into `<folder>/runs/<sha8>-<part>`, runs the part's
  `cmd` there, fetches its `junit` back (read like a local part's), and removes the folder. Nothing is installed on the
  host: the script `hosts.HOST` goes with each call; it needs a POSIX `sh`, `tar`, `find` and `df` there.
- `kit gate hosts`: one line per host, `HOST box ci@box:ci/gate ok (linux, 120 GB free)`, or
  `UNREACHABLE` / `REFUSED` with its fix; a part naming a host not in `hosts` is `PART <name> REFUSED`. Exit 1 on any.
- A missing host refuses the plan, naming the entry to add; an unreachable one makes the part ERROR with its fix. A
  host's part never runs on this machine instead. `--no-remote` drops the host parts, as it drops `remote` ones.
- **An answer without a test is no pass:** a part of another machine needs its `junit`, else it is ERROR and nothing is sent
  (a lint: `no_tests`). An old `remote` part brings no report back, so one with tests needs a `host`.
- **A run in which no test ran is ERROR,** not GREEN, when a part was left out (`--no-remote`, no such machine here) or a
  changed file is in no part's `paths` and not in `docs_only`. Its part is called `no-test` and says which. A `no_tests` part
  without a report is no test, whatever it says; a file is a document only when `main`'s own `docs_only` names it too. So a batch
  that brings a new folder of documents is gated once with `--all`; in a project without tests, a part has it in its `paths`.
- **A kit in the project's own files is as any other file there.** The kit lies in the hidden folder, whose jobs have a gate of their own
  (`gate/own.py`).
- A host's part is a remote part: no stop cap, no base check, no CPU slot here. It is reused as one of this machine is (Reuse, above).
- An old single `remote` reads as a host for `kit gate hosts` (its `repo` is the folder); its parts keep the push and
  worktree above.

## Split: one part's files over several hosts

A part with `"split": ["box", "box2"]` becomes `<part>-box` and `<part>-box2` (`shares.py`), each a host part running
its share of the part's files through `files_cmd`: its `--only` files, else every tracked file its `match` takes.
- A share follows each host's `tests_per_min` in its `hosts` entry: a file weighs its size in bytes, heaviest first,
  each to the host that would end it soonest. A host with no `tests_per_min` counts as the mean of those given, else 1.
- The plan line says each share: `run  unit-box [box]: 41 of 120 files`. A host cut to no file is left out.
- Known reds listed for the part hold on its shares; for blind tests its shares are one part (each must have run).
- Refused, with its fix: a host not in `hosts`, a `tests_per_min` of no number over 0, a part with no `files_cmd`,
  `match` or `junit`, no file matching, a share's name already a part. `--no-remote` runs the part whole here, and its
  plan line says so.

## Blind tests

Parts that run one suite on different machines (this one, a host, a container) share a `suite` name. A test every one
of them skipped (its JUnit `<skipped>`) ran nowhere: `skips.py` names it under the gate's line, `BLIND unit t::a:
skipped on every machine (unit: <reason>; unit-box: <reason>)`, and the line shows `blind <n>`.
- One whose test file the diff changed makes the gate NEW-RED: a lane's new test that runs on no machine is no test.
- `blind-ok.json` lists the accepted ones, each `{"id", "reason", "date"}`: named nowhere, judged by the reviewer.
- A suite with a part that did not run (an error, a wait, BUSY, not planned) shows `blind <n> (? <suite>)`: no test of
  it can be called blind. A suite part needs its `junit`.

## Known reds

`known-reds.json` lists the reds a merge may carry: `part`, `test` (the whole JUnit id
`<classname>::<name>`; or with `title` the classname, and the whole name in `title`: a piece of a name matches nothing), `kind` (`red` or `flake`), `machines`
(`["any"]` or names), `renderer` (optional: only parts drawing that way), `at` (optional, an old red's: failing at
another line it is not known), `why`, `source`. A red seen on one machine or
renderer only is scoped by those and the test's title, never by its line alone. **Each one also has its `docs/QUESTIONS.md` row**; once the test has been green for two full gates, the coordinator has the entry taken out by `kit own`, and then the librarian drops the row.

## Set up a machine

**In Docker, for a project whose owner wants it:** the gate's parts run in one `ci` image, the same on every host.
1. On the owner's yes, install Docker Desktop (or Docker Engine) and Python 3.10 or later (`python3`).
2. Add a `Dockerfile.ci` with the toolchain and a `docker-compose.ci.yml` beside it:
   ```yaml
   services:
     ci:
       build: { context: ., dockerfile: Dockerfile.ci }
       profiles: [ci]
   ```
   Build once: `docker compose -f docker-compose.ci.yml --profile ci build ci`. Mark the parts `"docker": true`.
3. A part that needs the host (a GPU, a real browser window, a perf suite on the reference machine) stays a host part.

Each gate run also appends `.work/log/gate.md`: a `GATE` line per run, a `RED` / `FLAKY` line per new red or flaky test
with its part and machine. A failed write never fails the gate.

**macOS:** run it as `kit gate ...`. Over ssh, Docker Desktop's keychain can block `docker`: set
`DOCKER_CONFIG` to a config without `credsStore` for those runs.

**A second machine:** the owner adds it to `hosts` (Hosts, above), or asks for it in OpenCode's `build` chat; then name it by `kit own` on its parts (`"host": "<name>"`), then check it with
`kit gate hosts`. The older way still works: the owner's `remote` in `.git/vibecode/machine.json` (`{"name": "box",
"ssh": "<host alias>", "repo": "<path>", "git": "<host alias>:<path>"}`) and, by `kit own`, `"remote": true` on its parts; the ship
fast-forwards its checkout.
