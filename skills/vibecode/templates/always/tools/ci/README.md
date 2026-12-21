# The local CI gate (`tools/ci/`)

One call per sha: it runs what the diff needs on a clean checkout of that sha, reruns each red alone, and prints **one
status line**. Stdlib Python only; Windows, macOS and Linux. The project's stack lives in `ci.json`, not in the code.

`gate.py` is the command; its code sits in 12 files beside it, each importing only those before it: `gate_core.py`
(config, `run`, `git`, pid liveness), `gate_slots.py` (CPU slots, precheck), `gate_queue.py` (gate slots, the gate line, the urgent gate), `gate_hold.py` (the ship
gate's hold), `gate_part.py` (one part, its JUnit), `gate_base.py` (the base check), `gate_reds.py` (reruns, the cap, the verdict), `gate_line.py` (the run loop), `gate_history.py` (the history
log, fail-first order), `gate_pick.py` (the test pick), `gate_cache.py` (part reuse, the carry), `gate_ship.py`
(`take`, `wait`, `status`, `ship`), `gate_cancel.py` (`cancel`). Copy or upgrade them together with `lock.py`.

## How it is called

```
python3 tools/ci/gate.py plan <sha>              # what would run, and why (no run)
python3 tools/ci/gate.py run <sha>               # the gate (foreground, one call, long timeout)
python3 tools/ci/gate.py status <sha>            # the last run's line again, the gate slots, the line
python3 tools/ci/gate.py wait <sha> [--only]     # silent while its gate lives, then its lines (<= 15) and exit
python3 tools/ci/gate.py cancel <sha>           # its live gate's tree killed, its own slots, tickets and locks freed
python3 tools/ci/gate.py ship <sha> --batch <id> --what "<what>" [--try "<try>"] [--dry-run]
python3 tools/ci/gate.py run --only unit tests/test_x.py   # a lane's quiet run: <= 15 lines, never shippable
python3 tools/ci/gate.py run <sha> --stack 2     # each locked part on the 2nd lock of its `lock` list
python3 tools/ci/gate.py run <sha> --queue       # all gate slots taken: wait in the line, not HELD
python3 tools/ci/gate.py run <sha> --fresh       # reuse no part; what runs green is stored
python3 tools/ci/gate.py hosts                   # each other machine reached, or its refusal and its fix
python3 tools/ci/gate.py mutate <sha>            # the opt-in mutation tool on the diff's files (Mutation, below)
```

- **Status line:** `GATE <sha8> <VERDICT> 2m52s | types ok | unit 3593/0 | e2e 151/5 (known 4, alone 1, new 0) | shipped: no`.
  Each new red follows on its own line: part, test id, `alone g/n`, first error line, log. The classes count failed
  tests, so `known + alone + waited + old + new` is the part's red count; one id failing twice in a run (two projects or
  browsers, a loop) is one red, rerun and judged once, with `tests: 2` in the json.
- **Verdicts** (exit 0 for the first two, 3 for `STOPPED`, else 1):
  - `GREEN`: nothing red.
  - `KNOWN-RED`: every red is listed in `known-reds.json`, or green alone 2 of 2 (3 of 3 for a listed `flake`).
    An unlisted red green alone 2 of 2 is named **new-flaky** (in the line, the json and the ship's line): whoever ships
    lists it in `known-reds.json` as a `flake` with its `docs/QUESTIONS.md` row.
  - `NEW-RED`: a red the batch owns.
  - `WAITED`: a part's lock or CPU slot stayed taken past `wait_minutes` (180) and the part never ran: `WAITED e2e: 180 min for e2e,
    held by <who> since <time>` under the line. No test counted red; run again when the holder is done. A wait of the
    runs alone does the same: their reds are `unjudged` (`e2e 5/2 (known 1, waited 1, new 0)`), never NEW.
  - `BUSY`: a `heavy` part was skipped (a listed process runs). Run again later.
  - `ERROR`: the gate or a runner broke (no JUnit report, a timeout, exit non-zero with no red, no `cmd` set). Read the log.
  - `STOPPED`: a newer head of the same branch started its gate (stop-older, below), or its branch moved on or went
    while it waited in the line (stale head, below); the parts run so far are kept.
- **Refused before any part** (nothing run, nothing judged):
  - `GATE <sha8> HELD - ...`, exit 3: every gate slot taken and no `--queue`, or `gate_wait_minutes` in the line.
  - `GATE <sha8> PRECHECK - ...`, exit 6, nothing queued: the precheck (below) refused, its fix on the line.
- **Gate slots and the line:** a whole gate (not `--only`) with a local part not marked `light` holds one of `gate_slots`
  (2) slots, `.work/ci/gate/slot<k>`, from its first part to its end. Why (the source project, 713 gates): a whole
  gate took a median 31 min alone, 36 beside 1 other, 54 beside 2, so 3 at once end no more gates an hour than 2. With
  `--queue` it waits first-come in `.work/ci/line/`, says its place when it changes, at most `gate_wait_minutes`
  (300). 0 slots: off.
- **Stop-older:** a lane that commits a fix while its gate waits or runs starts a second gate of one branch. The newer
  whole `run` writes `stop` into the folder of each live whole gate of its branch whose sha is an ancestor of its own;
  that gate ends `STOPPED` at its next wait or part. Never on `main`, never by or to an `--only` run.
- **Urgent:** `gate.py run <sha> --urgent --why "<reason>"` (`--queue` implied; no `--why`: exit 2) ranks its ticket
  `1` in the gate line (`gate_queue.py`): after a ship gate's `0`, before every other gate's `2` whatever its start; a
  ship gate begun before it still holds its heavy parts. One at a time: `.work/ci/urgent` (`<who> <time>`, `pid <n>`,
  `why <reason>`); a second while it lives is `HELD`, exit 3; a dead one's is taken over; `cancel` frees it. Each reason
  goes to `.work/ci/urgent.log`; `status` names the urgent gate. A ticket of a gate begun before the ranks sorts after
  `0` and before `1`.
- **Stale head:** a gate still waiting in the gate line whose branch moved on or is gone gates a head no one merges.
  The team tier's watchdog (`tools/work/watchdog.py`, every 5 min) writes its `stop` (`gate_slots.stale_queued`,
  `stop_stale`), so it ends `STOPPED` in the line, nothing run, and says `WATCH[gate-stale-<sha8>]`. Never a gate
  holding a slot, an `--only` run or `main`.
- **The precheck** (a lane's whole gate; skipped for `--only` and a sha already in `main`) refuses in seconds when:
  - `--base` is older than the sha's fork with local `main` (the plan would run main's own changes too; it names the
    `--base` to use);
  - `ci.json`'s `precheck` command fails in the worktree whose HEAD is the sha (the caller's first: main's `gate.py`
    run from a lane's folder checks the lane), within `precheck_minutes` (2); skipped when no worktree's HEAD is the
    sha, that tree has uncommitted changes, or it times out. Empty (the default): no command;
  - the sha lacks the commit named by the first word of `main`'s `tools/ci/floor.txt` (raise it when a `tools/ci`
    change must reach every lane before it gates; no file: no floor).
  A `tools/ci` commit on `main` the sha lacks is one `merge main` line, not a refusal.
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
- **Reuse** (`gate_cache.py`): a part that ran whole and `GREEN` on this machine under 12 h ago, on the same
  inputs (the blob ids of the sha's tracked files matching its `inputs`, else its `paths`), with the same
  `tools/ci` code (`known-reds.json` and `blind-ok.json` left out), compose file, config, plan options and planned
  part, and the same `origin/main`, does not run again: the line shows `unit 3593/0 (reused 3c5a6ad0 41m)`. A
  docs-only commit after a green gate reruns nothing whose `inputs` it misses. Stored: only a part that ran whole
  and green; never one with a red, an error, a wait, BUSY, a stop cap, old reds, a remote run or a reuse, so the
  cache never holds a judgement. An `--only` run may reuse a whole run's part, never the other way. One file a key
  in `.work/ci/cache/`, written whole (temp file, rename), swept after 24 h; a cache fault is a miss.
  `--fresh`: reads nothing, stores what runs; `"cache": false`: off.
- **Carry** (`gate_cache.py`; a part with `files_cmd`, `match` and `junit`, run on this machine): a lane's later head
  runs only the test files its fix touched and carries the rest from the newest earlier gate of the lane that ran
  them. A file is carried when that gate's sha is an ancestor of this one, under 12 h old, with the same `tools/ci`
  code, compose file, config and planned part; its part ran whole (no error, wait, BUSY, stop, cap, wide break,
  unjudged red or reuse); the file held no red there; and the diff since touches neither the file nor a non-test file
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
  `python3 tools/ci/gate_hold.py` prints the ship gate running now. Why (the source project): a lane's chained gates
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
  `setup` plus 2 runs per red at its own time alone). `BASE <sha8>: 1 NEW red(s) run there alone, 1 old` or `BASE not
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
  timeout too). Its command gets `CI_LOCK_HELD`, so a `tools/ci/lock.py` inside it runs without waiting.
- **CPU admission:** each local part not marked `light` runs in one of `cpu_slots` (3) slots, and beside another
  such run only with the CPU under `cpu_max` (90%); a `renderer: "software"` part (a browser drawing on the CPU, as in
  a container) first takes one of `software_slots` (1). Slots are `.work/ci/cpu|software/slot<k>`; a dead gate's slot
  (pid gone or reused) is taken over; a reused pid is seen on Windows only (`gate.py` `started()` reads no start
  time on macOS or Linux), so there such a slot stays taken until `SLOT_STALE_S` (6 h). The wait counts as the
  wait (`wait_minutes`, WAITED), not the part's `timeout`.
  Remote parts take none. Why: too many gates at once turn into timeout reds (`gate.py`).
- **Waits on record:** each wait and each command's start (`$ <part>`) also go to `.work/ci/<sha8>/gate.log`, the
  gate's pid (and `OPENCODE_SESSION_ID`) to `gate.pid`; `coord-beat.py` shows the live ones as its `waiting:` line,
  never those of a gate whose pid is gone. That mark is taken exclusively: a second `run` of the same commit and
  mode while it lives prints one `RUNNING` line naming `gate.py wait <sha8>` and exits 4, the live gate's logs left whole. Console lines print on any code page (`?` for what it lacks).
- **Stacks:** a part whose `lock` is a list (`["e2e", "e2e2"]`: two copies of a test stack) takes the first free one,
  first tried first (`MOVED e2e: e2e held by ...: ran on e2e2` under the line); both held, the first freed. `{lock}`
  and `{stack}` (1, 2) in its commands, and `CI_LOCK`/`CI_STACK`, say which it got. `--stack N` pins the Nth (a part
  with fewer keeps its first).
- **Results:** `.work/ci/<sha8>.json` (parts, reds, skipped, `line`, `shipped`) and the logs in `.work/ci/<sha8>/`, in the
  main checkout. Read the line or `status`; open a log only for a red you fix, and then its tail.
- **Wait for a gate started elsewhere:** `gate.py wait <sha>`, one call instead of a sleep loop and a read of the json:
  silent while the gate lives, then its lines (at most 15) and its exit. Without `--only` it takes the later of the
  full and the `--only` run. A result older than the call starts `no live gate: the result of <HH:MM:SS>, <n> min ago`;
  its gate dead with no result after its mark: `DEAD` naming its folder; neither: `NONE`; both exit 1.
- **Cancel a live gate** (`gate_cancel.py`): `gate.py cancel <sha>` kills each live gate of the sha (whole and
  `--only`) with its process tree, frees only the holds stamped with its pid (`gate`/`cpu` slots, `ship-gate`, the
  `hold/` and `line/` tickets, a `.work/*.lock`), writes `<run>/cancelled` (`by`, `at`, `ship`, `pid`) and a line in
  `.work/ci/cancel.log`, and says one `CANCELLED` line each. `status` and `wait` then say `CANCELLED`, exit 1;
  `coord-beat.py` too. No gate lives: `status`'s lines, nothing changed. The next `run` of the sha clears the mark.
- **Flow** (`gate_flow.py`, reads only): `python3 tools/ci/gate_flow.py [--days 7] [--until "2026-12-07 20:40"]`
  prints one row per day, then `all`: gates finished and per hour, the median wait from `run` to its first part (the
  result's `queued_s`), merges on `main`, a narrow (`auto`) gate's median minutes without and with a `heavy` part,
  READY to merged (a merged branch's first GREEN or KNOWN-RED gate to its merge: median, 90th, over 10 h apart as
  `overnight`), `no pass` (merged heads with no passing gate of their own), and the NEW and old reds. A sha counts
  once (its whole run over its `--only` run); a STOPPED gate never.

## `ci.json`: the parts

The deploy fills `types` and `unit` from the set-up's answers `GATE_TYPES` and `GATE_UNIT` (`deploy.py`); the first
batch (`bootstrap`, or `gate` on an existing project) fills a `cmd` left empty. A part:

| Key | Meaning |
|---|---|
| `name`, `cmd` | the part and its shell command, run in the sha's export (a detached worktree under `.work/ci/src/`) |
| `paths` | globs (fnmatch, `*` crosses folders) of changed files that make it run; `["*"]` = always |
| `inputs` | globs of the tracked files its result depends on, for reuse (above); unset: its `paths` |
| `junit` | glob of the JUnit XML it writes (relative to the export). Without it the part is one test: exit 0 or red; never list such a part in `known-reds.json`: its one red would hide every later one (fix it, or give it a `junit`) |
| `rerun` | the command for one red alone: `{id}`, `{name}`, `{classname}`, `{file}` from the report; the base check reads its `junit` report, so it writes one |
| `files_cmd`, `match` | `--only` with files: a file matching `match` runs `files_cmd` with `{files}`; `file:<line>` (one test by its line) matches as the file and is passed as given |
| `order` | `true`: the fail-first order (below); needs `files_cmd`, `match`, `junit`, and a part on this machine |
| `pick` | the map file's path in the repository (`tools/ci/pick.json`): the test pick (above); unset: no pick |
| `stop_flag` | the runner's stop flag with `{n}` (pytest `--maxfail={n}`, Playwright `--max-failures={n}`): a lane's cap (below); empty: never capped |
| `timeout` | minutes; past it the part's process tree is killed and the part is ERROR |
| `lock` | a machine lock name (the same `.work/<name>.lock` a hand run takes with `tools/ci/lock.py`, the one module both use), or a list of them (stacks, above); waits up to `wait_minutes` |
| `heavy` | BUSY instead of a run while a process in `busy.processes` runs (a game, a render, another benchmark); never at once with a ship gate's heavy parts (Hold, above) |
| `light` | takes no CPU slot (a type check, a lint: little CPU) |
| `renderer` | a browser part's: `software` (takes a software slot), `gpu`, or `any` (no browser; the default). A known red's `renderer` limits it to those parts |
| `docker` | run inside the compose service (`docker.compose`, `docker.service`), the export mounted at `/src`, `TMPDIR=/tmp` |
| `remote` | run on the second machine over ssh (`remote`: `name`, `ssh`, `repo`, `git`); the sha is pushed there first. ssh never prompts (`BatchMode`) and gives up on an unreachable host in 20 s; git's pushes and fetches get the same bounds (`GIT_SSH_COMMAND`, unless you set your own) |
| `host` | run on that host of `hosts` (Hosts, below): the sha's tree is sent, its `junit` comes back |
| `split` | host names: the part's test files cut among them, one part per host (Split, below); needs `files_cmd`, `match`, `junit` |
| `suite` | parts running one test suite on different machines share it: a test each of them skipped is BLIND (below) |
| `docs` | `false`: skipped (`docs only` in the plan) when each changed file matches `docs_only`, as a type check or a unit suite no doc can break; unset: it runs on docs too |

Top level: `base`, `lock_minutes` (50: a hold older is stale), `wait_minutes` (180: a longer wait is WAITED), `cpu_slots`, `cpu_max`, `software_slots` (above; 0 slots: off), `gate_slots`, `gate_wait_minutes`, `precheck`, `precheck_minutes`, `wide_least`, `wide_share`, `quiet_cpu`, `quiet_minutes`, `stop_reds` (above; 0: no cap), `cache` (reuse, above; `false`: off), `nightly` (below), `setup` (once per export, e.g. installing dependencies), `docs_only` (globs of a
diff that redeploys nothing), `ship.deploy` (the command that redeploys the owner's app), `ship.health` (a URL that
must answer 200 after it). This machine's overrides go in `.work/ci/machine.json` (git-ignored, merged over `ci.json`):
`name`, `busy`, `remote`, `hosts` (below), `ship`, `autodeploy` (below), `timeouts` per part, the slot keys.
`mutate`: Mutation, below.

Most runners write JUnit with one flag: pytest `--junitxml`, vitest/jest/Playwright a `junit` reporter, `go test` via
`go-junit-report`, cargo-nextest `--profile ci`. Write it under `.work/junit/` so it never lands in git.

## Mutation: is a test tied to the code (opt-in)

A test that passes whatever the code does stays green in every gate. `gate.py mutate [sha] [--base main]` runs the
project's mutation tool (mutmut, Stryker, cargo-mutants: whatever the stack has) on the diff's files only, from the
tree at that commit: `ci.json` `"mutate": {"cmd": "<tool> {files}", "paths": ["src/*.py"], "timeout": 20}` (`{files}`:
the changed files matching `paths`, quoted; `timeout` in minutes). Its line, `MUTATE <sha8> exit <n> on <k> file(s)
... (log .work/ci/<sha8>.mutate.log)`, is advice for the reviewer, who reads the surviving mutants in the log: never
part of a gate's verdict, its result file or a merge's checks. An empty `cmd`, the default, is off (`MUTATE off`).

## Ship

`ship` only after a **GREEN or KNOWN-RED gate of that very sha**, from the worktree that has `main` checked out at it:
- It needs a git remote `origin` (it fetches and pushes there): with none it refuses first, `NO REMOTE`, naming
  `git remote add origin <url>`, nothing done.
- It refuses with `NOT-GATED` (no full gate of this sha; an `--only` run is not one), `NOT-GREEN`, `MOVED` (origin/main
  moved: merge it and gate again; no auto-merge), `ROADMAP` (the batch's `docs/ROADMAP.md` row is not ✅; `--no-roadmap`).
- Old reds ship only judged at the sha's merge-base with `origin/main` as fetched (`old_base`): a gate run before the
  fast-forward onto `main` judged them at local main's tip, where another branch's unshipped red is old too. Else
  `NOT-GREEN: 1 old red(s) judged at <sha8>, not at origin/main's <sha8>: gate it again`. Shipped, the line names them,
  `old=<part>:<id>`: whoever ships commits each `listing` (the entry and its row).
- Then, in order: the merge log (`tools/work/merge-log.py` into `docs/MERGES.md`) and its commit, the push, the vault (if
  `tools/vault/` exists), the deploy (not for a docs-only diff) and its health check, the remote's fast-forward.
- One line: `SHIP <sha8> OK pushed=.. deploy=yes|no vault=w/m remote=ok|skip [new-flaky=..]` or
  `SHIP <sha8> FAIL <step>: <reason>`. A FAIL leaves the steps after it to do by hand, in that order.

<!-- if:ci_farm -->## Nightly: a whole run of main at idle

`nightly.py` runs `gate.py run <main's head> --all --fresh --queue` from the main tree once a night, so a `main` red the
lanes' narrow gates skip gets an owner within a day. It never ships and never pushes.
- Call `python3 -I tools/ci/nightly.py tick` every 30 min from cron or the system's scheduler. It starts the run when
  all hold: the local hour is in `nightly.hours` (`[1, 7]`: 01:00-06:59; `[22, 4]` wraps midnight), `main` moved since
  the last nightly, that one began a day ago or more, no gate lives, the last gate ended `nightly.idle_minutes` (30) ago
  or more, the CPU is under `nightly.idle_cpu` % (40).
- `python3 -I tools/ci/nightly.py --dry`: the next run's reason (`nightly --dry: not due, 12h is outside nightly.hours
  01-07h`, or `due, would start <sha8>`); nothing started or written. `start`: now, no checks. `status`: the last
  nightly's line, `NIGHTLY <sha8> NEW-RED 2 (test_x.py, ..) merges <old>..<sha8> (3)`, and the last tick's.
- On `main` the stop cap is off and no NEW red is judged against `main` itself; its result is a whole gate's
  `<sha8>.json`, so its reds land in the red history like any gate's.
- The trip line, `NIGHTLY trip: <n> NEW reds this week in tests the lanes' plans did not run`, shows over 2 in 7 days:
  a red whose part the range's own plan skipped, or whose file the part's `pick` left out. State:
  `.work/ci/nightly.json`.

## Autodeploy: the app follows main (opt-in per machine)

`"autodeploy": true` in `.work/ci/machine.json` (with `ship.deploy` set): every merge or commit on `main` redeploys the
owner's app by itself, so a merge nobody ships by hand is still running a minute later.
- The vault hook (`tools/vault/hook.py install`) calls `python3 -I tools/ci/autodeploy.py kick` on main: it marks the move,
  starts a detached runner and returns at once. One deploy at a time; a move during a deploy is picked up after it.
- Skipped: HEAD already deployed, or every file since the last good deploy matches `autodeploy_idle` (default:
  `docs_only` plus `tests/*`, `test/*`, `tools/ci/*`, `tools/work/*`, `tools/vault/*`; set your own list in `ci.json`).
- `ship` then waits for that runner instead of building a second time; its FAIL is the ship's `FAIL deploy`.
- `python3 -I tools/ci/autodeploy.py status`: one line (`deploy ok|skip|FAIL <sha8> <hh:mm> <s>s ..`, `| running`),
  exit 1 on FAIL. State and log: `.work/deploy/` in the main checkout. `run` deploys now, in the foreground.
- Off (the default): `kick` prints `deploy: off on this machine` and does nothing.

## `lts` follows main (opt-in per machine)

`"lts": {"to": ["origin"]}` in `.work/ci/machine.json`: every move of `main` is pushed to `lts` on each mirror in `to`
(a git remote's name or a URL; `"branch"` names another branch), so a machine that reads `lts` gets main with no one
asking (`push_lts.py`).
- The vault hook calls `python3 -I tools/ci/push_lts.py kick` on main, after autodeploy's: it marks the move, starts a
  detached runner (it waits 20 s, so a merge and its docs commit go as one) and returns at once.
- Each push is `git push --no-follow-tags <to> <main's sha>:refs/heads/lts`: fast-forward only, never `--force`, no
  fetch. A mirror whose `lts` moved on its own is `refused(..)` for a person to settle; one that does not answer is
  `down(..)`; the next move catches up.
- `python3 -I tools/ci/push_lts.py status`: one line per mirror (`lts origin ok <sha8> <hh:mm>`), exit 1 when one is
  not `ok`. `run`: push now, in the foreground. `run --dry`: the git commands a run gives; none run.
- `python3 -I tools/ci/push_lts.py lag`: `WATCH[lts-lag] <to> lts is not main's <sha8> for <n> min ...` per mirror
  behind a main that stood 15 min or more; nothing else. State and log: `.work/lts/` in the main checkout.
- Off (the default): `kick` and `lag` do nothing; `run` refuses, naming the entry to add.

## Hosts: parts on other machines

`hosts` in `.work/ci/machine.json` lists the machines a part can run on: `{"name": "box", "ssh": "<ssh target>",
"folder": "<folder under its home>", "os": "linux"}`. A part with `"host": "box"` runs there (`hosts.py`).
- Each run sends the sha's tree (`git archive`, over ssh stdin) into `<folder>/runs/<sha8>-<part>`, runs the part's
  `cmd` there, fetches its `junit` back (read like a local part's), and removes the folder. Nothing is installed on the
  host: the script `hosts.HOST` goes with each call; it needs a POSIX `sh`, `tar`, `find` and `df` there.
- `python3 -I tools/ci/gate.py hosts`: one line per host, `HOST box ci@box:ci/gate ok (linux, 120 GB free)`, or
  `UNREACHABLE` / `REFUSED` with its fix; a part naming a host not in `hosts` is `PART <name> REFUSED`. Exit 1 on any.
- A missing host refuses the plan, naming the entry to add; an unreachable one makes the part ERROR with its fix. A
  host's part never runs on this machine instead. `--no-remote` drops the host parts, as it drops `remote` ones.
- A host's part is a remote part: no stop cap, no base check, no reuse, no CPU slot here.
- An old single `remote` reads as a host for `gate.py hosts` (its `repo` is the folder); its parts keep the push and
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

<!-- endif -->## Blind tests

Parts that run one suite on different machines (this one, a host, a container) share a `suite` name. A test every one
of them skipped (its JUnit `<skipped>`) ran nowhere: `skips.py` names it under the gate's line, `BLIND unit t::a:
skipped on every machine (unit: <reason>; unit-box: <reason>)`, and the line shows `blind <n>`.
- One whose test file the diff changed makes the gate NEW-RED: a lane's new test that runs on no machine is no test.
- `blind-ok.json` lists the accepted ones, each `{"id", "reason", "date"}`: named nowhere, judged by the reviewer.
- A suite with a part that did not run (an error, a wait, BUSY, not planned) shows `blind <n> (? <suite>)`: no test of
  it can be called blind. A suite part needs its `junit`.

## Known reds

`known-reds.json` lists the reds a merge may carry: `part`, `test` (the JUnit id `<classname>::<name>`, or with `title`
the file or class plus part of the test's name, so a moved line still matches), `kind` (`red` or `flake`), `machines`
(`["any"]` or names), `renderer` (optional: only parts drawing that way), `at` (optional, an old red's: failing at
another line it is not known), `why`, `source`. A red seen on one machine or
renderer only is scoped by those and the test's title, never by its line alone. **Each one also has its `docs/QUESTIONS.md` row**; the librarian drops both once
the test has been green for two full gates.

**Read at the base, never the branch:** a gate reads `known-reds.json` and `blind-ok.json` as the branch's merge base
with `--base` holds them (a commit already in the base, main's own, reads its own; the plan's `lists`), so a branch
that lists its own red, or an edit not committed, never judges its own gate. A branch that edits either file merges
only with `integrate.py --allow-gate-lists "<why>"`, the why written into the merge message.

## Set up a machine

**Docker-native (the default for a new project):** the gate's parts run in one `ci` image, the same on every host.
1. Install Docker Desktop (or Docker Engine) and Python 3.10 or later (`python3`).
2. Add a `Dockerfile.ci` with the toolchain and a `docker-compose.ci.yml` beside it:
   ```yaml
   services:
     ci:
       build: { context: ., dockerfile: Dockerfile.ci }
       profiles: [ci]
   ```
   Build once: `docker compose -f docker-compose.ci.yml --profile ci build ci`. Mark the parts `"docker": true`.
3. A part that needs the host (a GPU, a real browser window, a perf suite on the reference machine) stays a host part.
4. Each gate run appends `.work/log/gate.md` (a `GATE` line per run, a `RED` / `FLAKY` line per new red or flaky test
   with its part and machine). A failed write never fails the gate.
<!-- if:vault -->   The vault turns it into notes and the `Logs.base` views "Reds by test" and "Flaky by test". The vault's
   hook (`deploy.py` installs it in a git repository; else once per clone): `python3 -I tools/vault/hook.py install` (the
   vault rebuilds when `main` moves; `tools/vault/README.md`).
<!-- endif -->

**macOS:** run it as `python3 tools/ci/gate.py ...`. Over ssh, Docker Desktop's keychain can block `docker`: set
`DOCKER_CONFIG` to a config without `credsStore` for those runs.

**A second machine:** <!-- if:ci_farm -->add it to `hosts` (Hosts, above), name it on its parts (`"host": "<name>"`), then
check it with `python3 -I tools/ci/gate.py hosts`. The older way still works:
<!-- endif --><!-- if:!ci_farm -->a part on another host or split among hosts needs the ci-farm pack; one remote works without:
<!-- endif -->`remote` in `.work/ci/machine.json` (`{"name": "box",
"ssh": "<host alias>", "repo": "<path>", "git": "<host alias>:<path>"}`) and `"remote": true` on its parts; the ship
fast-forwards its checkout.
