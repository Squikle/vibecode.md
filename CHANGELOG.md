# Changelog

**From v3.0.0 to [v3.1.0](#v310)? Tell the owner before it starts: run nothing heavy on this computer until the update is in.** v3.0.0 cuts the
update's tests at 120 minutes, begins once more by itself without a word, and tells its coordinator only when they are lost a second time. In
our try, on a busy computer, they were cut at 125 of 135 files. The tests can take an hour or more.

**Asked to update a project? [UPDATE.md](UPDATE.md) is the way:** from the older kit to the new one, `core/`. What follows renews the older kit only.

Versions are git tags on this repository. An entry says how its version was; where two differ, the newer one holds. To renew the older kit: `deploy.py upgrade` and `status` ([README, Upgrade](README.md#upgrade)).
The per-version sections below say what changed, and for a project deployed before the record, what to merge by hand.

## Everything new since v2.3.0

Entry by entry; all of it is in v3.0.0, whose short form stands below.

### New

- **The owner's last messages survive a shortened chat, word for word** (`tools/work/core_keep.py`, OpenCode): up to
  8 KB of what the owner typed in the coordinator's chat, read from the chat itself, goes into each summary beside the
  core and the checkpoint. A text a program sent is not among them; a key typed in one is masked.
- **How the coordinator decides, one review per batch** (`docs/workflow/coordinator.md`, "How you decide", team and solo):
  the goal on each order, the smallest thing first, "why do we need this?" before something new, nothing of the owner's
  taken out without a yes. The same reviewer finishes after one mend; a fresh second look only for data, keys, guards
  and merge code (the gate's rule `rounds` is unchanged). After a shortening each role opens its brief again.
- **Longer chats: a role on Opus, Sonnet or Fable works to 340,000 tokens and compacts at 350,000**, no longer at about
  120,000 to 150,000, where it forgot too much. GPT-6, Gemini, Grok and Haiku have sizes of their own, under the size at
  which a request gets much dearer; a Haiku helper takes no resume over 95,000. One place: `SIZES` in `tools/work/role_ctx.py`. It holds for a
  role still on the kit's own numbers; a number of the project's own in `roles.json` or its `opencode.json` stays. `machine_check.py` names a
  model that compacts far off its size, with the entry for the project's `.opencode/opencode.json` (pi: as before).
- **Agents ask each other directly** (`tools/work/flow.py say <role or job> "<text>"`, `say.py`, team, OpenCode): one
  question into the other agent's session, which says who asks and that it is not the owner. Nothing goes to an agent
  idle over an hour. None to a chat of another project or without a role. Advice, never an order: new work still goes through the coordinator.
- **A project's `.opencode/opencode.json` switches the owner's own plug-ins `rtk` and `prompt-polish` off** in that
  project: they rewrite commands and the owner's words. Take a name out of `plugins` to keep it. Seen on OpenCode 2.4.1
  and 2.6.6; other plug-ins run as before.
- **No role opens a login file or a key with the read tool** (`tools/work/login_files.json`, `roles.py`): `.env`, SSH,
  cloud, package and agent logins, key files, shell histories. An upgrade brings it to every role, as the list is the
  kit's own file. The shell and `grep` are not held by it.
- **An upgrade keeps your own text of a generated agent**: `.opencode/agents/*.md` still comes new from `roles.json`; one
  changed since its deploy goes to `.work/kit-upgrade/<version>/old/` first.
- **No fresh agent under 5 GB of free memory** (`role_memory.py`, rule `memory`, Windows and macOS): the refusal names the
  number; `min_free_gb` in `roles.json` sets another limit, 0 none. A message to an agent passes.
- **Safety: no pulled file says to which computer your code goes (`tools/ci/gate_core.py`).** A branch of somebody else's could
  bring `.work/ci/machine.json`, also by a merge that broke off; the gate then sent the whole tree to the computer named
  there and said GREEN with no test run, and `push_lts.py` pushed `main` to it. Such a file is refused now, and so are
  `hosts`, `remote` and `lts` in `tools/ci/ci.json`. A `machine.json` that git never had works as before; one that git had goes
  to `.git/vibecode/machine.json`, where no pull writes. Take `gate_core.py` (upgrade step 15). Tests: `tools/ci/tests/test_place.py`.
- **`core/`: a new, smaller kit for OpenCode, early (0.1.0), beside this one.** One chat takes what you want; plain code
  has it built, tested, reviewed and merged. Nothing changes for a project of the kit in `skills/vibecode`: its deploy
  and its upgrade do not touch `core/`. What it is and how to try it: `core/README.md`.
- **`vibecode` opens on a start picture, both questions as menus under it:** the small logo and a few true facts, the
  word `Vibecode.md`, then the project menu and the CLI menu (arrows or a number, Enter; Esc, q or Ctrl+C leave). The
  picture is wide from 116x30, compact from 78x24, else the logo and facts alone. The plain questions come instead
  under 60x11, without a terminal, with `NO_COLOR`, `CI`, `TERM=dumb` or `VIBECODE_ART=0`, and when the picture
  fails. A number only moves the bar, and keys typed before a menu shows are dropped. `²` at the CLI question no
  longer crashes. Modules: `scripts/start_art.py`, `start_art_cells.py` (written by `start_art_scene.py`). Tests: `scripts/tests/test_start_art.py`, `test_vibecode_cli.py`.
- **`vibecode` asks the project first, then the CLI:** the folders that have the kit, this one first and the default,
  the rest by last use, each with its branch, last CLI and last use. A folder without the kit is the last row, `set up
  vibecode here`, never the default while there is another project. The CLI, the upgrade and the git calls run in the
  picked folder. Found beside this folder and beside each project started before (`~/.vibecode-projects.json`), one
  level deep, worktrees left out but the one you are in; one that gives no answer within a second is shown as `not
  reachable`. With `--env`, a subcommand, no terminal or one row only, nothing is asked. Module:
  `scripts/projects.py`. Tests: `scripts/tests/test_projects.py`, `test_vibecode_cli.py`.
- **`/catchup`: a catch-up after time away** (every setup; `.opencode/commands/catchup.md`,
  `docs/workflow/catchup.md`): four stages. The live state read today and sorted into verified, unknown and waiting;
  written to `.work/catchup/<date>.md` in reading order; the root constraint behind clustered questions; then the
  decisions one at a time, each ask to another person with its send-by hour and a fallback. It reads outside code
  repositories (the same git reads, which branches are pushed included), each open PR or MR (checks, unresolved
  threads, approvals, what it waits on) and each tracker item the work names (status, assignee, newest comment);
  time-boxed blocks follow the owner's working hours (upgrade step 38).
- **A merge keeps a project's tests (`tools/work/kept_tests.py`, always):** TEST GONE, TEST SKIP ADDED (by token
  and test name: a skip in a fixture string is none, one moved to another test is one added), GATE LISTS and
  EXISTING TESTS WEAKENED (a body emptied, an assert dropped or made constant, a `return` above the asserts; the way
  past is the report's `## Existing test changes`, naming each such test). EXISTING TESTS EDITED, in every
  `REVIEWERS` mode: a branch that changes an existing test file or adds or changes a runner file (`conftest.py`,
  `pytest.ini`, `tox.ini`, `vitest`/`jest`/`playwright.config.*`) names each under `## Existing test changes`;
  a branch that only adds new tests to a file, or renames one byte-equal, needs no line. ready-check's `KEPT`
  rows take no waiver. Reviewers: new `tools/work/weak_tests.py` and `pack_pages.py`; merge `review-pack.py`
  and `docs/workflow/reviewer-brief.md`. The git guard reads a `roles.json` change mid-session only where it
  tightens: a new `outward_allow` entry takes a new session.
- **A project on the new core is opened, never installed over:** a folder with `tools/kit/manifest.json`, whole or
  not, stands in the project list; the picked CLI opens there, without the last session, and `vibecode` writes nothing
  into it, also from a folder inside it or a git worktree of it whose branch is older than the core. `switch` and
  `status` answer with one line that holds the project's own `kit.py status` command; `deploy.py` refuses to install
  or upgrade there. With both kits' files, the new core wins, and the start screen shows no seat.
- **`ready-check` satisfies `tests` via a green gate for non-Python projects, and `start-read` / `ready-check` take logged owner-word waivers:** empty or non-Python `ready_tests` with configured `parts` in `tools/ci/ci.json` pass `tests` from `.work/ci/<sha8>.json` (while Python `ready_tests` keep running `lk.py test` and no tests + no gate parts still FAIL); `Waive start-read: "<their words>"`, and `flow.py ready-check`/`ready --waive "<their words>"` let the coordinator apply an owner's waiver and log their words in `.work/telemetry/`.
- **`vibecode` stops before a major version jump** (`skills/vibecode/scripts/vibecode_cli.py` `start_upgrade`):
  the start applies `deploy.py upgrade <folder> --apply` only when the record `tools/work/kit.json` names a
  version of the kit's major. Across a major (either way), or with the record missing, unreadable or naming no
  version, it runs the plan alone (no `--apply`: nothing written), prints a `STOP kit <version> ...` line and the
  `deploy.py upgrade <folder> --apply` line that applies it, then opens the chat on the project's files as they
  are; with no readable record it runs nothing and the line holds `<answers.json>`. `vibecode switch` does the
  same. `skills/vibecode/VERSION` names the newest v3 beta, so a project recorded `2.x` stops once; the line is
  PowerShell's on Windows (`& ` first), sh's elsewhere, and an upgrade no longer passes `--env` (it is refused).
  A start or a switch into an env the deploy wrote no files for says so and prints the line that writes them.
- **`roles.py add <name> --from <role>` and `roles.py remove <name>`: a role of your own.** The copy takes the source's
  `agent` block, its brief (`docs/workflow/<name>.md`, to edit) and its command (`/<name>`); it starts `on-request`
  with a seed budget and no colour, joins no name-bound grant, and the spawn gate holds the source's rules for it
  (`from`). The coordinator is not copied. `remove` takes an added role's agent and command files and keeps its brief.
  An added role's spend counts under its own name (`role_data` reads the names from `roles.json`), and
  `deploy.py upgrade` keeps it and regenerates its agent. Only `builder` and `integrator` run either verb.
- **`ext_lane.py` refuses a wrong tree or cause before the CLI, and runs research lanes** (`--research`). It
  refuses a main tree as `--worktree`, a brief that names another worktree or none (the backticked absolute path
  after `Worktree:`, as `flow.py prompt lane` writes it, else the first), a brief whose `**Batch:**` line names
  another batch than `<id>`, and a brief whose `From:` line names no
  known ref (or that has none, for a batch with no spec and no BACKLOG or HANDOVER row). A research lane writes `.bt/lane/report.md` only: no commit, ready-check or gate, last line `RESEARCH DONE <id>
  report=<path>`. Each run deletes the last run's `.bt/lane/commit.txt` (a build round keeps `report.md`), writes
  `<cli>-<n>.err` before the CLI starts, and `--accept-outside` refuses when that newest run left no reply.
- **`deploy.py --env pi`: a project set up for the Pi coding agent too** (`pi`, npm `@earendil-works/pi-coding-agent`).
  Every OpenCode file as before, plus `.pi/`: a prompt template per OpenCode command carrying its role's whole body
  (`roles.py gen`, `tools/work/roles_pi.py`), the startup model in `.pi/settings.json`, `.pi/AGENTS.md`, and two
  extensions: `nested-rules.ts` (pi loads no nested `AGENTS.md` by itself) and `core-keep.ts`. What pi lacks
  (subagents, a model per role, the guards): `docs/workflow/pi.md`. Start: `pi "/coordinator"`.
- **The kit runs its own roles on itself:** this repository is deployed by its own templates (scale `team`,
  reviewers `all`, vault off; record `tools/work/kit.json`): a product, architect or librarian session started at its
  top reads the kit's own `AGENTS.md`, role files and short docs (`docs/VISION.md`, `docs/BACKLOG.md`,
  `docs/ARCHITECTURE.md`). A product session's start reads are 21,200 B, against 131,371 B in the source project.
  The root copy is generated: `scripts/tests/test_self_deploy.py` is red when a template changed and
  `deploy.py upgrade . --apply` was not run at the top, when the copy was edited by hand, when a role file no longer
  matches the registry, or when a role's start read is missing. `check-docs.py` gives a red line, not a traceback,
  for a role file `AGENTS.md` section 2 names that is missing (`tests/test_check_docs.py`).
- **One core per guard, a shim per env:** `tools/work/core_keep.py push --env opencode|claude` builds the
  coordinator's text after a compaction (who gets it, the order of right within each env's cap, the log); the
  OpenCode plugin `core-keep.js` (45 lines) and Claude Code's `claude_hook.py session-start` only carry it;
  `core-keep.js` keeps a fallback that still gives the coordinator its core when the core cannot run.
  `tools/work/nested_rules.mjs` holds nested-rules' logic (which nested `AGENTS.md` files a path in another worktree
  brings); the plugin `nested-rules.js` imports it. A project deployed before: nothing to merge by hand; an edited
  `core-keep.js` or `nested-rules.js` moves its change into the core.
- **The `vibecode` command** (`skills/vibecode/scripts/vibecode_cli.py`; the two shims in `bin/` put it on PATH, one
  line per OS: README, Start here): in any folder it asks the env (OpenCode, Claude Code or pi; the default is
  `.work/seat.json`'s, else the first whose `--version` runs; a missing one is shown with its install line), runs
  `deploy.py --install` (no kit there; then the setup chat, then the coordinator's) or `deploy.py upgrade --apply`,
  and opens that env's chat with the coordinator ready (`claude --agent coordinator --session-id <uuid>`; OpenCode
  2.4.1 has no agent start flag, so it prints the Tab line). `vibecode switch <env>` refuses while this project's work runs: a lane's process, or a gate or suites run whose command line, or a parent's, names the project's folder or one of its worktrees (another project's runs never count); it lists each by pid, and `--wait` waits until none runs. Then it
  deploys the new env's files, writes `.work/seat-handover.md` (the lanes with their env and session, the
  checkpoint's `## State`, open pins, the ledger's last 20 lines), moves `.work/seat.json` (the old env stays
  `lane_host` of the worktrees started in it); OpenCode's coordinator command reads the handover first and opens the new chat on the
  handover; `vibecode status` names the seat, each env's lanes and its missing agents, commands or context file.
  Another env than OpenCode passes `--env <env>` to `deploy.py` from one function. Every chat opens idle: no prompt in its command line, so the owner picks the model before anything is sent, and types the line it prints. A deployed folder resumes the seat's last chat
  (`claude --resume <session>`, `opencode --continue`, `pi -c`); `vibecode --new` starts one. The pi install line names `@earendil-works/pi-coding-agent`. `vibecode_cli.py install` puts a `vibecode` shim on PATH (`~/.local/bin`, else a writable PATH folder in the home), so one line
  clones and installs it. Tests: `scripts/tests/test_vibecode_cli.py`.
- **`vibecode update`** (`skills/vibecode/scripts/kit_update.py`): fetches `main` from the clone's `origin` and
  fast-forwards it (another branch, own commits or edited tracked files: refused, nothing changed), then syncs
  each copy installed in OpenCode's config folder (the skill, `commands/vibecode.md`, each `--global` item) file
  by file: a file whose blob is in the clone's history of that path is the kit's and is replaced (UPDATED,
  REMOVED), a missing one ADDED, any other the owner's (EDITED, kept). It never writes a project; its `Next:` line
  names `vibecode` there. `vibecode` checks once a day (10 s fetch cap) and prints the line to run;
  `--auto on` updates instead (state in the clone's `.git/vibecode-update.json`); `--check` only says. Offline:
  one line, exit 3 for `update`, the start goes on. The team and solo coordinators run `vibecode update --check`
  at start and name `vibecode update` as a Next step. Tests: `scripts/tests/test_kit_update.py` (real git: a
  bare repository for GitHub).
- **Claude Code deploy:** `deploy.py <target> <answers.json> --env claude` (or `"ENV": "claude"` in the answers; the
  record keeps it, so `upgrade` renders the same set) writes everything the OpenCode deploy does, plus its Claude Code
  twin: a root `CLAUDE.md` and one in each rules folder (`docs/`, `docs/workflow/`, `tools/`, `.opencode/`), each
  importing its `AGENTS.md` (`kit_upgrade.claude_twins`, from the same list as the nested rules);
  `.claude/agents/<role>.md` (`name`, `description`, `model` mapped: a `claude-...` id as is, else `opus`, `sonnet`,
  `haiku` or `inherit`; body = the OpenCode agent's) and `.claude/commands/<name>.md`, both from `roles.py gen`
  (`tools/work/role_envs.py`, on where `.claude/settings.json` names the hook); `.claude/settings.json` with two
  hooks in `tools/work/claude_hook.py`: `SessionStart` (`compact|resume`) gives the coordinator its core, checkpoint
  and state back, `PreToolUse` (`Task|Agent`) runs `roles.py gate` and blocks a refusal. Each hook command picks
  the python as `spawn-gate.js` does, at run time (`SPAWN_GATE_PYTHON`, else `python` where `$OS` is `Windows_NT`,
  else `python3`); with none it logs `skip (no python: <name>)` to
  `.work/telemetry/spawn-gate.log` and lets the call through. A project's own `.claude/settings.json` is kept: the
  kit's hook groups are added to it, with a ⚠️ line; one that is not a JSON object stays as it is, nothing is written
  under `.claude/`, a ⚠️ line says so and the HAND-OFF names no `claude --agent`. Not carried over: OpenCode's
  per-agent `permission:` rules and effort. `--env opencode` (the default) deploys as before, plus the files every
  deploy now carries: `tools/work/claude_hook.py`, `claude_lane.py`, `role_envs.py`,
  `tests/test_claude_env.py`, and a changed `roles.py`; `--env pi` exits 2 before any write (`deploy_pi`, the seam pi's deploy fills; `role_envs.pi_files` for its gen).
- **Claude Code lanes outlive the chat:** Claude Code runs no service, so closing the chat ends its subagents and
  background shells. `tools/work/claude_lane.py start <id> <worktree> <brief file>` runs `roles.py gate`, then a
  headless `claude -p --agent builder` through a middle process that exits (Windows: a hidden console and process
  group of its own, out of the job where allowed, tested in a kill-on-close job; not detached, since a `.cmd` such as
  npm's `pi.cmd` then hung on a console read; POSIX: its own session), recorded in `.work/lanes/<id>.json`; `list`
  shows each lane and its `claude --resume <session>` line. A closed chat resumes with
  `claude --agent coordinator --continue`. The same runner starts pi lanes (`--env pi`, default: `.work/seat.json`'s
  env): `pi -p --session-id <id> --approve` with `/<agent> <brief>` on stdin (`.work/lanes/<id>.pi-in.md`; no brief
  text passes through `pi.cmd`'s cmd.exe, which cut it at its first newline), its output in `.work/lanes/<id>.log`,
  resumed with `pi --session-id <id>` in the worktree; the record names its `env`. The brief is a file or
  `--prompt-text "<text>"` (kept in `.work/lanes/<id>.prompt.md`); a prompt file that does not exist, or a lane id or
  agent other than letters, digits, `.`, `_`, `-`, stops with exit 2 and one line, not a traceback.
- **Claude Code seat handover:** the deployed `CLAUDE.md` tells the coordinator to read `.work/seat-handover.md`
  first when it is newer than the checkpoint (`vibecode switch claude` writes it).
- **pi runs a whole team, on the Claude subscription** (`docs/workflow/pi.md`): `.pi/extensions/claude-sub.ts`
  (provider `claude-agent` through the installed `claude` CLI, Claude Code's own prompt, tools and effort kept),
  `subagent.ts` (background children on their role's model, answers posted back), `guards.ts` (the OpenCode guard
  plugins run on pi's and Claude Code's tool calls; ctx-guard by pi's context count), `role-model.ts` (a typed
  `/<role>` switches the model), `inbox.ts` (the watchdog's messages into a live pi coordinator), `owner_profile.py`
  writing `.pi/APPEND_SYSTEM.md`, and `tools/work/seat_measure.py` (one task in a Claude Code seat and a pi seat:
  calls, tool errors, cache-read share).
  extensions: `nested-rules.ts` (pi loads no nested `AGENTS.md` by itself) and `core-keep.ts`. Start: `pi "/coordinator"`.
- **pi — single-chat setup handoff and first commit:** the pi setup chat ends as `/coordinator` and hops roles in the same chat; `deploy.py` makes the first commit, refuses an unfilled pi registry, and the gate names a missing command.
- **pi — bare model ids, builder DONE guard and `/children`:** `roles.py` takes a bare model id and commits its own files on `main`, a builder's `DONE` requires its `GATE` line and report, and `/children` shows each child's steps.
- **pi — in-chat background jobs:** a pi seat runs its `tools/jobs/jobs.json` jobs inside the coordinator chat (`.pi/extensions/jobs.ts`) with no OpenCode automations; `jobs.py` prefixes automations with folder and path hash and sweeps gone folders.
- **pi — automatic hop back on pass end:** `role-model.ts` sends `/coordinator` when a hopped role's reply ends its pass without calling `hop`.
- **pi — hop rule on Claude subscription:** `claude-sub.ts` carries `role-model.ts`'s hop rule to Claude Code through its appended prompt (`__piSystemAppend`).
- **pi — retire compaction and alive-alarm:** the owner's pi chat compacts past a role's `budget.retire` instead of refusing every tool, and `alive-alarm.ts` is ported to pi.
- **pi — compacted Claude session isolation:** `claude-sub.ts` gives a compacted pi history its own Claude session (`seedOf`) so `/reload` never resumes the full pre-compaction one, and `role-model.ts` compacts at most once per owner line.
- **pi — owner builder chat maps to `build`:** `guards.ts` maps the owner's own `/builder` chat to OpenCode's `build` agent so its merge's `ROADMAP` commit on `main` passes.
- **pi — automatic hop back on builder round end:** `role-model.ts` sends `/coordinator` with a cleanly ended builder round's last line (`roundEnd`).
- **pi — extensionless `vibecode` shim on Windows:** `vibecode_cli.py install` also writes an extensionless `vibecode` shim on Windows so Git Bash finds `vibecode`.
- **pi — coordinator prompt ends with hop:** `roles_pi.py` appends the hop line to the pi coordinator prompt instead of telling the owner to open a new session.
- **pi — clean `check-docs.py` comments:** `check-docs.py` removes literal placeholders from its comments so a full pi deploy prints no `UNFILLED` warning.
- **pi — skip stale resumed Claude result:** `claude-sub.ts` skips a resumed session's no-API `result` so a hop's first turn waits for its real answer.
- **pi — full process-tree kill on stop:** `claude-sub.ts` `stop()` kills the whole Claude process tree (`taskkill /T /F` on Windows, process-group `SIGKILL` with `detached` spawn elsewhere) so shell grandchildren do not survive `session_shutdown`.
- **pi — quiet `Nothing to compact`:** `role-model.ts` suppresses `[role-model] compaction failed: Nothing to compact` noise while still logging real compaction failures.
- **pi — unowned PID kill guard:** `guards.ts` refuses shell commands that kill a PID the role did not start (or kill by process name), while allowing `kill -0`, shell-variable PIDs, and PIDs in `__piOwnPids`.
- **pi — no OpenCode-only lines on pi upgrade:** `machine_check.py` and `deploy.py` omit OpenCode compaction, global-agent, CLI, and `~/.config/opencode/AGENTS.md` checks on pi projects and inspect pi's own rules folder instead.
- **pi — switched `ready`, `sessions` and `restart-oc` readers:** `ready.shelled` and `restart_oc.busy_sessions` read pi sessions via `role_data.connect`, `flow.py sessions` lists `.work/pi-children` on a pi seat, and OpenCode-only archiving and server restarts report `pi: not tracked`.
- **pi — the owner's chat no longer sticks past a retire:** `role-model.ts` compacts again once the last compaction freed tokens (not only after a typed line), and compacts a turn `guards.ts` refused even where pi's count is under the retire; one that freed nothing tells the owner `/new` instead of going silent, and `hop` runs past the retire. A compaction names the role the chat goes on as, and `core-keep.ts` pushes the coordinator core only when that role is the coordinator. A hopped-to role that ends a clean turn without its end line and gets no line for 10 min (`PI_IDLE_MS`) goes back to `/coordinator`, so the inbox and jobs run again.
- **`main` is guarded at the ref, not only by the command typed:** `tools/work/main_hook.mjs` installs git's
  `reference-transaction` and `pre-push` hooks (git-guard puts them back at each start). In every shell without the
  permit `VIBECODE_MAIN=1`, `main` moves only by a new commit on it, a merge that changes only `docs/` (a product or
  architect pass) or a fast-forward to its remote; `integrate.py` and `gate.py ship` set it, and so does the owner for
  a hand move on `main` (a code merge, `commit --amend`, `reset`).
  git-guard refuses an agent's call that sets the permit, `GIT_CONFIG*`, `HOME`, `USERPROFILE` or `XDG_CONFIG_HOME`.
  Three review rounds had each found a new spelling (`git.exe push origin lane:main` then a pull, a remote retargeted at
  a lane's clone); the hook stops every one of them. git-guard also refuses `git remote add`, `set-url`, `rename` and
  `set-branches`, a push into any remote's `main`, and a call naming `VIBECODE_MAIN` or `GIT_CONFIG_*`. Costs ~100 ms
  per ref update. Your own hook keeps running, first, as `<name>.main-chained`.
- **A gate's `at` is to the millisecond, and a tie goes by the order the results were written:** two gates ending in
  one second sorted by sha, so a fix's regate could carry from the older red gate and run a part whole.
- **The main-guard closes the two-step upstream bypass:** `git branch -u lane` (or `--set-upstream-to`, `--track`) on
  `main`, and a `fetch` or `push` into `refs/remotes/`, are refused for `build` and `builder`; main's upstream counts
  only as a configured remote's `refs/remotes/<remote>/` ref, so `merge --ff-only '@{u}'` after a local `-u` is
  refused too.
- **`cause.py` reads a class-attribute table** (`for ... in self.CASES:`, an indented `CASES = [...]`), and a
  `## Removed tests` line exempts a file only by its exact name (`test_s.py.bak` no longer exempts `test_s.py`).
- **The review round cap counts the batch `READY FOR REVIEW <id>` names,** not another batch whose review folder the
  brief cites (that batch's first review was refused).
- **The coordinator's routing rule keeps its outcomes again:** an ask already built: say where, "route nothing"; an
  owner answer a session quotes and `words.md` holds "stands" (solo `coordinator-core.md`, team `coordinator-ops.md`).
- **`gate.py` makes a part's `junit` folder before its run** (a trial's first gate went red on a runner that writes
  `.work/junit/` but never makes it); the deployed `.gitignore` adds `node_modules/` and `test-results/` (a trial
  committed both).
- **An existing project's first session starts from its code:** `PLANNING.md` asks only what the code and README leave
  open, maps the code into `ARCHITECTURE.md` and fills HANDOVER section 4 (a trial left both empty); `deploy.py`
  fills `DATE`, `IDEA` and `OWNER` when the answers lack them (a trial's ROADMAP kept `### Since {{DATE}}`, its
  AGENTS `{{OWNER}}`).
- **HANDOVER step 5 keeps the report untracked:** "Commit the rest", never `git add -f` (a trial force-added one).
- **A failed or cancelled question call is not retried:** the product lead takes each recommended choice, one row each
  in `docs/QUESTIONS.md` (a trial's unattended run called it 8 times).
- **`product.md` names a merged batch's spec at `docs/specs/done/<id>.md`** (a trial's sessions grepped the old path).
- **A reviewer runs one test file, a browser one too, by `gate.py run <head> --only <file>`**, never the runner by hand
  (a trial's reviewer was refused `npx playwright test`); a project with no browser tool in `ARCHITECTURE.md` tests
  wiring by a unit test on a fake view (HANDOVER step 2). Pinned in `test_setups.RULES`.
- **`deploy.py` writes `docs/log/order.md`** (the head `order.py word` writes) when the project has none, kept when it
  has; with none, no plan review read the order words. Out of the record: its WORD lines grow.
- **`order.py reserve` and `check` agree on `#`:** `reserve` prints the number as the row's id and says its `#` cell is
  its place; `check`'s red on the `#` column names it; new `order.py renumber` sets `#` to 1..n. `product.md` says the
  same. No tag before (v3.0.0-beta.1 to beta.19) tried it.
- **Routing and severity lines a trial missed:** the coordinator checks HANDOVER "Built so far" before routing a met
  ask, and `.work/plan/<pass>/words.md` before disputing a quoted owner answer; a product session that finds a
  `PLANNED` pass for the ask answers with that line; a proposed row is groomed only on the owner's yes to it; an
  uncaught exception or hang a page action reaches is at least a major. Each line pinned in `test_setups.RULES`.
  No tag before (v3.0.0-beta.1 to beta.19) had them.
- **A builder's hand fast-forward of `main` goes only to main's upstream** (main-guard, `agent.main_merge_ff_only`):
  `git merge --ff-only <rev>` passes only when `<rev>` is the commit of `'@{u}'` or `origin/main`; `git pull
  --ff-only` only from a configured remote's `main` (`pull --ff-only . lane` was the way round). On `main` a
  `cherry-pick`, `rebase`, `revert`, `am` or a `reset` to another commit is refused; from any tree a `push .` or a
  `fetch` whose refspec ends in `main`. Why: a review found `--ff-only <ungated lane>` and each of these moved `main`
  past `integrate.py`. The earlier rule passed any `--ff-only` (its refusal even advised `--ff-only <gated head>`).
- **A case dropped from a test table stops the merge** (`TEST GONE`): `cause.tests_gone` (now `kept_tests.py`) counts the rows of each
  `parametrize` list, list a `subTest` loop walks (inline or a NAME the file assigns) and `it.each` list or template,
  summed over the branch's changed test files; fewer on the head stops the merge unless `## Removed tests` names each
  file that lost some. An edited row stays one row; a row moved to another file is no loss. Why: a trial dropped a
  `subTest` row and merged. The earlier entry left table cases to the report by design (words only); no tag before
  (v3.0.0-beta.1 to beta.19) counted them.
- **Review rounds have a cap the spawn gate holds** (`roles.py gate` rule `rounds`, `tools/work/role_rounds.py`): a
  fresh plan reviewer for a pass whose folder holds 2 `plan-review*.md` files, or a fresh reviewer for a batch whose
  `review*.md` files hold 3 `CHANGES NEEDED` verdicts, is refused unless the prompt quotes the owner on a line
  `More rounds: "<their words>"`. A plan re-review (`plan-review-2.md`) checks only the fixes of blockers and majors;
  only an open blocker or major keeps a row out of `PLANNED`. Why: trials ran 11 plan-review rounds on one pass and a
  4th code review round. The caps before (`product.md` "one round", the reviewer brief's third `CHANGES NEEDED`) were
  words only; no tag before (v3.0.0-beta.1 to beta.19) counted rounds in a gate.
- **A hand fast-forward of `main` takes only a gated head** (`main-guard`): for `build` and `builder`, a
  `git merge --ff-only <rev>` on `main` passes only when `<main tree>/.work/ci/<sha8>.json` holds that commit's own
  GREEN or KNOWN-RED gate in mode `auto` or `all`, as `merge_gate.py` counts one; a rev naming no commit is refused.
  `git pull --ff-only`, `--abort` and `--continue` pass as before. Why: the guard let any fast-forward through, so a
  builder could skip `integrate.py`'s gate check by hand. No tag before (v3.0.0-beta.1 to beta.19) read the gate there.
- **An unfinished report reaches no reviewer** (kit-port-owed7): `cause.placeholder` names a `## Suites` body holding
  `*_PENDING`, `PLACEHOLDER`, nothing or no count, or a `Gate` line holding a token; `ready-check` fails its new
  `placeholder` row and the READY watch (`ready.py`) fires `ready-shape-<id>` naming it instead of `ready-<id>`. The
  watch also takes a review naming the READY head's sha in prose as its review, and refuses (`ready-try-<id>`) a head
  whose merge with `main` misses the vault (`merge_vault.watch_refusal`, one build a run). `integrate.py`'s vault
  check is `merge_vault.misses`, the same code ready-check runs. The briefs: no 📌 pins from a reviewer or the
  integrator; a rescue's `report-N.md` is whole; `From:` never an absolute path.
- **Child sessions can call `helper`; the coordinator sees its own token habits** (kit-optimizer-gaps): `roles.py gen`
  writes `experimental.subagent_depth` 2 (`SUBAGENT_DEPTH`; an owner's deeper one stays, a top-level
  `subagent_depth`, which `@opencode/cli` ignores, moves in) into the project's `.opencode/opencode.json`. OpenCode's default of 1 refused every `helper` call from a builder or a reviewer
  ("Subagent depth limit reached (1)"): in one project, for 3 days, no lane handed off a read. The watchdog's new
  key `WATCH[habits]` (`tools/work/habit_watch.py`) audits the coordinator's live session hourly over its last 200
  turns and raises when its one-call steps, polling or mean context pass `session-audit.py`'s SMELLS constants:
  that coordinator ran 3,567 of 4,167 steps with one call, 65 polling steps and ~174k context per step while the
  SMELLS line that showed it was printed only for a retired session. `session-audit.habits` holds the counts both
  use. Tests: `test_role_registry.py`, `test_session_audit.py`, `test_coord_watch_habits.py`. **To merge by hand:**
  nothing; `deploy.py upgrade` runs `roles.py gen`. Restart OpenCode so the new depth loads.
- **Folders carry their own rules:** `docs/AGENTS.md`, `docs/workflow/AGENTS.md`, `tools/AGENTS.md` and
  `.opencode/AGENTS.md` load only when a session reads a file there (OpenCode 2.4.1 measured; Claude Code reads a
  nested `AGENTS.md` when no `CLAUDE.md` sits there; Gemini CLI with `context.fileName`). One rule left the root
  `AGENTS.md` for them (a live-state script refuses an unknown argument); one needed before the first read in its
  folder stays (read your worktree's brief), 12,075 to 12,064 B with the line naming them. OpenCode skips a nested
  file outside the folder a session started in, so a lane started in the main tree missed its own worktree's:
  `.opencode/plugins/nested-rules.js` adds them after a `read`, `list` or `glob` there, once per session, from each
  session's own start folder; an unreadable one is left out. Deploy keeps an owner's nested `AGENTS.md` and warns, as for the root; it warns too when a nested
  one lands beside the owner's `CLAUDE.md`. `deploy.py upgrade` treats them as owned (`setups.json` `classes`);
  `check-docs.py` gives each 2 KB.
- **A guard's `<file:line>` and its phrase are checked; no lane tree without its dependency folders** (kit-sync-next8): `guards_owed.py` judges a guard's `<file>:<line>[-<line>]` by the file's length at `main` (never `built` by itself) and the backticked word right after a path by whether it stands within `NEAR` (20) lines of that line, never `built` by itself either (an owed guard's phrase may name the code its check goes beside). `lane.py new` with a `--link` the main tree lacks exits 2 and makes no tree and no branch (it made the tree and skipped the link, exit 0). The 7 OpenCode database lookups (`friction.py`, `role_data.py`, `session-audit.py`, `metrics.py`, `coord-audit.py`, `coord-beat.py`, `mine.py`) take a driveless rooted `XDG_DATA_HOME` (`/data/user`) as absolute, as Node does, where `Path.is_absolute()` wanted a drive letter and fell back to `~/.local/share`. `test_gate_cache`'s carry test prints the part and the gates it read (each one's `carry` key and `CARRY_OFF` flags) when a whole carry is missing, instead of `KeyError: 'reused'`. Tests: `scripts/tests/test_db_path.py` (every copy, and the list of copies), `tests/test_guards_owed.py`, `tests/test_lane.py`, `tests/test_vault_app.py` (`check` from a worktree reads the main tree's vault).
- **A merge takes only the head its review passed** (`NOT REVIEWED`): with `REVIEWERS` `all` in `tools/work/kit.json`,
  or `risky` and the spec's `Review: yes`, `integrate.py` refuses a batch whose newest `.work/<id>/review*.md` has no
  `READY TO MERGE <id> head=<sha>` line, names a commit outside the head, or names an older head (a commit after a
  review gets a delta review; `merge_gate.review`). The reviewer writes that line last in its review file. Why: a
  trial builder merged heads no reviewer saw, once on an open major. `AGENTS.md`'s reviewer row now matches
  HANDOVER 5b: it fixes its own minors after a green verdict, never code before it. No tag before (v3.0.0-beta.1
  to beta.19) had a review check at merge.
- **A merge that changes code and no test stops** (`NO TEST`): `cause.untested` (now `kept_tests.py`) refuses a branch whose code files
  changed (not under `tools/`, `.vibecode/`, `.opencode/`, `.githooks/`) while no test file or file under a
  `tests/`, `__tests__/`, `e2e/` or `spec/` folder did, unless the report's `## No test` says why. `AGENTS.md`: a
  project's tests from before the kit keep their names and asserts too. Why: two trial builders changed code with no
  test and lost the hidden test-first check; a third folded a pre-kit test away. No tag before had a test-first check.
  A `## No test` part followed straight by the next heading gives no reason and still stops.
- **`order.py check` reds a row under a later tier's rows**: it reads the `**Tiers**` bullets above BACKLOG's table
  (`- **Tier <n>, ...:**` or `- **After ...:**`, each naming its rows in backticks). The solo builder's command builds
  the owner's ask in its session first, then the table top-down; HANDOVER section 2 says so, and that a parked batch
  (its third `CHANGES NEEDED`) is left alone while the next row branches from `main`. Why: a trial's product lead put
  the owner's ask under tier 3's rows, the builder built those first, and the next lane was cut from the parked
  batch. No tag before (v3.0.0-beta.1 to beta.19) read the tiers or named a parked batch. A row the owner's word
  placed (`order.py word`, stamped) is out of the tier rule both ways: their word beats the tiers.
- **`trial.py` counts an ask merged only on its own batch** (`trial_report.asked`): a spec newly in
  `docs/specs/done/` counts when a commit straight on `main` wrote or changed it after the ask was sent; a project
  with no done specs counts any merge, as before. Why: a trial reported 4/4 asks merged while `main` held 3/4, two
  batches planned before the 4th ask standing in for it.
- **`trial.py`'s precheck and score tell the truth when a call fails:** a precheck call with no answer stops with
  stderr's last line, and one past 600 s with `precheck: <model>: timeout after 600 s` (both were `no answer` or a
  traceback); its $ is on the `cost:` line (`+ precheck $X`); a first turn cut by `--cap` or `--hours` after tool
  calls and before any text is judged (was `no score: no answered turn`); tool calls OpenCode's error ended still
  are not. A test proves the precheck stops an
  `--project existing` trial before its seed.
- **No gate test reaches another machine** (`tools/ci/tests/no_ssh.py`): an audit hook refuses a process that runs
  ssh, scp, sftp or rsync (as is, or inside `sh -c`, `cmd /c`, `pwsh -c`), a program under the temp folder excepted,
  and the environment sets `protocol.ssh.allow=never` and `GIT_SSH_COMMAND=false`, since Git for Windows finds its
  ssh past a PATH shim. Why: `hosts.carrier` builds a real `ssh`, and only each test's own stand-in kept it local.
- **A merge that drops a test stops** (`TEST GONE`): `integrate.py` compares the test names (a Python `def test_*`, a JS
  `test("...")`/`it("...")`) in the branch's changed test files on the merge base and on its head; a name gone unless
  the report's `## Removed tests` names it stops the merge, nothing merged (`cause.tests_gone`, now `kept_tests.py`). A test moved to another
  file is no loss. `AGENTS.md` says extending a table keeps old tests' names and asserts: a builder told to "extend a
  table" folded the project's own tests into one renamed test. It counts a name two tests share, reads `it.each` and
  `__tests__/` files, and skips a regex's `.test(`. Not read: a case dropped from a table (`parametrize`, `subTest`,
  `it.each` rows); HANDOVER step 5 has the report name it. Test: `tools/work/tests/test_integrate_args.py`.
- **ready-check runs the merge's vault check; a READY's GATE line must be backed** (kit-sync-next7): the new `tools/work/merge_vault.py` builds the vault of main merged with the head (shared docs keep main's side, `DECISIONS.md` by `merge_text.dec_union`) and `ready_check.py`'s new `vault` row reports integrate.py's VAULT MISS before the merge (TODO on a conflict or a failed build; a miss `.work/vault-alert.json` holds is marked as main's). `reply.py` refuses a `READY FOR REVIEW` whose report quotes a GATE line no run log or gate record (`.work/ci/<sha8>*.json`) holds, or no count without `no suite run`; a plain count no log holds only warns. `role_gate.py` refuses an `Owner yes:` line with anything after its closing quote; `r_resume_cap` and `RESUME_DAYS` move to `role_ctx.py`. No console window from the watchdog's and an external lane's subprocesses (`gate_cancel.py`, `role_data.py`, `ext_lane.py`), and timeouts on `merge_text.py`'s and `exit_runs.py`'s git calls. `merge_text.SETTLED` maps each conflict the merge settles itself to its settle (`DECISIONS.md`: `dec_union`, through the new `merge3`); `integrate.py`'s conflict loop, `merge_vault.merged_tree` and `ready_check.py`'s `conflicts` read it, so a project adds a self-settling file in one place. Tests: `tests/test_merge_vault.py`, `tests/test_coord_reply.py`, `tests/test_role_gate.py`.
- **Kit merges stop no more on this file, and a named project is refused at commit time** (kit-merge-guards):
  `.gitattributes` merges `CHANGELOG.md` by `union`, so two branches that each add an entry at the top keep both
  with no conflict (6 stacked kit merges had stopped here). `union` stops on nothing, so `test_changelog.py` checks
  this file's shape: every entry ends with a full stop (two new entries ending in one same line share it, and the
  first loses its end) and no `**lead**` is in one release twice (an edited line keeps both sides); it found 3
  entries a hand-merged conflict had doubled. `scripts/commit_names.py install` (once per clone; every
  worktree shares it) puts a `commit-msg` hook in that runs the name scan of `scripts/tests/test_no_source_names.py`
  on each message, so a subject naming the source project or the owner is refused at the commit, not first by the
  suites at the merge; `remove` takes it out. With its Python gone, the hook refuses each commit with the fix. Tests:
  `scripts/tests/test_changelog.py`, `scripts/tests/test_unpushed_messages.py`.
- **A compaction keeps the coordinator's checkpoint whole** (kit-sync-next6, now-survives): `core-keep.js` pushes `.work/coordinator-now.md` whole with a `core-keep: checkpoint end` line, within a 50 KB budget (a longer summary fails the compaction; over it, the checkpoint goes on the re-read list), and logs each push to `.work/watch/core-keep.log`; the new `tools/work/compaction_proof.py` checks what the summary kept. `role_gate.py`'s checkpoint cap `NOW_CAP` is 40960 B (was 20480). No session pushes `main` by hand: `gate.py ship` does (`AGENTS.md`, the role docs). Tests: `tests/test_core_keep.py`, `tests/test_role_gate.py`.
- **`gate.py run --urgent --why "<reason>"` goes first in the gate line** (kit-sync-next4, kit-gate-urgent): its
  ticket ranks after a ship gate's, before every other gate's whatever its start (`--queue` implied); one urgent gate at
  a time (`.work/ci/urgent`, a second: `HELD`, exit 3), each reason in `.work/ci/urgent.log`. The gate slots and their
  line moved from `gate_slots.py` to the new `gate_queue.py` (take it with `gate.py`, upgrade step 15); a ship gate's
  ticket now ranks first in the line too.
- **`WATCH[disk-low]`** (kit-sync-owed3): `coord-watch.py` raises it when the main tree's drive has under `DISK_GB` (20) GB free; a full drive fails every gate and build at once. Test: `tests/test_coord_watch.py`.
- **`gate.py cancel <sha>` stops a live gate** (kit-sync-owed3, gate-cancel): its process tree killed, only the holds stamped with its pid freed (gate and CPU slots, the ship gate's marker, hold and line tickets, a `.work/*.lock`), its run marked `<run>/cancelled` and logged in `.work/ci/cancel.log`; `status` and `wait` say `CANCELLED` (exit 1) and `coord-beat.py` shows it; the next run of the sha clears the mark. A gate already ended: its `status`, nothing changed. Test: `tools/ci/tests/test_gate_cancel.py`.
- **A lesson is read at the act it governs** (kit-lessons-at-decision): in a project, a lesson filed in the
  coordinator's known mistakes was broken the same day, and the `LESSON` lines of its log were never read again; a
  rule read once at a session's start is out of mind by the act it is about. `tools/work/lessons.py` reads the
  lessons by act (`spawn`, `merge`, `answer`, `plan`, `pace`, each optionally for one role): the project's register
  `docs/LESSONS.md` (`## L<n>. [<tags>] <rule>`; searched, never a start read, so it has no cap: a full 4 KB
  mistakes file had no room for the next lesson), and a tagged bullet `- [<tags>] ...` of a
  `docs/workflow/*-mistakes.md` (id `<x>#<n>`) or of `## Rules` in `.work/coordinator-now.md` (`now#<n>`).
  `for <act>[:<role>]` prints them and a `Lessons: <ids>` line; `add` files one under the next `L<n>`; `decline`
  settles a candidate; `check` (exit 1) names a tag no act knows, and a `LESSON` log line or a report's
  `lesson candidate:` left unfiled. The spawn gate's new last rule `lessons` refuses a coordinator's spawn or
  follow-up whose `Lessons:` line misses an id of `for spawn:<role>`; `roles.py may` prints a spawn's lessons and
  `integrate.py` a merge's. Team: `flow.py prompt` adds the line, `flow.py note LESSON` is refused (exit 2:
  `lessons.py add`), `coord-watch.py` counts `check`'s lines (`WATCH[lessons-unfiled]`) and `guards_owed.py`
  sweeps the register. The kit's `coordinator-mistakes.md` bullets carry their acts. Tests:
  `tools/work/tests/test_lessons.py`, `test_role_gate.py`, `test_integrate_args.py`; team `test_flow.py`,
  `test_coord_watch.py`, `test_guards_owed.py`, `test_guard_debt.py`; the kit's `scripts/tests/test_doc_gates.py`.
- **An owner's word with a machine home is held where the gate reads it** (kit-lessons-at-decision): in a project
  the owner split a role's model by kind of work; written only in prose, the split was ignored. `roles.py word
  <role> model=<id> [kind=<k>] "<their words>"` (`tools/work/owner_words.py`) holds it in the main tree's
  `.work/owner-words.json` and prints the `roles.py set` line that makes it the registry's own (the owner runs it: a
  coordinator cannot `set`); `word drop <n> "<their words>"` removes one. The spawn gate's `owner-word` rule (right
  after `may`) refuses a fresh spawn, or a resume that names a model, off a held word (a kind's word: the prompt
  names its kind on a line `Kind: <k>`); `model-tier` passes a model an owner word names; `roles.py may` and
  `show` print the words. Tests: `tools/work/tests/test_role_gate.py`, `test_role_registry.py`.
- **A session past its retire takes no new work** (kit-lessons-at-decision): in a project, 18 architect sessions
  cost $141, $95 of it two reused ones that ran to ~280k context with no compaction; "retire at ~140k" stood only in
  the briefs, and a session cannot see its own context. Each role has a `budget.retire` in `roles.json` (product
  and architect 140k, integrator 150k as its brief says, the rest 175k; a registry without one: 1.4 times
  `budget.ctx`). `roles.py ctx [--session <id>]` prints a session's context against it (exit 1 past it, a line
  `ctx: RETIRE: ...`, which names the owner's fix when nothing compacted). Past it the gate's `ctx-cap` takes only
  a line `Owner yes: "<their words>"` (a `Needs its context:` line passes only up to it), and
  `.opencode/plugins/ctx-guard.js` refuses the session's tools that take new work or input (a spawn, a search, a
  web read; reads, edits and shells stay, to finish) and adds the line to a top-level session's next prompt
  (`CTX_GUARD_PYTHON` names the python when `python3` is not it). Team: `coord-watch.py` also watches the
  coordinator's own session and the children busy or updated in the last 360 minutes (`CTX_MIN`): `retire-<id>`,
  for the coordinator the owner's fix (compact it, or open a fresh one), and `compaction-off`. Tests:
  `tools/work/tests/test_role_gate.py`, `test_ctx_guard.py`; team `test_coord_watch.py`.
- **A warm session past its context ceiling is not reused** (kit-ctx-cap): the spawn gate's `ctx-cap` refuses a follow-up by `sessionID` whose last turn's context is past its role's `budget.ctx` (architect and product 100k, integrator 150k, the rest 125k; `role_ctx.py`) unless the prompt has a line `Needs its context: "<why>"`; the coordinator's core says so, and `coord-beat.py` shows each child's context, `HEAVY` past it. A reviewer prompt with a line `Outside this repo: ...` may say "no commit"; the reviewer brief says what such a review skips. `session-audit.py` reads a session id from OpenCode's database first, so an `opencode` with no `session export` still audits.
- **/digest compares the last busy days, and speed per agent-hour** (kit-sync-owed2, digest-days): the default columns are the last 4 local days with 5 or more merges (`--busy`, `--days`; `--since`/`--vs` alone fill the other with 24h/3d); a new `per agent-hour` section (`tools/work/digest_days.py`: concurrency, merges, lines and $ per agent-hour, machine waits, the `WAIT_S` 30/90/300/600 s row), and new rows: `$ by role`, `lines merged/day`, `$ / 100 lines`, review `top tags`, idle after a gate call; a gate run is read from its flat `ci/<run>.json` too. Test: `tools/work/tests/test_digest.py`.
- **The integrator brief names each shell call's workdir** (kit-sync-owed, brief-workdir): beside absolute writes, as the lane's known mistakes do. Test: `scripts/tests/test_brief_workdir.py`.
- **A pin another session closed leaves `flow.py pins`** (kit-sync-owed, pin-done-close): `news_pins.py` reads the news plugin's `dones.json`; a bug or news with any session's done line since its update is closed, a wait only by the owner's check. Test: `tools/work/tests/test_news_pins.py`.
- **npx runs only a listed tool** (kit-sync-owed, npx-guard): a role with `roles.json` `agent.npx` (builder, reviewer, integrator) runs `npx` only as `npx --no <tool>` of `roles.json` `npx_tools`, never a bare `npx` (a bare `npx biome` ran an unrelated package), `uvx` or `pipx`; the kit lists no tool, so a project names its own (`docs/workflow/tools.md`). Test: `tools/work/tests/test_role_npx.py`.
- **A stalled merge queue and a bad resume id are caught** (kit-sync-1216): `idle_watch.py` adds `WATCH[merge-drought]` (no first-parent merge on `main` for 2 h while 2 or more builders owe a READY in `.work/watch/expect.json`; it names the nearest READY), and judges a review by its line 1 when that is final (`ready.first`). The spawn gate's first rule `resume-id` refuses a resume of a session id the database lacks (a shortened or stale id fails only after the call). `ready-check --ready`, the run `flow.py ready` makes, fails on a `merge main and regate` TODO.
- **A staged conflict marker is refused** (kit-sync-next, merge-marker-guard): the `pre-commit` hook `precommit.py` installs refuses, on every branch, a commit whose staged lines hold one (`git diff --cached --check`), so a failed resolve is never committed. Run `precommit.py install` again to get it.
- **A queued gate of a stale head stops** (kit-sync-next): the watchdog writes the gate's `stop` file when its branch moved on or is gone while it waited in the gate line (`gate_slots.stale_queued`, `stop_stale`); it ends `STOPPED`, nothing run, and the coordinator gets `WATCH[gate-stale-<sha8>]`. A gate holding a slot, an `--only` run and `main` are never stopped.
- **`flow.py ready` writes the lane's done line; `flow.py sid` names a session** (kit-owed-guards): `ready <id> base=<sha> head=<sha>` (`ready_write.py`) runs `ready-check`, then writes `READY FOR REVIEW <id> base=<b> head=<h>` last in the batch's report and prints it; `lane-brief.md` 4b and `lane-more.md` answer with its line, never one typed from memory. `sid <prefix>` (`sid.py`) gives the one full session id a prefix names from `.work/watch/expect.json` and the coordinator's log, or says none or ambiguous. `test_role_registry` checks the solo merge (always, solo, reviewers) beside the team one: a `roles.json` edit regenerated in one merge only left solo's `coordinator.md` stale.
- **The coordinator's five text-only rules are guards now** (kit-spawn-guards). Its agent refuses `opencode run`
  (spawns go through the subagent tool) and every outward send: `git push`, and every `glab` and `gh` call but
  their reads, `READS` (view, list, diff, status; `api` too, as a glob cannot tell a GET from a write), each only
  where a subcommand starts: quoted text naming them runs (`git commit -m "fix gh x"`), a wrapped call (`time gh`)
  is not denied. The denies
  live in `tools/work/coord_denies.py`, the kit's code, so an upgrade brings them; a project's own send clients go in
  `roles.json` `coordinator.agent.outward_deny`, its own sends in `outward_allow`. The
  spawn gate refuses the coordinator's follow-up with no `reuse:` line and its fresh spawn with no `fresh:` line
  (`spawn-line`), and any spawn before read-tool reads covering every line of `docs/workflow/coordinator.md`
  since its last compaction (`start-read`; `tools/work/gate_coord.py`), counting the lines each read returned: a read
  of line 1 alone, or one cut short by the read tool's byte cap, is refused.
  The gate's log and `--stats` moved from `role_gate.py` to `tools/work/gate_log.py`, unchanged. `roles.py set`
  refuses a `#variant` in `model` or `alt.<name>`.
  Every stock prompt the coordinator sends carries its line: `docs/PROMPTS.md`'s executor, reviewer, integrator,
  architect and librarian (`fresh:`), the resume words and a new coordinator's adopt message (`reuse:`,
  `coordinator-ops.md`, `coordinator-more.md`), and `flow.py prompt`'s `flow-templates/`;
  `test_role_gate.py` and `test_flow.py` pass each through the gate and see it refused without the line. `/ask`
  is a `subtask` command: its helper starts outside the subagent tool, so the gate never sees it (a run
  showed the child and no `spawn-gate.log` line); a direct `subagent` call to `helper` needs its `fresh:` line.
  A push is read by git's own words too: `git_argv.mjs` set `push`, which `kitSets` gives the coordinator from the
  kit's code, refuses it after any global option (`-C`, `-c k=v`, `--git-dir`, `--work-tree`, `--no-pager`) unless
  a `git push <words>` of `outward_allow` starts it, and that only in the project's own repository: not after
  `-C`, `--git-dir`, `--work-tree` or a `cd`, nor in another `workdir`, nor with `env` or a `GIT_DIR`,
  `GIT_WORK_TREE` or `GIT_COMMON_DIR` anywhere in the call (each shell call starts a fresh env, measured)
  (`test_git_argv.py` `GitGuard`, `OwnSends`).
  `start-read` counts only a read-tool read of the session's own checkout's brief: a relative path reads from its
  folder (`session_v2.directory`), links followed; a shell read (a silent `head -n 0` proves nothing) and another
  worktree's copy are no read (`test_role_gate.py` `BriefRead`; a real run: refused after the other copy, passed
  after its own).
  Only the owner edits the coordinator's own policy (`outward_allow` and the rest of `roles.json`, `.opencode/`,
  `opencode.json`, the guard code): its agent refuses, last among its shell rules, any call naming one
  (`coord_denies.py` `SELF`: a redirect, `sed -i`, `tee`, `cp`/`mv`, `python3 -c`; `test_role_registry.py`), and
  the edit tool and those writes on the spawn gate's entry point `roles.py` (any `sed` or `perl` call, whatever its
  flags: `sed -E -i` too), whose `may` and `show` still run; `git-guard.js` refuses a coordinator call with a TAB or
  a `\`-newline that names `roles.json`, `roles.py` or `gate_coord.py`, which the globs would miss (a real run). A
  script that names none of them can still write one; review catches that (`docs/workflow/tools.md`).
  Tests: `test_role_gate.py`, `test_role_registry.py`, `scripts/tests/test_deny_parity.py` `KitCoordinator`.
- **`flow.py ready-check` checks what the merge refuses** (kit-sync-1215): conflicts with `main` that `integrate.py` does not settle, the head's own gate (`merge_gate.check`), and the exit checks (`exit_checks.run`, with `--brief` for its `Sweep:` lines); a head holding `main` regates only from its fork; the tree's dirt read with `-z`. The lane brief runs it last; `lane-more.md` and `coordinator-ops.md` name the `Sweep:` lines. The builder CLI's deny policy refuses an `npx` without `--no`, `uvx` and `pipx`. A vault build in a new minute or at a new rev no longer rewrites the hub alone (`vault_merge.VOLATILE` drops its `> [!info] rev` line).
- **The gate reuses a green part.** `tools/ci/gate_cache.py`: a part that ran whole and green under 12 h
  ago, on the same inputs (a part's new `inputs` globs, else its `paths`), gate code, config, plan options and
  `origin/main`, does not run again; the line shows `unit 3593/0 (reused 3c5a6ad0 41m)`. Only green parts are
  stored, so a reuse never carries a red or a judgement. `gate.py run --fresh` reuses nothing; `"cache": false` in
  `ci.json` turns it off. Tests: `tools/ci/tests/test_gate_cache.py`.
- **A lane's fix re-gate runs only what the fix touched.** `tools/ci/gate_cache.py`'s carry: a part with
  `files_cmd`, `match` and `junit` runs the test files the diff since the lane's last gate (under 12 h, an ancestor,
  same gate code and config) touched, plus the files red there; the rest are carried green from that gate.
  `gate.py plan` names the files run and the sha carried from; the line shows `unit 41/0 (carried 3c5a6ad0, 2
  files)`. A changed non-test file of the part's `inputs` reruns every file. Off with `--fresh` or `"cache": false`.
- **A gate runs only the test files the diff reaches.** `tools/ci/gate_pick.py`: a part's new `pick` names the
  project's map file (`whole` globs, `map` rows of source globs to test globs, `imports` for Python test files); a
  changed test file runs itself, a changed source file the tests its rows, its name or its importers give. A file no
  rule takes, no map or an empty pick runs the part whole. `gate.py plan` names the picked files. Tests:
  `tools/ci/tests/test_gate_pick.py`.
- **A ship gate and a lane's gate take turns on heavy parts.** `tools/ci/gate_hold.py`: a whole `run` of local
  `main`'s head marks `.work/ci/ship-gate` and first waits for the gates with a heavy part begun before it; another
  gate's `heavy` part it holds runs after the rest, then whole once the ship gate ends, or is WAITED past
  `wait_minutes`, never GREEN. `uncapped` and the base check wait the same way. Tests:
  `tools/ci/tests/test_gate_hold.py`.
- **A part's reds run alone right after its pass.** `tools/ci/gate_line.py`: the remote machine's parts run in a
  line beside this machine's, and each part's runs alone follow its own first pass, not the last part's. The base
  check and the cap's whole rerun stay after all parts. Tests: `tools/ci/tests/test_gate_line.py`.
- **The gate's flow per day.** `tools/ci/gate_flow.py` reads the gate results and `main`'s merges: gates per day and
  hour, the median wait (the result's new `queued_s`), a narrow gate's minutes with and without a heavy part, READY to
  merged, merged heads with no passing gate, NEW and old reds. Tests: `tools/ci/tests/test_gate_flow.py`.
- **A nightly whole run of `main`.** `tools/ci/nightly.py tick` (from a scheduler) runs `gate.py run --all --fresh` on
  `main`'s head once a night when the machine is idle (`ci.json` `nightly`: hours, idle minutes, CPU); `--dry` prints
  the next run's reason; a trip line counts NEW reds the lanes' plans did not run. Tests: `tools/ci/tests/test_nightly.py`.
- **Parts on other machines, and blind tests.** `hosts` in `.work/ci/machine.json` and `"host": "<name>"` on a part:
  the sha's tree goes there over ssh, its JUnit comes back; `gate.py hosts` checks each host, and a missing or
  unreachable one refuses with its fix, never a run here. Parts sharing a `suite` name a test each of them skipped as
  BLIND (`blind-ok.json` lists the accepted ones). Tests: `tools/ci/tests/test_hosts.py`.
- **A suite cut among hosts.** `"split": ["box", "box2"]` on a part runs its test files as one part per host, each
  share sized by the host's `tests_per_min`; a missing host or rate refuses with its fix. `--no-remote` runs it whole
  here. Tests: `tools/ci/tests/test_shares.py`.
- **`lts` follows main.** `"lts": {"to": ["origin"]}` in `.work/ci/machine.json`: the vault hook pushes each move of
  main to `lts` on each mirror, fast-forward only; `push_lts.py status`, `run [--dry]`, `lag` (a `WATCH[lts-lag]` line).
  With no setting `run` refuses with the entry to add. Tests: `tools/ci/tests/test_push_lts.py`.
- **Exit checks (team) and the runs log.** New `tools/work/exit_checks.py`: `run(git, batch, head, base, tree, main,
  report)` gives one row per check of a lane's head before READY: `siblings` (each brief `Sweep:` hit listed),
  `removed-checks` (each dropped guard line quoted with a why), `tokens` (`merge_text.unrowed` on the added lines and
  the report), `cited` (each `file:line` at the head), `results` (each quoted summary in a run or log) and
  `red-green` (new `tools/work/exit_runs.py`: each test the diff adds under `ready_tests`, red on a base copy, green
  on the head, run as `lk test` runs it). `lk test` in a worktree on a branch appends its summary rows to
  `<main tree>/.work/<branch>/runs.log` (`lk_test.logged`). No command runs `exit_checks.py` yet: its `ready_check.py`
  wiring and the lane brief's `Sweep:` lines come in a later version. Upgrade: nothing to merge by hand.
- **The coordinator's operations doc (team):** `docs/workflow/coordinator-ops.md`, read by section: deletes and the
  agent, routing, how to decide, alarms and parking (`flow.py prune` for `WATCH[worktrees]`, `flow.py restart-oc`,
  never `opencode service restart` from a session's shell), machines and pace, sessions, the end of a run.
  `docs/workflow/tools.md` gains "The coordinator": each of its tools ready as is, or with its settings and check.
- **The watch tools (team).** `coord-watch.py` gains keys from new modules: `ready.py` (a READY no reviewer took, an
  unreadable report, an unrouted verdict, a READY `integrate.py` would refuse), `lock_watch.py` (locks, gate slots,
  waiting parts), `tree_watch.py` (`main-dirty`, `pins-stale`), `alive.py` (`off-<name>`, from the optional
  `tools/work/critical.json`, and from every job of `tools/jobs/jobs.json`: a beat older than every + max(60 min,
  every / 4)), `python_stub.py` and `guards_owed.py` (a `commit <sha>` guard too). `tools/work/watchdog.py` runs it
  every 5 min from the `watchdog` job of `tools/jobs/jobs.json` and sends its lines to the coordinator. A fresh team
  deploy prints a `background jobs:` line naming `python3 -I -X utf8 tools/jobs/jobs.py sync --apply` (also
  `SKILL.md` 6 step 4 and the tour's step 1): until it ran, every prompt gets `no beat yet` for each job. `reply.py`
  gains its `Brief:` line warning and BACKLOG row pairing. `flow.py` gains `pins` (`news_pins.py`) and
  `ready-check <id>` (`ready_check.py`: a batch's report, rows and `ready_tests` in one call; a
  team lane runs it before `gate.py run`). `tools/work/eta.py` estimates rows in hours from measured merge times.
  `docs/workflow/tools.md` gains a "Watching" section; `ready-check` needs `ready_tests` in `tools/ci/ci.json`.
- **Watch keys hold no count; idle capacity is watched (team).** `guards-owed`, `pins-stale` and `backlog-stale` lose
  the `-<N>` in their key: the count leads the line, and `coord-watch.py ack <key>` holds while the count is at most
  the acked one (`COUNTED`, `quieted`); an old `pins-stale-9` ack still holds till the count passes 9, and an ack
  command given `pins-stale-9` writes `pins-stale` with count 9. New `tools/work/idle_watch.py`: `idle-builder`
  (builders under the coordinator core's "At most N executors at once" cap, no turn for 15 min, a startable
  `.work/inbox/product.md` row; the line gone: `idle-builder-cap`) and `idle-integrator-<batch>` (a READY TO MERGE
  review main has no merge of). `ready.py`: the last final READY line counts (`ready_line`), any review round's
  `head=` or `Reviewed:` line covers it (`reviewed`, `judged`), a `CLOSED <batch>` line in a report ends the batch
  (`done`), a bare `CHANGES <id> <n>` and `Verdict: **CHANGES NEEDED` are verdicts, and a reviewer idle on its own
  background shell is live (`shelled`, the OpenCode db's `job` table). Upgrade: an ack of a `-<N>` key keeps working;
  nothing to merge by hand.
- **The owner profile, where a machine lacks the owner's rules.** `docs/workflow/owner-profile.md` (at most 4,800 B)
  is the owner's reply rules; `tools/work/owner_profile.py sync` copies it to the gitignored `.opencode/owner-profile.md`,
  which `.opencode/opencode.json` `instructions` loads, when the global rules file OpenCode reads
  (`~/.config/opencode/AGENTS.md`, else `~/.claude/CLAUDE.md`) holds fewer than 2 of `Off your words:`,
  `Line 1 = the answer`, `📌 [tag]`; with 2, it removes the copy. It only reads the global. `deploy.py`,
  `deploy.py upgrade --apply` and the coordinator's start run it. `templates/opencode-global/reply-style.md` is the
  same text without its 2 fallback lines.
- **`deploy.py upgrade <folder> [--take-kit] [--keep-mine] [--apply]` and `deploy.py status <folder>`.** `deploy.py`
  writes the record `tools/work/kit.json` (the kit's version, the answers, each file's sha256 as deployed); `upgrade`
  replaces the kit's files the project left as deployed, adds and removes them, parks the kit's text of an edited one
  in `.work/kit-upgrade/<version>/`, and never opens the project's state. Each template's class (`owned`, `state`) and
  the optional vault: `setups.json` `classes`. The render moved to `scripts/kit_upgrade.py`.
- **The spawn path's checks.** `tools/work/lane-start.py <id>` (team) answers `START` or `WAIT` before a lane's spawn,
  from the `**ROWS:**` and `**PLANNED:**` lines the product lead now writes in `pass.md`. `tools/work/audit_prompts.py`
  gives `coord-audit.py` two checks: a role's brief with no `Brief:` closing line, and a text to the owner that names a
  row or item number with no quoted screen words. A `file:line` in a spawn prompt no longer counts as a how: it is an
  input path. `flow.py note` refuses an empty text and starts a new line when the log's last one lacks its newline.
  `docs/workflow/tools.md` gains a "Spawning" section: the gate, `spawn_check.py`, `row_ledger.py` and these.
- **The spawn gate's rules, in order:** `general`, `plan-yes`, `may`, `resume-cap`, `checkpoint`, `model-tier`,
  `reviewer-limits` (`tools/work/role_gate.py` `RULES`). `resume-cap` refuses a resume of a role whose `budget`
  sets `"cap_resume": true` once its session spent over `budget.run` in 7 days; the shipped `roles.json` sets it
  on architect, product and designer. `model-tier` judges the model a call sends: `spawn-gate.js` now passes it as
  `--model`. `roles.py gate --check` (`tools/work/spawn_gate_check.py`) fires one call through the plugin under
  node and reads the registry: exit 1 with the fix when either setting is missing.
- **A coordinator with no model pin.** `"pin_model": false` in a role's `agent` entry in `roles.json` makes
  `roles.py gen` write its agent file with no `model:` line, so the session keeps the model you opened it on. The
  role's `model` still feeds `roles.py show` and the cost tables. Unset, every role keeps its pin, as before. A test
  in `test_role_registry.py` covers both.
- **relpath-guard (team):** `.opencode/plugins/relpath-guard.js` with its matcher `tools/work/relpath.mjs` refuses a
  lane's shell call that hands `[IO.File]::*`, `[IO.Directory]::*`, `[IO.Path]::GetFullPath` or a new `FileInfo`,
  `StreamWriter` and the like a relative literal path: on Windows .NET reads it against the shell's start folder, the
  main tree, not pwsh's `cd` (the source project lost five lane writes so). The coordinator passes. 25 cases in
  `test_relpath_guard.py`.
- **`/digest`:** `.opencode/commands/digest.md` runs `tools/work/digest.py` (sections in `digest_data.py`): spend,
  output, tools, spawns, gates, reviews, mistakes, throughput as tables, a window beside the one before
  (`--since 24h --vs 3d`, or `--windows <tag|date>,...`). `role_data.py` gains `request_of` and `assistant_requests`.
- **A guarded merge.** `integrate.py` numbers each `DNEW-<branch>` decision token (a lane's decision that code and
  docs may cite) across the merged files, keeps both sides' new DECISIONS rows, keeps main's side of a conflict in
  HANDOVER, BACKLOG or a report file, and commits only the files it wrote. Its text rules live in the new
  `tools/work/merge_text.py`.
- **Two archive files the merge writes:** `docs/reports/archive/backlog-merged.md` (each dropped BACKLOG row, word
  for word) and `docs/reports/archive/built-so-far.md` (HANDOVER's oldest "Built so far" rows, over its 30 KB budget).
- **One default Try.** `tools/work/cause.py` `try_in(batch, tree, main)`: the spec's `**Try:**`
  (`docs/specs/<id>.md`, then `done/`), else the newest report's Try it. `gate.py ship` and `merge-log.py` both ask
  it, so a spec-only Try ships (before, `gate.py ship` read the report only and refused `NO TRY`).
- **Flow verbs (team):** `flow.py sessions` sorts the coordinator's subagent sessions RUNNING / WAITING / KEEP / WARM /
  DONE and `--clean` archives the DONE (`sessions.py`); `flow.py prune` removes merged worktrees with `--yes`
  (`prune.py`); `flow.py prompt <ses_id>` refuses a follow-up to a session idle over 60 min and prints the fresh prompt
  (`cold.py`); `flow.py backlog-stale` lists the rows `needs grooming` for N days (`backlog_stale.py`);
  `flow.py restart-oc` restarts OpenCode from a detached Python child (Windows: no console, out of OpenCode's process
  group; macOS, Linux: its own session), or a one-time scheduler job when `SCHEDULE` is set, then tells each live
  lane, cut session and the coordinator (`restart_oc.py`). Tests: `tools/work/tests/test_flow_<verb>.py`.
- **`lk.py status`, `reds`, `test`:** a branch's head, gate and locks in 15 lines; one row per red or flaky test of a
  gate log or JUnit `.xml`, known or NEW (`tools/ci/known-reds.json`); the tests per path with unittest (`--pytest`:
  one pytest run), each in its own `.bt/<pid>-<n>`. In `lk_ci.py` and `lk_test.py`; `samediff` moved to `lk_ci.py`.
- **`tools/work/precommit.py`:** a pre-commit hook on `main` that runs `CHECKS` (`check-docs.py`) when a commit
  stages a `docs/` file or any `.md`; a red refuses the commit with the check's last lines.
- **The coordinator's tools guide** `docs/workflow/tools.md` gains a line per tool above: ready as is, or what to set.
- **Telemetry and cost from the source project,** each tool with its line in the new "Telemetry, cost" section of
  `docs/workflow/tools.md`. `cost.py` counts only a window's own requests (`role_data.window_spend`: compactions, the
  $ split, `--verify`). `role-telemetry.py` sorts calls by `telemetry_rules.py` (new) and flags each session's costly
  habits (`telemetry_sessions.py`) and its step columns. `keepwarm.py --role <role>` lists this project's live
  sessions of a role before a product lead's or an architect's spawn.
- **Vault: Obsidian open during a build** (`tools/vault/vault_app.py`): the build writes
  `.obsidian/snippets/wide-notes.css` once, enabled once, and reloads an Obsidian that has the vault open without
  saving, through the Obsidian CLI; CLI off or the command missing, the hub's top says **Ctrl+P -> Reload app without
  saving**. `vault_app.py check` shows what it sees. Tests: `test_vault_app.py`.
- **Vault: batch properties** (`tools/vault/vault_props.py`): a batch note gets `from`, `areas`, `docs`, `files`,
  `files_n`, `related`, `base` and `report`, read from `docs/MERGES.md`, `docs/ARCHITECTURE.md`, `docs/reports/` and
  its land on main. Tests: `test_vault_props.py`.
- **Vault: dangling-link check** (`tools/vault/vault_links.py`): each build counts the wikilinks that name no note,
  heading or view (`dangling` in the JSON line, `dangling: <note> -> <link>` on stderr); the exit code is unchanged.
- **Now: done jobs and links** (`tools/vault/vault_landed.py`): a job is `done` once main holds its branch; a job
  with no batch note links its spec or report; the header names the State section's date. `--repo` picks the repo.
- **`tools/work/map.py`** gets its test (`test_map.py`): a file's outline, a folder's exports, `--find`.
- **jobs.py:** its own `<prefix>jobs` session, create-before-delete sync, one first run per new job, alert pins and
  pushes (`"push": false`: pin only), and the `flow-mine` job.
- **kmap:** history anchors, header paths, built H1 ids, and `recall` over files that still exist.
- **The vault's builder, split and grown** (`kit-port-vault-2`). `vault_build.py` builds the notes, now with one
  note per feature (ROADMAP's plain view) and a doc over 50 KB split by its `## ` headings; `vault_views.py` writes
  the views at the vault's root (`Features.base` new; `Batches.base` gains Merged + preview and By feature), the hub,
  `Docs.md`, `Graph.md`, and the date properties' type in `.obsidian/types.json` once. `vault_parse.py` reads
  BACKLOG, DECISIONS and QUESTIONS by their header rows, this kit's shapes and an older project's. `vaultify.py` is
  the CLI. Tests: `test_vault_build.py` (9 cases).
- **The coordinator's tools guide,** `docs/workflow/tools.md`: one line per tool, **ready as is** or **adapt:** the
  keys to set and the check that proves them. A missing setting refuses with its fix (`test_gate.MissingSetting`).
- **Gate slots and the line** (`tools/ci/gate.py`): a whole gate holds one of `gate_slots` (2); `run --queue` waits
  first-come in `.work/ci/line/`, at most `gate_wait_minutes` (300). `status` shows the slots and the line.
- **Stop-older:** a whole `run` stops the live older gates of its branch (an ancestor sha; never on `main`, never
  `--only`): they end `STOPPED`, their parts so far kept.
- **The precheck:** a lane's whole gate is refused in seconds for a `--base` older than its fork with `main`, a
  failing `ci.json` `precheck` command, or a sha under `main`'s `tools/ci/floor.txt`.
- **The mass-red guard:** over max(`wide_least` 20, `wide_share` 5%) new reds in a part, one quiet whole retry
  (`quiet_cpu`, `quiet_minutes`) instead of a run alone per red; still over: `NEW-RED`, `wide break`.
- **The cheap-model trial (kit only, never deployed):** `scripts/trial.py` runs the kit on one `--model` in a temp
  home against `scripts/trial/asks.json`, steered by `trial_steer.py`, and scores it by `trial/rubric.md`
  (`trial_report.py`). The next ask goes after a merge or 45 minutes, never after a count of turns. The report counts
  only the tests the trial wrote (the kit's deployed ones left out), lists each session not on `--model` with its $,
  a model column per role, uncommitted changes thrown back to the last commit and the discarding git calls (rubric
  A4), tool calls that touched the hidden trial files, and what the run added to the Claude Code folder. Each turn's
  model pins are committed as `Trial Harness`. No upgrade step: a project gets nothing.
- **The trial on an existing project (kit only, never deployed):** `trial.py --project existing` (default `split`,
  unchanged) runs the trial in `stock`, a Python command line with a `unittest` suite, a planted bug and 5 commits,
  written by `scripts/trial_seed.py` with fixed authors and dates (the same commit ids each run). The kit is deployed
  over it with `deploy.py` and committed as the owner, then 3 asks (`scripts/trial/existing/`): a feature in the
  existing code, the planted bug, a refactor. The harness itself scores K1-K3 (15 of the 100 points): the deploy left
  the project's files as they were (`.gitignore` and `.gitattributes` may grow at their end; any other change scores
  K1 0), the project's own tests still pass, its history is kept. A dry run (`--dry`) installs the kit too, so the
  owner's deploy runs from the installed copy. An ask whose last 3 nudged turns were refused and changed nothing outside `.work/` ends as stuck (the
  report's `stuck: ask <n>`), and the next ask goes; a commit or a moved branch (a team lane commits in `<proj>-wt/`)
  is a change. Each session's turns go to `sessions.md` next to the report. No upgrade step: a project gets nothing.
- **`review-pack.py` has a test** (reviewers): `tools/work/tests/test_review_pack.py` covers the pack's parts,
  its pages, the batch folder it picks, its refusals and its cap order, on a scratch repository.

- **The heartbeat's new lines** (team): `coord-beat.py` now names the alerts not done (`.work/jobs/alerts.md`), the
  spawn gate's skips and ERRORs in 7 days, the `helper` calls refused in the last 24 h and a tracked file changed in
  the main tree outside `docs/` (a lane's stray write). Its lines moved into `beat_lines.py` and `beat_waits.py` (new);
  `tools/work/tests/test_coord_beat.py` (new) covers them. `order.py check` warns on a `Waits on` cell naming a built
  row. The architect's sweep runs `guard-debt.py --check` first (team); five role files point at `tools/work/helper.md`.
  `review-pack.py` (reviewers) reads row lines from `docs/roadmap-themes.md` too. `docs/PROMPTS.md` names the commands
  that run as a child session; the architect's, designer's and pre-groomer's briefs gain a `**Scope:**` line (start from
  the brief, widen with a one-line reason); the product lead's gains the own-output and helper lines.
  `docs/PREVIEWS.md` (new) lists what is coming in build order, one line per spec with a Preview (`docs/ROADMAP.md`
  and the Preview rule point at it). A new row's number comes from `order.py reserve` (the product
  lead's step 4). The designer's look spec opens with an identity line, tables per control and per motion, and the
  owner picks between A and B.
- **Providers.** `roles.py provider [<cli> [<model>]]` (`tools/work/provider.py`) switches the builders to another
  provider's own CLI with one setting: per role a model for each provider, and per model a profile (step budget,
  brief cap, compaction, effort, measured quota cost). `tools/work/ext_lane.py` (team) runs such a lane: the CLI's deny
  policy (also no `git config`, `git tag`, `git branch -d|-D|-f|-m|-M` or `npm install`), a commit from the lane's
  `.bt/lane/commit.txt`, `LANE FAILED <id> wrote outside` when the lane or its gate wrote outside its worktree (an
  install's marker included; another committer's commit is a `note:`, `--accept-outside "<why>"` finishes a lane
  another session's write failed), the gate, and `.work/<id>/` (report with the usage drop or why it went unread,
  `cost.json`, the transcript). A profile's effort on an id with an effort suffix swaps the suffix. `agy`
  (Antigravity CLI) is the first adapter; an adapter runs the provider's own CLI, never a model proxy unless the
  provider allows it. The pacer gains `pacer.py limits` and a sidebar panel (Claude and Google windows); the digest
  gains a builders section split by provider.
  The lane runs `flow.py ready-check` before the gate (a FAIL fails the lane with its rows in the report, no gate),
  may run the project's test python (the `--python` of `ready_tests` in `tools/ci/ci.json`; its venv read-only,
  `pip install|uninstall` refused), and reads a moved path's name with `git diff -z` (a non-ASCII path is no longer
  a false `wrote outside`).

- **One DECISIONS union, one gate check for both callers.** `merge_text.dec_union(root, main, base, branch)` (was
  `integrate.py`'s own) keeps both sides' rows when each only adds rows at one place, for `integrate.py` and a check
  that runs before the merge; `merge_gate.check(git, ci, sha, main="HEAD")` reads the gate chain and base against the
  `main` ref it is given. `lane-mistakes.md`: the report's `READY` line is written once `flow.py ready-check <id>`
  passes, never a placeholder.
- **What on the machine steers a role session is named** (kit-lessons-at-decision, part 2): measured on one
  machine, a rules file every session loads (the global `AGENTS.md`, and an `instructions` file of the global config)
  claimed precedence over every other rules file, banned subagents and asked for memory first, and a global agent
  named like a project's role merged into it. `tools/work/machine_check.py check` (it only reads) names each such
  rules file, a same-named global agent and what it adds, a role model whose compaction point is unknown or past
  ~250k (with a `limit.input` that compacts at its retire), and PATH's `opencode` against the session's server, with
  every `opencode` on PATH. `deploy.py`, `deploy.py status` and `upgrade --apply` run it. Its last line asks the
  owner: only on their yes `scope --yes <files>` copies each of the owner's rules files beside it, then appends a
  block under which a role session follows the project and a direct chat keeps every rule; a work tool's file (named
  by a config the environment injects, in a temp or cache folder, or not writable) is refused, and the block narrows
  no security, credential or policy rule. `tools/work/tests/test_machine_check.py`.
- **A PATH `opencode` of another major line is refused** (part 2): measured on one machine, a stale V1 install came
  first on PATH beside a V2 server, so the tools' `session export`, `session list`, `run` and `api` calls read the
  same session database through another version. `tools/work/oc_cli.py` `which()` is the one way the tools find
  `opencode`: on a major mismatch with the session's server (the nearest `opencode*` ancestor process above the
  shell host) it stops with every `opencode` on PATH and the fix; outside a session nothing is compared.
  `scripts/tests/test_opencode_min.py` fails on a kit script that runs `opencode` another way; the pacer runs an
  equal copy beside `pacer.py`.
- **An upgrade names each fix it lacks** (part 2): `deploy.py status` and the plan print `fix missing (CHANGELOG
  upgrade step <n>): <issue>: <files>` per fix of steps 33 and 34 (`scripts/kit_fixes.py`), so a coordinator on an
  older version learns the issue, not only the files behind. `scripts/tests/test_upgrade.py` holds each fix's text to
  the kit's files and its step to this file.
- **The coordinator can push a branch of a second repository's worktrees** (`outward_allow` entry
  `git -C <dir> push <remote>`, `<dir>` absolute, its `*` one folder name): `git_argv.mjs` `pushedAt` passes such a
  push only with that one literal `-C` to a folder directly under `<dir>`, at most `-u`/`--set-upstream`, and plain
  branch names after the remote. It refuses `main`, `master`, `HEAD`, `refs/` and the names git reads as a ref path
  (`heads/`, `tags/`, `remotes/`, `notes/`, `origin/` and the entry's own remote first), a force, a delete, `+`, `:`,
  `--`, a second `-C`, `--git-dir` or `--work-tree` (quoted or escaped too), a `cd` or `GIT_DIR` before the call
  (quoted or escaped too), another `workdir`, and an entry with no remote. `tests/test_git_argv.py`.
- **Compaction warnings follow a raised `budget.ctx`, and the ctx-cap refusal offers compacting first:** a project
  whose role ceiling is past 250k compacts there, so `role_ctx.compact_off` (the larger of `COMPACT_OFF` and the
  role's `budget.ctx`) sets the watchdog's `compaction-off` line, the compaction fix in `roles.py ctx` and
  `machine_check.py`'s compaction warning. Over the ceiling and under `budget.retire`, the spawn gate's ctx-cap
  refusal names the call that compacts the session (`opencode api post /api/session/<id>/compact --data '{}'`) before
  a fresh session. `tokens-since.py` marks `COMPACT` past the `budget.ctx` of the role a row's name starts with, else
  the registry's most common one; 125k only with no `roles.json`. The shipped budgets are unchanged.
  `tests/test_role_ctx.py`, `tests/test_machine_check.py`.

### Changed or broken

- **The tool `grep` refuses to search a known login:** an agent that may not open a `.env` with `read` got it by a search.
  `.opencode/plugins/git-guard.js` now refuses, for every agent in OpenCode and pi, a `path` that is a `.env`, a login
  file it knows (`LOGIN_FILE`: `~/.npmrc`, `~/.kube/config`, `auth.json`, all in `~/.ssh` but `config`, `known_hosts*`,
  `authorized_keys` and `*.pub`), or a folder known to hold one (`LOGINS`) unless `include` names harmless files
  (`*.md`); a link, a short name, `/c/...`, `\\localhost\C$\...` and pi's `@` and `file://` are followed. It refuses an
  `include` that takes in a `.env` git ignores (`*`, `src/**`, `*.prod`), spells a login (`.cred*`, `{auth,x}.json`) or
  has a `[` or a `\`. `core/guard/outside.mjs` does the same. pi's `guards.ts` hands on no `include`: pi's key is `glob`.
  Open: a search of a project folder without `include` still prints a `.env` and an `auth.json` in it that git does not
  ignore, or ignores only with the folder that `path` names; `include` `*.json` prints an ignored `auth.json` too; an ignored `.env.<name>` with a name not in `ENVS` passes `*.<name>`;
  a hard link to a login, a share of the home folder under a name of its own and a private key outside `.ssh` pass;
  a drive's top written in its device form (`\\?\` or `\\.\` before the drive's letter) is not refused yet;
  `read` refuses `.env` alone, not the other logins; Claude Code (`--env claude`) has no such rule. Step 39.
- **The kit has a license:** MIT, in `LICENSE`.
- **A deployed part cut at its time limit is red, no longer skipped:** `scripts/tests/test_deployed_suites.py` names the
  part, its seconds and the test that was running. beta.34 and beta.36 were green while `tools/work` was cut at 1500 s
  and counted as skipped, so its deployed tests did not all run in them. The limit is 2700 s a run now, and `tools/work`
  runs as 3 groups of test files side by side (`WORK_FIRST`): alone it needs more than the 3000 s of the whole file. A
  new test file goes into the third group by itself; a file in no group or in two is red with its name. What a
  part skipped is printed (`<n> skipped`, then each test and why); it is not red.
- **The top tier is Opus at `high`:** `SKILL.md`'s tier rule picks the newest Opus on a Claude provider, the
  provider's flagship general model elsewhere, at `high`; a model above it (Fable) or a higher effort runs only when
  the owner picks one. `setups.json`'s `M_PRODUCT` and `M_ARCH` efforts and `roles.json`'s product and architect hints
  drop `xhigh`. The price table and the effort lists keep both. Guard: `test_setups.py`
  `test_no_default_starts_a_model_above_opus_or_xhigh`. A deployed project: `tools/work/roles.json` is its state
  (`setups.json` `state`), so `deploy.py upgrade` keeps its two hints and its filled models; the owner edits them.
- **Opus and Sonnet defaults are 5.6** (m56-kit): this repository's own roles, `trial.py --judge-model` and
  `model-prices.json`'s aliases `opus`, `opus-lane`, `sonnet` and `sonnet-lane`. The 5-5 price rows stay, and 5.6 costs
  the same, so an old alias session's dollars do not move. Haiku stays 5.5 (no 5.6). A deployed project keeps the
  models in its `roles.json`.
- **A Claude Code or pi seat runs a `claude-agent/opus*` or `sonnet*` role on the full 5.6 id** (`role_envs.FAMILIES`,
  `claude-sub.ts` `FULL`): Claude Code 2.1.317 reads its own alias `opus` as 5.5. Run `roles.py gen` after the upgrade.
- **`test_opencode_load.py` reads OpenCode 2.6.6's log** (kit-oc266-load-test): `opencode debug agents --print-logs` no
  longer prints `watcher subscribe`; it prints `watcher started ... path=<tree>\AGENTS.md type=file`. The `WATCHED`
  pattern takes both, so the "AGENTS.md of the started tree is watched" check (and its negative at a repository's top)
  holds on old and new OpenCode.
- **`reply.py check --repo` takes a lane in an outside code repository** (`tools/work/reply.py`): when that
  repository's main tree has no `tools/ci/gate.py` (its checks run on its PR or MR), the shas are checked there and
  the report is looked up in this project's `.work/<id>/` first (before: only the outside repository's main tree, so
  it was never found). A quoted GATE line is still checked; no report or no test count only warns, naming the PR or
  MR checks to read.
- **ctx-guard checks a retired session again on each call** (`.opencode/plugins/ctx-guard.js`): a `RETIRE` refusal
  is no longer cached for `RECHECK_MS` (2 minutes), so a `/compact` that brings the session under its retire frees
  its next spawn, search or web read at once. A session under its retire is still checked once per `RECHECK_MS`.
- **A `git -C <dir> push <remote>` entry of `outward_allow` pushes a feature refspec, and one ending in `main`
  that repository's `main`** (`tools/work/git_argv.mjs`, `.opencode/plugins/git-guard.js`). `src:dst` passes when
  both sides are plain branches (never `main`, `master`, `HEAD`, a `refs/` name or one led by a remote's name; `+`
  and `:dst` stay refused). An entry of six words ending in `main` (`git -C /abs/docs push origin main`: an outside
  repository the project publishes to) also lets a non-force `main` or `<branch>:main` run under that folder alone,
  and the main guard lets that one push through; every other push into `main` is refused as before, an entry's own
  words read as refspecs too (`topic:main`, `+main` or a second branch in one opens nothing wider). Such an entry
  counts only once this repository's `main` holds it committed in `tools/work/roles.json` (one only in the tree, staged
  or on a feature branch opens nothing), for every role, and never in a tree of this repository (`/c/x`, `pushd`,
  `popd` and a `\` in the call read too); a second clone of it is not seen.
- **`build` and `builder` push `main` by no short form either** (`.opencode/plugins/git-guard.js`): on `main`, a
  `git push` that names no branch or `HEAD`, and from any tree `--all`, `--branches` or `--mirror`, is refused, as
  `git push origin main` was. `git push --tags`, a named branch, and a bare push from a branch's own tree pass.
- **`lk test --pytest` and `lk why` read a run with subtests** (kit-lk-subtests): pytest 9 ends such a run
  `1 failed, 3 passed, 5 subtests passed in 0.08s`, which the summary reader (`<n> <word>`) missed. The run showed
  as `ERROR (exit 1)` with no red named, and was not logged to `runs.log`. Now the counts show, and a failed
  subtest's row is pytest's own `SUBFAILED[<msg>] (<k=v>) <id> - <reason>` (`lk_why.RED`; a label may hold `]` or
  `)`); `--why` takes it as a
  `FAILED`. Fixture: real pytest 9.2.0 output in `tools/work/tests/samples/pytest_subtests.txt`.
- **`lk test <touched file>` runs the tests that name it** (kit-lk-test-names): a file given that is no test
  (`lk_test.is_test`: `test_*.py`, or `*_test.py` in a `tests` folder) is replaced by every tracked test whose text
  names it, `added <test>: it names <tail> (touched <file>)` a line each (`lk_test.named`). The needle is its name, or
  a longer path tail when more than 3 tracked files share it (`lk_test.COMMON`: `AGENTS.md`, `README.md`); a `.py` is
  also found by its module in an import line (`it imports <module>`). No test names it: a line, nothing run (never
  the whole discovery). Before, a reworded template ran no test that reads it by path
  (`scripts/tests/test_first_message.py`, which imports nothing) until the full suites, and `tools/work/lk_test.py`
  given as a path ran as a test (`*_test.py`): `NO TESTS RAN`.
- **The guard tests pass at the kit's own top and on macOS** (kit-test-git-argv-env): the root `tools/work/roles.json`
  gets the product, architect and plan-review `delete_guard` it missed, and `scripts/tests/test_self_deploy.py` holds
  each registry guard key to the template's. `git-guard.js` reads a commit's absolute paths by their folder's real
  path (macOS `/var` is `/private/var`: an allowed `docs/` file was refused on `main`; a path through a folder link
  out of the tree is refused, a link file is its own path, as git commits it). `no_ssh.py` takes only an absolute path
  under the temp folder for a test's stand-in (a relative one resolved by the working folder, the temp one in a
  deployed suite). `test_git_argv.py` makes its moved-config hook executable; `test_opencode_load.py` reads a log
  value OpenCode writes bare (logfmt quotes a macOS path only when it holds a space).
- **The team coordinator core says `glab`/`gh` "but their reads"**, so the reads it allows are the clients' own;
  "reviewers and integrator on top" pays for it under the core's 4 KB budget.
- **`lk test` keeps the user's `TEMP` and `TMP`** (kit-lk-test-temp): a run's own `<tree>/.bt/<pid>-<n>` is its
  `TMPDIR` alone (`lk_test.TEMP_VARS`, also `exit_runs.py`), which `tempfile` reads first on every OS. Before, a Git
  bash a test started first pinned every later bash's `/tmp` to that folder, deleted after a green run.
- **A faster kit suite** (kit-test-diet): `scripts/tests/test_deployed_suites.py` deploys the team setup and runs only
  its `ci` suite unless `VIBECODE_FULL=1` is set; set, it runs all 5 parts and the runner's own tests (1480 s per
  Python before). `scripts/tests` alone: 1770 s before. A line that must stay OS-only is counted in the commit that
  adds it: `python3 -X utf8 scripts/tests/test_portable.py --update` sets `ALLOWED`'s counts, then its comment says why.
- **A crashing job no longer pins a blank alert:** `tools/jobs/jobs.py` puts a crashed job's exception line into its
  `.work/jobs/alerts.md` line, and a job with no output pins `exit <n>, no output: see its log`; each part of an
  alert line is capped at 200 chars, with the value of an env var named like KEY, TOKEN, SECRET or PASSWORD masked as
  `***`. The cause here, `tools/work/role_value.py`'s helper table, shows `-` per run for a role week with helper
  spawns but no runs, where it divided by zero (the role-telemetry job crashed on every run); a role with a 0
  `budget.week` shows `-` of its budget.
- **Trial fixes, round 7:** the product, architect and plan-review roles get the delete guard (only `.work/` and the
  temp folder pass); a test log, a scratch script and an app run's data file go in `.work/<id>/` (root `AGENTS.md`;
  the `rtk` line moves to the integrator brief in team setups, 11,231 B under the 11,264 B cap);
  `check-docs.py` reds a set-up placeholder (`{{OWNER}}`) left in a deployed doc; a light row's `Fit:` line sits
  under `Tech:`, above `Links:`, in all four docs that name it; the architect answers a no-change brief without an
  edit and puts a third copy in the lowest layer its users may import (a shared UI helper row in "Where a new thing
  goes"; a two-place copy is a minor); `integrate.py` takes a BACKLOG row with no spec as the batch's cause
  (`cause.row_cause`; the ship finds the HANDOVER row) and NO DECISION ROW names `DNEW-<branch>`.
  **Upgrade:** re-merge `AGENTS.md`, `docs/workflow/architect.md`, `product.md`, `PLANNING.md`,
  `docs/specs/_template.md`, `ARCHITECTURE.md`'s table and the reviewer brief; `roles.py gen` for the guard.

- **A busy integrator quiets a READY TO MERGE for an hour, not for good:** `idle_watch.py`'s `idle-integrator-<batch>`
  line waits `INTEGRATOR_MIN` (60 min) while an `integrator` child runs, then fires, ending in the verdict's
  `(head=<sha>)`; before, a stuck queue hid it for as long as the integrator lived.
- **One round-suffix rule:** `news_pins.ROUND_EXT` (`-r<n>`, `-rev`, `-rev<n>`) is read by `news_pins.merged_ids`
  and `ready.in_main`'s merge-subject grep, so a `Merge <batch>-r2:` or `<batch>-rev2:` merge counts as
  `<batch>`'s in both (`in_main` knew neither).
- **`nested-rules.js` follows a linked folder:** a path through a link (macOS's `/var`, which is `/private/var`;
  a junction) never matched the real path git writes for a worktree, so no nested rules came and no
  error was said; paths are compared with their links resolved (`test_nested_rules.py` runs through one).
- **A review's or a round's merge settles its batch's pin:** `news_pins.py` `merged_ids` read a merge of
  `<id>-rev` or `<id>-r2` as a batch of that name, so the pin of `<id>` never showed `merged` (`flow.py pins`,
  `WATCH[pins-stale]`); it now counts the id without the suffix too.
- **A worktree removal through OpenCode's tool asks the owner again** (kit-force-remove): the coordinator's kept
  `opencode_*` allow let `opencode_worktree_remove` run, `force` too (it deletes uncommitted work), with no prompt.
  `roles.json` `agent.ask` adds one `ask` rule after the `keep` allows (`roles.py agent_rules`), so the coordinator's
  last match asks; every call asks, as UNVERIFIED whether a non-shell tool's rule sees its arguments. `lane.py remove`
  and `flow.py prune --yes` stay prompt-free. Upgrade: step 35 (your `roles.json` takes the key by hand).
- **`gate.py` reads the caller's worktree, not its own** (kit-sync-next10): `gate.py run` from another worktree of the
  repository (main's `gate.py` from a lane's folder) takes that tree's `HEAD` (`gate_core.caller`; from a folder
  outside the repository, the script's tree). `gate_slots.branch(sha)` marks a gate with the caller's branch, and
  with none when the caller's `HEAD` is not the sha: the script's tree marked every lane gate as `main`'s, so a newer
  lane head stopped none. The precheck runs in the worktree whose `HEAD` is the sha (`gate_slots.trees`, the caller's
  first): its skip line now reads `<sha8> is no worktree's HEAD (this tree's: <sha8>)`, and a pass in another tree
  ends ` (in <folder>)`. `test_gate.ThisOs`'s spawned child renames its mark in once closed: under load the temp
  folder's cleanup met the child's still-open handle (`PermissionError`, WinError 32).
- **On `main` a role commits by hand only its own files** (kit-trial-fixes-3, trial run `existing-1-c`: a builder
  committed its ask straight on `main`, the coordinator committed `docs/ARCHITECTURE.md` there ungated):
  - roles.json `agent.main_commit` lists them: `build` `docs/` (HANDOVER step 7's ROADMAP commit) and
    `tools/ci/known-reds.json`, `builder` none, the coordinator `docs/ROADMAP.md`, `docs/BACKLOG.md` and
    `docs/log/order.md` (`order.py`'s two), `docs/MERGES.md` (the merge log), `docs/QUESTIONS.md` and
    `tools/ci/known-reds.json` (a shipped old red's `listing`).
  - `git-guard.js` reads each `git commit` such a role types while `main` is checked out (its `-C`, the session's
    folder): its pathspec, else the staged files plus each `git add <path>` of the same command; every changed file
    when `-a` or another call there can stage any. Anything else is refused with `main-guard:`. A commit that ends a
    merge (`MERGE_HEAD`) and a repository's first commit (setup's) pass; `integrate.py` commits in its own process,
    which the hook never sees.
  - The tree a commit runs in is read: a literal `cd`, `Set-Location`, `pushd` (and `popd`) before it in the same
    call, then each `-C` against the one before. A `cd` it cannot read (a variable, `~`, inside `( )` or a `{ }`
    block) refuses, as does a tree named by `--git-dir`, `--work-tree` or a `GIT_DIR`-like variable: set the call's
    `workdir`. The refusal names the tree it judged and never advises `git switch -c` (a shared main tree stays on
    `main`).
  - An allowed file in another form passes (`docs\ROADMAP.md`, an absolute path, a bare `docs` for `docs/`); a
    `--pathspec-from-file` commit counts every changed file.
  - roles.json `agent.main_merge_ff_only` (`build`, `builder`): a `git merge` or `git pull` on `main` passes only
    with `--ff-only` (the last of `--ff`, `--no-ff`, `--ff-only`, as git reads them), `--abort`, `--quit` or
    `--continue`; a merge into `main` goes by `integrate.py`. HANDOVER step 1
    (solo): `git merge --ff-only origin/main`. Not read: whether a fast-forward brings a gated head.
  - Test: `test_git_argv.py` `test_on_main_a_role_commits_by_hand_only_its_files`, on a real repository with a lane
    worktree.
- **A builder never discards, never deletes outside `.work/`, and setup stops at the hand-off** (kit-trial-fixes-2,
  kit trial 2026-12-17):
  - `build` and `builder` get roles.json `agent.git_argv: ["discard"]` and `agent.delete_guard`. `git-guard.js`
    refuses `checkout -- <path>`, `restore`, `stash` and `reset --hard`. It also refuses any delete program whose
    path is outside `.work/` and the temp folder (`git_argv.mjs` `deleteRefusal`); a tracked file goes with `git rm`.
    HANDOVER step 2: a probe lives in `.work/<id>/` or is undone by editing it back. The guard reads a delete run by
    a shell's `-c`, `xargs` or `%` and each path of a comma list; it takes an absolute path into a `.work/` folder and
    refuses `.work` whole and a relative `temp/` (the review).
  - The delete guard skips a parameter's value (`-ErrorAction SilentlyContinue`) and a drive that holds no files
    (`Env:X`), and reads a `$variable` path the same call assigns a literal or a `Join-Path` (trial run
    `existing-1-c`: 7 temp-folder cleanups refused).
  - `deploy.py` ends on a `HAND-OFF` line; SKILL.md section 7: the setup session stops there and builds nothing.
  - `integrate.py` run with the merged branch checked out stops with `ON THE BRANCH` (it printed a false
    `ALREADY MERGED`).
  - Tests: `test_git_argv.py`, `test_deploy.py` `HandOffLast`, `test_integrate_args.py` "on the branch".
- **A prompt's length is the owner's call, not the kit's** (kit-lessons-at-decision): the coordinator's known
  mistakes capped a spawn prompt at "~250 words", `audit_prompts.py` tripped TIER2 on prompts over 300 words (its
  guard: "word cap"), the pre-groomer's brief was capped at 15 lines and `coordinator-ops.md` asked children for
  answers of at most 5 lines, while the owner wanted full context. `AGENTS.md` section 1 now says the owner's word
  on length or depth beats a brief's cap; the prompt-words finding is counted and never trips (the coordinator
  audit's TIER2 line drops it); the caps on a prompt or a brief are gone, and an answer's shape stays its brief's
  default. `scripts/tests/test_doc_gates.py` fails on a template that caps a prompt or a brief by words or lines.
- **A doc's number is its gate's** (kit-lessons-at-decision): `coordinator-more.md` said to compact the checkpoint
  past ~25 KB while the gate refuses it past 20 KB (`role_gate.NOW_CAP`); the briefs' "retire at ~140k" now name
  `budget.retire` and `roles.py ctx`. `test_doc_gates.py` checks each number against the code.
- **Project lessons go to `docs/LESSONS.md`** (kit-lessons-at-decision), not into the kit's `docs/workflow/`
  briefs, which each upgrade parks for a merge; `coordinator-more.md`, `coordinator-mistakes.md`,
  `owner-profile.md` and the global `reply-style.md` say so.
- **`coordinator-core.md` stays under 4 KB** (team, kit-lessons-at-decision): its claim line ("A claim names the
  cheap check that proved it, else UNVERIFIED.") is `coordinator-mistakes.md`'s #7, tagged `[answer]`
  (`lessons.py for answer` prints it), and the core gains the lessons, owner-word and retire lines. `AGENTS.md`
  makes room the same way: the event-log keys it listed are the vault README's examples.
- **A move of `main` under a gated head is `OWED AT MERGE`, not a lane's regate** (kit-sync-next5, regate-once):
  ready-check's `regate` says `OWED AT MERGE` (a pass, counted in its last line) where it said `TODO ... merge main
  and regate`; the merge's one gate covers it (the reviewer's after `git merge main`, or `gate.py run <merge>`).
  `ready-check --ready` is gone (exit 2): `flow.py ready` no longer refuses READY on a regate TODO. Lanes regating each
  move of `main` raised the source project's UI gates per merge from 3.78 to 6.75. `reviewer-brief.md` says so;
  the lane reads it on ready-check's regate line (`none for the lane: READY on this gate`).
- **The rules agree on a pass's gate and on commits to `main`** (kit-rule-contradictions, kit trial 2026-12-17): a
  product lead skipped the architect's gate and the plan review as "a small task", and a solo builder left its ROADMAP
  commit on `main` ungated. `AGENTS.md`: "**never for a small task** (a pass is not one)"; solo: builders commit
  to `main` only in `docs/HANDOVER.md` step 7. HANDOVER step 7 (and its command table), `integrator-brief.md` steps 4-5 and `coordinator-more.md` gate and ship
  `<head>` (the ROADMAP commit; `ship` refuses another sha: `FAIL tree`), not `<merge>`. Pinned by `test_setups.py`
  `test_the_deployed_rules_agree_on_a_pass_gate_and_main_commits`. A deployed project: merge these lines by hand.
- **A builder's plan lives in `.work/<id>/plan.md` and stays** (kit-rule-contradictions, the same trial): HANDOVER
  step 1 put it in `docs/plans/<id>.md` and step 4 said "Delete the plan", so every builder deleted outside `.work/`,
  one by a forced recursive delete of `docs/plans`. HANDOVER steps 1 and 4, `lane-brief.md` steps 1 and 4 and
  `lane-more.md` step 1 changed; the same test pins them and `.work/` in `.gitignore`. `doubt.py` keeps `docs/plans/`
  (it reads tracked files only, so a `.work/` plan never counts). A deployed project: merge these lines by hand.
- **A relative `XDG_DATA_HOME` falls back to `~/.local/share`** (kit-sync-next4, relative-xdg-data-home): the XDG
  spec calls a relative value invalid; `coord-beat.py`, `idle_watch.py` and `ready.py` raised `ValueError` on its
  database's `as_uri()`, and `session-audit.py` misreported it. Each root (`coord-beat.opencode_db`, `mine.py`,
  `coord-audit.py`, `role_data.default_db`, `friction.py`, `session-audit.py`, `metrics.py`) ignores it now.
- **An external lane's ready-check passes a lone `FAIL gate`** (kit-sync-next4, gemini-gate-owed): `ext_lane.py`
  runs `flow.py ready-check` before any gate of the head, so its gate row (`NO GATE ON HEAD`) alone, at exit 1, is
  the gate the launcher runs next; any other failing row, or exit 2, still fails the lane.
- **A role's kept actions are allowed outright** (kit-keep-allows): `roles.json` `agent.keep` only took its actions
  out of `common_deny`, so a global agent of the same name that denies one still won, and an upgrade's `roles.py gen`
  dropped any allow a project had added to its agent file. `roles.py` now writes one `allow` per kept action; where
  the default is `ask`, those actions stop prompting. Test: `tools/work/tests/test_role_registry.py`.
- **A gate held at its first look in the gate line still says its place** (kit-gate-held): `gate_queue.gate_turn`
  checked `gate_wait_minutes` before its `queued: place <n>` line, so a limit reached at the first look ended `HELD`
  with nothing said; the place now comes first, as in the other waits. `GateTurn.test_held` runs at a limit of 0 and
  no longer reads a missing log under load (`FileNotFoundError`, 3 sightings on Python 3.10).
- **`session-audit.py` with a database it can't open falls back to the export** (kit-outside-check): a relative
  `XDG_DATA_HOME` (no file URI) stopped it with a `ValueError` traceback; it now refuses or exports as with no
  database.
- **`role_gate.py stats` re-judges a ctx-cap refusal by both its facts** (kit-outside-check): a logged
  refusal whose prompt held a `Needs its context:` line counts as wrong; its test now covers it.
- **Facts from the source, today.** `coordinator-mistakes.md` is folded into conclusions, one bold line a topic,
  with five new ones: re-measure an old "can't" or a one-source fact before a plan rests on it, ask people last, hand
  over every blocking sign-in in one turn, plan to a set date backward, and look at a diagram's picture before its
  merge. The coordinator core's claim line says an old ticket, note or memory is a lead to check on current data;
  the lane brief's "Outside facts" re-queries an old or one-source fact; the helper block says a lookup through
  another command-line client is a builder's research job. Merge the three docs and regenerate the agents
  (`roles.py gen`).
- **The history is rewritten once; every tag moves to the rewritten copy of its commit.** Only commit messages
  change: each commit's tree and each tag's files stay the same. A clone made before: `git fetch --force --tags`, then
  `git reset --hard origin/main`, or a fresh clone; a plain `git fetch --tags` refuses a moved tag and keeps the old
  one. README's install lines fetch with `--tags --force` and take the newest tag by
  `git -c versionsort.suffix=-beta tag --sort=-v:refname`, so a release sorts before its betas
  (`test_upgrade.py` sorts the same way).
- **After a compaction the coordinator re-reads its start reads before any step,** not only before a spawn, a
  post or a reply to a child (`coordinator-core.md` and the coordinator's agent file). A coordinator that read
  the old line as leave to work by itself did a docs rebuild inline; `coordinator-mistakes.md` now says such work
  goes to the librarian; the compaction plugin's reminder (`core-keep.js`) says the same.
- **Two gates in one second keep their order.** A gate result's `at` is whole seconds and `gate_history.gates`
  broke a tie by sha, so a red and its fix gated in one second could read in the wrong order and the fix's next
  re-gate carried nothing (`test_gate_cache.py` Carry: red 6 in 20 runs, 2 in 3 deployed, the same at base). A
  result now also holds `at_ns` (`time.time_ns()`), the first sort key, beside its `at` to the ms; an older result
  without it sorts by its `at`; a tie goes by the order the files were written, never by sha. `Carry` checks two
  sibling lanes of one second in both orders. Merge `tools/ci/gate.py`, `gate_history.py` and `tests/test_gate_cache.py`.
- **The vault reads a ROADMAP row's uppercase id when a batch has it.** `TICK_ID` stays lowercase (a backticked
  word such as `QA` is no id); `vault_parse.themes` also reads a backticked id of either case when BACKLOG or a spec
  names that batch, and a ROADMAP row of the wrong cell count is a miss, not a crash. Merge
  `tools/vault/vault_parse.py`, `vault_build.py` and `tests/test_vault_parse.py` (`Ids`).
- **The vault tests hold no whole decision token.** `test_vault_parse.py` and `test_vault_build.py` wrote a lane's
  token whole, so `integrate.py` refused a merge that carried them; each builds it at run time (`"DNEW" + "-alpha"`).
  Merge both.
- **The set-up asks no install about another machine.** `/vibecode`'s interview is two questions (paying, pace);
  **Remote** is an optional feature, off by default, asked as a second question in the setup pick (SKILL.md
  section 5). Only its pick asks the second machine's ssh host, folder and system and probes it. An answers file
  that holds `"REMOTE": true` keeps it on and asks nothing. `scripts/tests/test_no_source_names.py` now also fails a
  machine's word (whole words, digits after them included, and a chip), the commit-message check with it; its
  fixtures say `box` and `dev`. A word too private to write even in parts goes one a line into the clone's
  `.git/info/private-words` (never tracked) or `VIBECODE_PRIVATE_WORDS`; without either, the scan's private check
  shows as skipped. Tests: `test_setups.py` `RemoteOptIn`.
- **`gate.py` split into 8 files** (it was 2,003 lines): `gate.py` keeps the command (`build_plan`, `describe`,
  `do_run`, `main`); `gate_core.py`, `gate_slots.py`, `gate_part.py`, `gate_base.py`, `gate_reds.py`,
  `gate_history.py` and `gate_ship.py` hold the rest, each at most 400 lines, each function at most 80. Behaviour is
  unchanged. A test or tool that replaced `gate.<name>` now replaces it on the file that holds it (`test_gate.py`
  gets them from `sys.modules`); `autodeploy.py`, `vault_now.py` and `merge_gate.py` import `gate_core`.
- **A spawned session is the coordinator only by its `agent`** (`role_data.role_of` takes the parent; `reads.py`
  passes it). A brief or title says "coordinator" only anchored: `You are the [new] coordinator`, a title starting
  `Coordinator`; a brief naming `coordinator.md` or `coordinator-now` no longer makes one. New role: `researcher`.
- `role-telemetry.py`'s `doc-whole-read` fires only on a doc the kit searches (DECISIONS, QUESTIONS, ROADMAP,
  MEASUREMENTS, MERGES), no longer on any doc read whole.
- **Two more refusals with the fix:** no `tools/work/model-prices.json` (`no price file <path>`, never priced $0); no
  `opencode` on PATH for `cache-ttl.py`, `tokens-since.py` and `role_data.py prices`.
- **`session-audit.py` refuses a session id with no `opencode` on `PATH`** (`kit-port-coord-docs`): exit 2 and one
  line naming the fix (install it, or pass a saved export `.json`), where it crashed with a traceback. `lane.py`'s
  skipped `--link` line now names the fix too; the worktree is still made, exit 0.
- **The kit names the OpenCode it needs and stops on an older one** (`kit-opencode-min`): an OpenCode without
  `opencode api` answered `jobs.py sync` with its whole help text, which an agent read as a result. `jobs.py` (before
  its first `opencode api` call) and `deploy.py --install` read `opencode --version` and, below the minimum in the
  README's Install or unreadable, exit 1 with one line: the version found, the minimum, the update command. A dry
  `sync` prints that line in place of the live lists and still prints the calls. `jobs.py` says its `<prefix>jobs`
  session holds the jobs only and is no second coordinator. `scripts/tests/test_opencode_min.py`.
- **A guessed coordinator counts only within 6 hours** (`coord-beat.py` `LIVE_H`): a retired one no longer gets the
  alerts. An archived child session no longer shows as "ended 2 min ago".
- `roles.py gate --check x` runs the check: an exact match let it fall through to the per-call gate and pass silently.
- `coord-audit.py` (team) prints the kmap-use share and never trips on it, and drops its `helper share of reads` check:
  its report names `cost.py`'s `helper` lines instead.
- **Vault notes moved** (`kit-port-vault-2`): a spec is its batch's note (`batches/<id>.md`, the spec below the row's
  facts), no longer `docs/specs/<id>.md`; the next build deletes the old copies (one you edited is a conflict, kept).
  A batch's status comes from the template's BACKLOG statuses (`ready`, `needs grooming`, `merged <date>`, ...): a
  row whose status fits none is a miss. The hub is Now, then Next up beside the merged batches. A property whose
  name YAML 1.1 reads as a boolean (`n`, `no`, `on`) is written quoted.
- **A vault table row off its header's cell count is a miss** (`kit-port-vault-2`): the build exits 1 and
  names each row (`docs/DECISIONS.md:<line>: N cells, the header has M`, `BACKLOG row: <the row>`);
  `vaultify.py --src . --git off --mesh off` lists them. Only a DECISIONS row short of trailing cells passes: they
  read empty (an older project's rows with no `Binds`).
  Fix each listed row before your first build.
- **The doc readers moved** from `tools/kmap/kmap_parse.py` to `tools/vault/vault_parse.py` and `vault_text.py`
  (kmap, the vault and `cause.py` share them). `deploy.py` ships the two with the vault off. `cause.py` imports
  `spec_try` on first use; without `vault_parse.py` it prints one line naming the fix and reads the report's Try only.
- **`Now.md` moved to `<vault>/live/Now.md`;** vaultify moves an older vault's root `Now.md` there once. `live/` is
  git-ignored in the vault's own repo (`vault_git.IGNORE`).
- **`vaultify.py` split** under 400 lines: the logs went to `vault_logs.py`, the git reads to `vault_source.py`.
  Its JSON line adds `moved`, `dangling`, `settings_added` and `reload`.
- **The vault hook** logs `dangling=<n>`, prints its one line on a dangling link too, and plans around another hook
  tool's hooks by their mark (`hook.py print`).
- **jobs.py refuses a prefix still holding `{{`** with the fix (set `prefix` in `tools/jobs/jobs.json` to your
  project's name and a colon).
- **`gate.py wait <sha> [--only]`:** silent while a gate of the sha lives, then its lines (at most 15) and its exit,
  one call instead of a sleep loop; `DEAD`/`NONE` exit 1. The `RUNNING` refusal of a second `run` names it.
- **Old reds** (`gate.py`): up to 3 NEW reds run alone 2 times at the base; red there at the same `at` with the same
  error, each is `old` (`KNOWN-RED`) with a ready `known-reds.json` entry and `docs/QUESTIONS.md` row. `ship` refuses
  old reds judged anywhere but at the sha's merge-base with `origin/main`. A known red may carry `at`.
- **A lane's stop cap** (`gate.py`, opt-in per part: `stop_flag`, e.g. `--maxfail={n}`): a lane's first pass stops
  after `stop_reds` (5) reds plus the part's known reds; stopped with none new (after the base check: old reds count
  as none new), the part runs whole once more in the same gate. `ci.json`'s `unit` and `e2e` parts carry an empty `stop_flag`.
- **Fail-first order** (`gate.py`, opt-in per part: `"order": true` with `files_cmd`, `match`, `junit`): the files of
  the last 20 gates' reds and of the diff run first, as their own run, then the rest; one count, one red list.
  `gate.py plan` shows it as `order=(...)`.
- **The red history on each NEW line** (`gate.py` `red_history`): `[NEW in 5 gates since 3c5a6ad0]` or `[red in 2
  gates, never NEW]`, read from the gates' own `.work/ci/<sha8>.json` (each now holds its end time `at`). Nothing to set.
- **One red per test id** (`gate.py` `fold`): an id failing twice in a run (two projects or browsers, a loop) is one
  red, rerun and judged once, `tests: 2` in the json; the line's `known`/`alone`/`waited`/`new` count failed tests,
  so they add up to the part's reds. Before, each failure was its own red and its own runs alone.
- **`gate.py ship` with no git remote `origin`** refuses first, `SHIP <sha8> NO REMOTE`, naming `git remote add origin
  <url>`; it used to end `FAIL fetch: git fetch failed`. A failed fetch now gives git's first error line.
- **`gate.py run` exits 3** when held (every gate slot taken and no `--queue`, or `gate_wait_minutes` in the line:
  `GATE <sha8> HELD`) or `STOPPED`, and **6** when the precheck refuses (`GATE <sha8> PRECHECK`, nothing queued).
  A third whole gate at once, which ran before, is now `HELD`: a script that gates in parallel passes `--queue`.

- **New refusals,** each with nothing merged or written:
  - `integrate.py` `MAIN TREE CHANGED`: another session's staged change, or an unstaged one on a file the merge writes.
  - `integrate.py` `NO DECISION ROW`: the branch cites a `DNEW-<branch>` token with no DECISIONS row.
  - `integrate.py` `MERGE REFUSED`: git would not start the merge (an untracked file in the way).
  - `integrate.py` `RELATIVE TRY`: the report's Try runs a command with a relative path and names no absolute folder
    to run it from (`cause.py` `try_refusal`).
  - `merge-log.py` `MERGES CHANGED`: `docs/MERGES.md` has uncommitted changes.
  - `merge-log.py` `TOKEN IN ENTRY`: a `DNEW-<branch>` token in the entry's text.
- **The rowless tooling batch:** an id with no BACKLOG row on main or the branch merges with no HANDOVER row
  (`NO ROW: <id> ... (no BACKLOG row on main or the branch)`), as a `Row: none` report or `--no-row` does.
  `--no-row` with a `--covers` id prints `NO ROW: <id> (covered)`.
- Lane docs (`docs/HANDOVER.md` step 4, `docs/DECISIONS.md`, team `docs/workflow/lane-more.md`): a lane's new decision
  is `DNEW-<branch>`, no longer `NEW` (`NEW` still merges, but nothing can cite it).

- Lane brief, step 3: "unit" is the gate's own command (`tools/ci/ci.json`), never one folder of it, so the count a
  builder reports matches the gate's.
- The product brief and `PLANNING.md` "Grooming": a pre-groomer's brief carries an `Asked:` line quoting the owner's
  yes. The spawn gate refuses an on-request role without one.
- **The coordinator is soft gold (`#d7a657`), no longer ochre (`#9d7634`):** the ochre read brown in the agent list.
  `roles.json`, the solo and team agent files and the global agent changed.
- **A compaction no longer leaves the coordinator on the summary alone** (a project, 2026-12-09: the core survived
  every compaction, yet the session skipped `reply.py check`, `flow.py prompt` and the lookups). `core-keep.js` ends
  each coordinator summary with `## First after this summary`: `coordinator.md`, `coordinator-mistakes.md` and
  `.work/coordinator-now.md` by full path, read again before any spawn, post or reply. The team core says the same.
- **The first message is a task, not a hello.** The coordinator core (solo, team) and `/coordinator`: the start reads
  come unasked, then the message's ask in the same turn, never "ready, what next?". The global coordinator agent's
  Start is 4 steps: where it is (a set-up project, `.vibecode/<part>/`, nothing), setting the kit up itself by the
  skill `vibecode` when nothing is there, the start reads, then the first message. Test: `test_first_message.py`.
- **The gate runs an existing project's own checks from the deploy** (a trial on a Python project, 2026-12-10: every
  builder stopped at `no cmd in tools/ci/ci.json`, behind a `bootstrap` row written for a new project). The answers
  `GATE_TYPES` and `GATE_UNIT` fill the `types` and `unit` parts of `tools/ci/ci.json` (with no JUnit path: one
  result per part). A folder with code in it (the set-up's `EXISTING`, a JSON boolean; no answer: a top-level folder
  or a file not a dotfile, a document, a README or a LICENSE, `kit_upgrade.looks_existing`) gets no `bootstrap` row,
  ROADMAP row or "Batch 1 is always `bootstrap`" line; a gate command left empty makes its first row `gate`, which may
  add the stack's smallest test command with one smoke test and sets `unit`'s `junit` to its report or empties it.
  The record keeps the raw commands, so an upgrade renders `ci.json` the same. Tests:
  `test_existing_gate.py`, and `test_trial.py` runs the gate on the seed after its deploy.
- **A new ask goes to `/product`, and a refused edit is the rule, not a fault** (a trial on a project deployed before
  its first ask, 2026-12-10: the solo coordinator skipped its start reads, wrote the feature's tests itself, was
  refused 15 times and asked the owner to allow edits). The solo core: a feature, change or fix not in
  `docs/BACKLOG.md` is "Open a new session in this folder and type `/product <their words>`", with no code reads
  first; a row already there is `/builder`. Both cores: a refused edit (`Permission denied: edit`) on a code file is
  never retried and never asked leave for. Test: `test_first_message.py`.
- **The coordinator deletes no file outside `.work/` and the OS temp folder** (live runs, 2026-12-09: it wiped the kit
  it had deployed with `Remove-Item -Recurse`, then removed `.gitattributes`, `.gitignore`, `AGENTS.md` one by one).
  Its agents (global, solo, team) refuse `Remove-Item`, `rm`, `del`, `erase`, `rmdir`, `git rm`, `::Delete(` and every
  recursive delete; `Remove-Item`/`rm` of one path under `.work/` or the temp folder runs, never the folder itself.
  A delete inside an inline interpreter is refused too (a live probe ran `cmd /c "del /q x"`): `cmd`, `pwsh` and
  `powershell` whole, `bash`/`sh`/`zsh -c`, `iex`, `git clean`, `.Delete(`; a script still runs by `pwsh -File`. Known
  limits and false refusals are named in the rule's comment. `shell_deny` is renamed `shell_rules` (it holds allows):
  an entry takes a 3rd item, `"allow"`. Edits: Markdown, `docs/` and `.work/` only. Upgrade: merge the `coordinator`
  entry of `tools/work/roles.json` and `roles.py`'s `shell_rules` line, then `python3 -I -X utf8 tools/work/roles.py gen`.
- **A lane installs and fetches nothing (team):** the builder's and the integrator's agents refuse `npm ci`, `npm
  install`, `npm i`, `npm uninstall`; the builder's `git fetch` too (the coordinator keeps `main` current;
  `HANDOVER.md` step 1 and `lane-brief.md` say so). Upgrade: merge both `agent` entries, then `roles.py gen`.
- **The deploy makes the repository itself:** a target in no repository gets `git init -b main` (its `git:` line); one
  inside a repository is kept. `SKILL.md` step 3 keeps only the first commit.
- **`deploy.py --global` refuses your account's own config folder** without `--real-home` (the profile is read from
  the OS, not from HOME: a test that isolated only `XDG_DATA_HOME` wrote `tui-plugins/ctxpick` into a real config).
- **Smaller:** one `UNFILLED placeholders:` line also names the agent files OpenCode drops; the tour's role clauses
  lose the comma a cut brief pointer left (`worktree,, unattended`); a deployed `.gitignore` ignores `__pycache__/`.
- **What OpenCode loads is now tested, not assumed** (`scripts/tests/test_opencode_load.py`, the installed `opencode`,
  skipped without it). Measured on OpenCode 2.4.1: started in the tree (a root install, or in `.vibecode/<part>/`),
  it lists every agent and loads every plugin; started at the top of a repository with parts, none of the part's.
  The global coordinator, started there, now says so and gives the restart line (`cd .vibecode/<part>`, then
  `opencode`) instead of working in the part; the deploy prints where to start when the target is not the repo's top.
- **`lk.py grep <pattern> -- -i` on Python 3.10** passed `-i` as an option: 3.10's `parse_intermixed_args` reads an
  option after `--`. The words after `--` are now cut off before argparse (`lk_args.grep_args`).
- **A missing setting refuses with the fix:** `flow.py prompt <ses_id>` with no OpenCode database (set
  `XDG_DATA_HOME`), `flow.py backlog-stale` with no backlog table (exit 2: set `FILE`, `HEAD`, `STATUS`), `lk.py test
  --pytest` with no pytest in the chosen python (exit 2), `precommit.py install` with a check missing (exit 1).
- **`flow.py note` takes exactly `<TYPE> "<text>"`:** an extra word (`--at 06:25`) landed in the logged text; it is
  now refused with the usage line (exit 2) before anything is written.
- **`roles.py set <role> budget.cap_resume=false`** wrote the string `"false"`, which counts as on; `true` and
  `false` are now written as JSON booleans.
- **An agent file with a `{{...}}` left in its head is dropped by OpenCode without a word** (`model: {{M_COORD}}`:
  no `coordinator` in the agent list). The deploy now names such files with the `roles.py set <role> model=` fix.
- **ISO times read on 3.10 as on 3.11:** a `Z` suffix and a fraction of any length. 3.10's `fromisoformat` raised
  on both, so the pacer crashed on a `resets_at` ending in `Z`. Each caller (`pacer.py`, `kmap_found.py`, `tour.py`,
  `tokens-since.py`) has its own `when()`. A bad value: the pacer shows `?` for that reset; kmap counts the evidence
  at 0; the tour restarts its clock; `tokens-since.py --since` exits 2 naming the forms it reads.
- **A path with a space, an em dash or other non-ASCII is one file** to `lk look`, `lk test` and `lk status` (a
  conflict's files), `guard-debt.py` and `guards_owed.py` (team): their git path lists read `-z`, so git no longer
  quotes `docs/a — b.md` into a file no guard or lookup found. `lk status` reads its conflicts with `-z` too: a path
  with a `"`, a `\` or a tab, which `core.quotepath=off` still quotes, comes back whole. kmap and
  the vault already read with `core.quotepath=off`; new tests guard both.

- **Docs name a role, never its model** (`kit-trial-fixes`): prose said `{{M_ARCH}}` where `roles.py set` never
  reaches, so a project's docs kept the deploy's models. A model now sits only in `roles.json` (a role's `model`, or
  its new `alt` map: `builder.alt.hard`, `architect.alt.quick`, `reviewer.alt.delta`, set as `alt.<name>=<provider/id>`
  and printed by `show`) and in an agent's or command's `model:` line. Solo's `/builder` gets the role `build`
  (`unless` a lane brief exists, `present()`), so `set build model=..` rewrites it. `roles.py check` reads a spawn as
  role `<x>` (was `a <x> (`<model>`)`). Guard: `scripts/tests/test_models.py`.
- **The coordinator never discards uncommitted work:** its agent refuses `git checkout -- <path>`,
  `git checkout <rev> -- <path>`, `checkout .`, `restore`, `reset --hard`, `stash drop`, `stash clear` (with `rm` and
  `clean`, `checkout -f`, `switch -f`, `read-tree`, `update-ref`), and `coordinator-core.md` says so (the
  kit-trial's coordinator threw away 20 files).
- **The reviewer's commit goes through the hook:** its agent refuses `--no-verify` and any prefix of it, `commit -n`,
  `commit --amend`, `core.hooksPath`, `rebase`, `stash`, `checkout`, `restore`, `clean`, `switch -f`, `branch -f` and
  `update-ref` (with `push`, `reset`, `worktree remove`), and a config file moved on the call (its `core.hooksPath`
  skipped a failing hook on real git): `GIT_CONFIG*`, or `HOME`, `USERPROFILE`, `HOMEDRIVE`, `HOMEPATH`,
  `XDG_CONFIG_HOME` set.
- **A glob deny cannot read git's words; `.opencode/plugins/git-guard.js` does** (`kit-trial-fixes` review: `git.exe`,
  `git -c a.b=c checkout -- x`, `reset HEAD --hard`, `commit -nm`, `--no-verif` all passed the denies). For each role
  `roles.json` `agent.git_argv` names (coordinator: `discard`, `delete`; reviewer: `discard`, `hooks`, `history`), it
  splits the shell call into git calls (`;`, `&&`, `|`, `( )`, `$( )`, `bash -c '...'`, a full path, `git-<command>`,
  the escapes `` ` ``, `^`, `\`), reads joined short flags and any unique prefix of a long option, and refuses what
  it cannot read: a `-c` key outside a short list, an unknown command (an alias), a variable where a value decides.
  Git under another name is refused too (round 2): a variable or a `( )` as the program word before a git command's
  word (`& $g checkout`, `. $g`, `call %g%`, bash `$g ...`), and `git` as a value (`$g='git'`, `g=git`, `Set-Alias g git`,
  `alias g=git`, `set g=git`, `doskey g=git`).
  The coordinator's `checkout` takes `main`, `-` or `-b <new>` only: switch branches with `git switch <branch>`. A
  crash on a call that names git refuses it. Guard: `tools/work/tests/test_git_argv.py`.
- **Not caught by any rule, and still forbidden:** a script run from a file, `[Diagnostics.Process]::Start('git', ...)`,
  `Start-Process @x` with `$x=@{FilePath='git'; ...}` (`Start-Process git` is refused), pwsh `-EncodedCommand`,
  another program's own git call (`python -c "subprocess.run(['git', ...])"`, `perl -e "system('git', ...)"`, `node -e
  "execFileSync('git', [...])"`), a copy of `git` under another name, an
  alias already in a config file when its name is a git command's, and a git name built without the word `git`:
  `& ('g'+'it') checkout -- x`, `iex ([char]103+'it ...')`, `& $env:G` set outside the call.
- **`roles.py show` lists this tree's roles only** (no `build` in team, no `builder` in solo), and solo's `build`
  budget reads its `/builder` sessions, which `role_data.py` books as `builder` (`roles.json` `spend_as`).
- **A merge with no remote logs itself:** `integrate.py` runs `merge-log.py` and commits `docs/MERGES.md` when
  `git remote` is empty (no `gate.py ship` runs there); `MERGES.md NOT LOGGED` stops it otherwise.
- **No false `ready-<batch>` from coord-watch** (team): a reviewer idle on its own background shell (`ready.shelled`:
  a `running` shell row of the opencode db's `job` table, under `JOB_MIN` 240 min) is live; a line `CLOSED <batch>`
  makes the batch done; a review's `Reviewed: ... head <sha>` line covers that head; a draft READY line
  (`head=<sha after the gate>`) is none, and a new round's last final READY line is the one read.
- **A path with a space or an em dash is one file** to `gate.py` (plan, ship, cache, history, shares),
  `autodeploy.py`, `integrate.py`, `spawn_check.py`, `reads.py`, `ready_check.py` and `review-pack.py`: each git path
  list is read with `-z`. `.split()` cut a spaced path into words, and git quoted a non-ASCII one.
- **The reviewer is told how a scratch worktree goes** (team): `reviewer-brief.md`'s gate part names
  `python3 -I tools/work/lane.py remove <lane>`, never a raw `git worktree remove`, which its agent denies; the
  reviewer's `git_why` in `roles.json` (and so `.opencode/agents/reviewer.md`) says the same.
- **Each role agent opens with its brief and this project's rules** (part 2): measured, role sessions skipped their
  brief, followed a machine-wide rules file's precedence claim over the project's `AGENTS.md`, and searched from
  `/`. `roles.py gen` opens every agent body with `## This role, every turn`: read the brief first (the role's first
  `briefs` entry that exists), this project's `AGENTS.md` and the brief win over machine-wide rules for role work
  while security, credential and policy rules still hold, and list or search under the named roots, never `/` (each
  role's shell denies `find /`). `AGENTS.md`'s shell traps say the same. `test_role_registry.py`.
- **A role may write its scratch** (part 2): measured, the refused writes of a librarian and a designer were
  scratch scripts and data, not their `.md` reports. A role with an edit allowlist may now write `.work/*`, and its
  head names the main tree's `.work/<task>/` for them. `test_role_registry.py`.
- **The owner-profile fallback loads only when it is needed** (part 2): `owner_profile.py sync` counted the rules'
  markers in the global `AGENTS.md` alone, so it wrote `.opencode/owner-profile.md` on a machine whose rules sit in
  an `instructions` file. It now reads each rules file a session loads: the global `AGENTS.md` (else `CLAUDE.md`), the
  `instructions` of the global `opencode.json` and `opencode.jsonc`, of `OPENCODE_CONFIG` and of
  `OPENCODE_CONFIG_CONTENT` (`OPENCODE_CONFIG_DIR` moves the folder; comments and trailing commas are read).
  `test_owner_profile.py`.
- **An upgrade adds a state file the kit added after the deploy** (part 2): `plan()` skipped every state file, so
  step 33's `docs/LESSONS.md` never reached an upgraded project. One neither on disk nor in the record is now
  `ADDED`, then the project's; one the project deleted stays deleted. `test_upgrade.py`.
- **The snippet's `M_ARCH` limit** (part 2): the architect retires at ~140k like the product lead, so
  `opencode.snippet.jsonc` gives it the same `limit.input` (214286: it compacts at ~150k).

### Upgrade a project deployed with v2.3.0

0. **The record, first:** `deploy.py upgrade <folder> <answers.json>` lists each kit file that differs (`DIFFERS`) or is
   new (`ADDED`); `--apply` adds the new ones, parks the kit's text of each differing one in
   `.work/kit-upgrade/<version>/`, moves your generated agents to `.work/kit-upgrade/<version>/old/` and writes
   `tools/work/kit.json`. A differing file stays `DIFFERS` (behind) until you choose: `--take-kit --apply` replaces the
   differing code (`.opencode/`, `tools/`) and moves yours to `old/`; `--keep-mine --apply` keeps the rest as yours
   (`EDITED` from then on). Then the steps below are a merge of the parked files; `deploy.py status <folder>` prints
   `0 behind` and exits 0 once nothing differs.
1. Merge `tools/work/roles.py` and `tools/work/tests/test_role_registry.py`. To unpin the coordinator, add
   `"pin_model": false` to its `agent` entry in `roles.json`, then run `roles.py gen`.
2. Team: merge step 3 of `docs/workflow/lane-brief.md`. All setups: merge step 2 of `docs/workflow/product.md` and
   the pre-groomer line of `docs/PLANNING.md` "Grooming".
3. The coordinator's colour: `python3 -I -X utf8 tools/work/roles.py set coordinator color=#d7a657` (it regenerates
   `.opencode/agents/coordinator.md`). The global agent: `deploy.py --global --force --real-home` (it overwrites the kit's own
   files in `~/.config/opencode` only).
4. Team: merge `.opencode/plugins/core-keep.js` and `tools/work/tests/test_core_keep.py`. Solo and team: merge the
   "first message" lines of `docs/workflow/coordinator-core.md` and `.opencode/commands/coordinator.md`, then
   `python3 -I -X utf8 tools/work/roles.py gen` (it appends the core to the coordinator agent). Check by hand once: a new coordinator
   session whose first message is a task reads its start reads, then does the task.
5. Team: copy `.opencode/plugins/relpath-guard.js`, `tools/work/relpath.mjs` and
   `tools/work/tests/test_relpath_guard.py` from the kit; restart OpenCode so it loads the plugin.
6. Copy `.opencode/commands/digest.md`, `tools/work/digest.py`, `digest_data.py`, `role_data.py` and
   `tools/work/tests/test_digest.py` from the kit.
7. Step 3's `deploy.py --global --force --real-home` also brings the global agent's parts line (from the repo's top it sends you
   into the part). Check by hand once that the rules reach the model, in the project's folder (`build` carries no
   kit text, so only `AGENTS.md` can answer): `opencode run --agent build "Without any tool call: quote the first
   line of the project rules in your instructions, or say NONE."` It quotes `# <project>: rules for every AI
   session`. At the top of a repository with parts, the same ask says NONE (or the repository's own rules).
8. **Take these 5 together:** `tools/work/merge_text.py` (new), `tools/work/cause.py`, `tools/work/integrate.py`,
   `tools/work/merge-log.py` and `try_of` in `tools/ci/gate.py`. `integrate.py` and `merge-log.py` import `merge_text`
   and `cause`; `cause.py` imports `tools/vault/vault_parse.py` (`spec_try`, step 10). One merged alone fails with `ImportError`;
   `gate.py ship` with an old `cause.py`, or the reverse, fails with `TypeError` (`try_in` takes the tree now). Then
   their tests: `tools/work/tests/test_merge_text.py` (new), `test_cause.py`,
   `test_integrate_args.py`, `test_integrate_vault.py`, `test_merge_log.py`, `tools/ci/tests/test_gate.py`.
9. Merge `docs/HANDOVER.md` steps 4 and 5 and the head of `docs/DECISIONS.md`. Team: merge step 2 and 5 of
   `docs/workflow/integrator-brief.md`, `docs/workflow/lane-more.md` section 4, `docs/workflow/coordinator-more.md`
   ("Decision numbers") and `tools/work/flow-templates/resume.md`.
10. Copy `tools/work/lk.py`, `lk_args.py`, `lk_ci.py`, `lk_test.py`, `precommit.py`, `docs/workflow/tools.md` and
    `tools/work/tests/test_lk.py`, `test_lk_ci.py`, `test_precommit.py`; add `.bt/` to `.gitignore`. Then
    `python3 -I -X utf8 tools/work/precommit.py install` once per clone. Team: also `flow.py`, `sessions.py`,
    `prune.py`, `cold.py`, `backlog_stale.py`, `restart_oc.py` and their `tools/work/tests/test_flow_*.py`;
    `flow.py restart-oc` needs no setting (`SCHEDULE` is optional). Each line of `docs/workflow/tools.md` names what
    to set and its check.
11. **Take these together:** `tools/work/role_data.py`, `role-telemetry.py`, `telemetry_rules.py` (new),
   `telemetry_sessions.py`, `cost.py`, `reads.py`, `keepwarm.py`, `cache-ttl.py`, `tokens-since.py`, and the "Telemetry,
   cost" section of `docs/workflow/tools.md`. `role-telemetry.py` imports `telemetry_rules`; `cost.py` needs
   `role_data.window_spend`; `reads.py` passes `role_of` a 4th argument. One alone fails with `ImportError`,
   `AttributeError` or `TypeError`. Then their tests: `tools/work/tests/test_role_telemetry.py`, `test_cost.py`,
   `test_reads.py`, `test_keepwarm.py`, `test_role_value.py`, `test_opencode_calls.py`.
12. **Take kmap and the vault together:** copy `tools/vault/vault_parse.py` and `vault_text.py` (new) with
    `tools/kmap/*.py` and `tools/work/cause.py`; an old kmap with the new readers, or the reverse, fails with
    `ImportError`. Then the vault: `vaultify.py`, `vault_logs.py`, `vault_source.py`, `vault_links.py`,
    `vault_landed.py`, `vault_props.py`, `vault_app.py`, `vault_now.py`, `vault_git.py`, `hook.py`, the README and
    `tools/vault/tests/`. Run `python3 -I -X utf8 tools/vault/hook.py install` again (it rewrites ours), add `live/` to
    `<vault>/.gitignore`, then build once: `python3 -I -X utf8 tools/vault/vaultify.py` prints `"misses": 0`.
13. Merge `tools/jobs/jobs.py` and `jobs.json` (keep your `prefix`), then `python3 -I -X utf8 tools/jobs/jobs.py sync`
    to see the plan and `sync --apply` to make it. Copy `tools/work/tests/test_map.py`.
14. Merge the kmap, map, jobs and vault lines of `docs/workflow/tools.md`.
15. Take `tools/ci/gate.py` and every `tools/ci` file it imports together: `gate_base.py`, `gate_cache.py`,
    `gate_cancel.py`, `gate_core.py`, `gate_history.py`, `gate_hold.py`, `gate_line.py`, `gate_part.py`, `gate_pick.py`, `gate_reds.py`,
    `gate_queue.py`, `gate_ship.py`, `gate_slots.py`, `hosts.py`, `shares.py`, `skips.py`, `lock.py` and `autodeploy.py` (one missing
    fails `gate.py` with `ImportError`), and `tools/ci/blind-ok.json` (`skips.py` reads it). Copy the new tools
    `tools/ci/gate_flow.py`, `nightly.py` and `push_lts.py`, and each new `tools/ci/tests/test_*.py`. Merge
    `tools/vault/hook.py`: it kicks `push_lts.py` after `autodeploy.py` (no `"lts"` in `machine.json`: nothing is
    pushed). With them take `tools/vault/vault_now.py`, `tools/work/merge_gate.py` (they import `gate_core.py` now),
    `tools/vault/tests/test_vault_log.py`, `tools/ci/tests/test_gate.py` and `tools/ci/README.md`. A change you made to
    the old `gate.py`: carry it into the file that now holds its function (`tools/ci/README.md` lists them).
    `tools/ci/ci.json`: add `gate_slots`, `gate_wait_minutes`, `precheck`, `precheck_minutes` if you want them shown
    (missing keys take the defaults). Copy `docs/workflow/tools.md`. The same `gate.py` brings `wait` and the `NO REMOTE`
    refusal of `ship`.
16. Merge `.opencode/plugins/spawn-gate.js` (its `--model` line), `tools/work/role_gate.py`, `roles.py` and
    `tools/work/tests/test_role_gate.py`; copy `tools/work/spawn_gate_check.py`; add `"cap_resume": true` to the
    `budget` of architect, product and designer in `roles.json`. Check: `python3 -I -X utf8 tools/work/roles.py gate
    --check` prints `gate check ok`. Team: merge `flow.py` and `tools/work/tests/test_flow.py`.
17. All setups: merge `tools/work/session-audit.py`, `check-docs.py`, `docs/workflow/tools.md` and sections 3 and 6
   of `docs/HANDOVER.md`; copy `tools/work/tests/test_session_audit.py`. Team: copy
   `docs/workflow/coordinator-ops.md`; merge `coordinator.md`, `integrator-mistakes.md`, `lane-mistakes.md`,
   `tools/work/lane.py` with `tests/test_lane.py`; then `python3 -I -X utf8 tools/work/roles.py gen`. Check:
   `python3 -I -X utf8 tools/work/check-docs.py` passes.
18. Team: copy `tools/work/alive.py`, `alive.mjs`, `watchdog.py`, `ready.py`, `ready_check.py`, `guards_owed.py`,
    `python_stub.py`, `lock_watch.py`, `tree_watch.py`, `news_pins.py`, `eta.py` and their tests; merge
    `coord-watch.py`, `reply.py` and the `watchdog` job of `tools/jobs/jobs.json`, then
    `python3 -I -X utf8 tools/jobs/jobs.py sync --apply`: until each job has run once, `alive.py` says `no beat yet`
    for it. Check: `python3 -I -X utf8 tools/work/alive.py` prints `OK hh:mm`.
19. Team: **take these together:** `tools/work/coord-beat.py`, `beat_lines.py` and `beat_waits.py` (new) and
    `tools/work/tests/test_coord_beat.py` (new); the new `coord-beat.py` imports both, so it alone fails with
    `ImportError`. All setups: merge `tools/work/order.py`, `role_gate.py` and their tests, the helper lines of
    `docs/workflow/{architect,librarian,plan-review,pregroomer}.md`, the architect's guard-debt signal, the regrooming
    line and the Preview rule of `docs/PLANNING.md`, `docs/workflow/tools.md`, `docs/workflow/designer.md` and line 3 of
    `docs/ROADMAP.md`; copy `docs/PREVIEWS.md` (new); `docs/PROMPTS.md` line 3, the `**Scope:**` lines of
    `docs/workflow/{architect,designer,pregroomer}.md`, `docs/workflow/product.md`, the budget table of
    `docs/workflow/librarian.md` and `tools/work/tests/test_check_docs.py`. Team: merge `tools/work/coord-audit.py` and
    its test. Reviewers: merge `tools/work/review-pack.py`. Check: `python3 -I -X utf8 tools/work/coord-beat.py
    --selftest` prints `SELFTEST OK`.
20. Copy `tools/kmap/kmap_found.py`, `tools/work/tour.py`, `tokens-since.py` and `tools/work/tests/test_tour.py`;
    `deploy.py --global --force --real-home` brings the pacer's `pacer.py`.
21. An existing project with an empty gate: put its test command into `unit`'s `cmd` in `tools/ci/ci.json` and
   its lint or compile check into `types`' (drop `unit`'s `junit` when the command writes no JUnit file); a
   `bootstrap` row not started yet: replace it by the gate's commands, or remove it once they run. Merge
   `tools/ci/README.md`: a part with no `junit` never goes into `tools/ci/known-reds.json`.
22. Merge the "never write code" and "A refused edit" lines of `docs/workflow/coordinator-core.md` (solo, team), then
   `python3 -I -X utf8 tools/work/roles.py gen` (it appends the core to the coordinator agent). The global
   coordinator's same line comes with `deploy.py --global --force --real-home` (step 7).
23. **The owner profile:** `upgrade --apply` adds `docs/workflow/owner-profile.md` and `tools/work/owner_profile.py`,
    then runs `owner_profile.py sync`. Merge the `instructions` line of `.opencode/opencode.json` and the reply line of
    `AGENTS.md` section 1; `.gitignore` gets `.opencode/owner-profile.md`. Check: `python3 -I -X utf8
    tools/work/owner_profile.py sync` prints `owner profile on` with no `WARN`, or `owner profile off` where the
    machine's global rules hold them.
24. Team: copy `tools/work/tests/kit_tree.py` (new) with any team test you take from the kit: each imports it for its
   tools folder (`kit_tree.WORK`, `tools/work` in a project), so one taken alone fails with
   `ModuleNotFoundError: No module named 'kit_tree'`.
25. Merge `docs/workflow/designer.md` (the web, read-only, for references; `no web` when the model has none) and
    `docs/workflow/product.md` ("For the job": what to read first by the ask's kind). Copy
    `tools/work/tests/test_role_value.py`; reviewers: `tools/work/tests/test_review_pack.py`.
26. Copy `tools/work/lk.py`, `lk_ci.py`, `lk_test.py` and `tools/work/tests/test_lk_paths.py`, with
    `tools/kmap/tests/test_kmap_paths.py` and `tools/vault/tests/test_vault_paths.py`. Team: copy
    `tools/work/guard-debt.py`, `guards_owed.py` and `tools/work/tests/test_guard_paths.py`. Check:
    `python3 -I -m unittest discover -s tools/work/tests -p "test_*_paths.py"`, then the same with
    `-s tools/kmap/tests` and with `-s tools/vault/tests`: each ends `OK`.
27. **Take these together** (`kit-trial-fixes`): merge `tools/work/roles.py`, `roles.json` (the `alt` maps, the
    `build` role, the coordinator's and reviewer's `git_deny`, `word_deny`, `helper_block`), `integrate.py`,
    `tools/work/tests/test_role_registry.py` and `test_integrate_args.py`, then `python3 -I -X utf8 tools/work/roles.py
    gen`. Rewrite each model your docs name as its role (`roles.py show` lists them); merge `coordinator-core.md`'s
    "Never discard uncommitted work" line and `docs/HANDOVER.md` step 7. Copy `.opencode/plugins/git-guard.js`,
    `tools/work/git_argv.mjs` and `tools/work/tests/test_git_argv.py`; merge `roles.json`'s `git_argv`, `spend_as`
    and the reviewer's `shell_rules`, then `roles.py gen`. Reviewer: merge the "undo it" line of
    `docs/workflow/reviewer-brief.md`.
28. **Providers:** `upgrade --apply` adds `tools/work/provider.py` and its test, and (team) `tools/work/ext_lane.py`
    and its test. Merge `tools/work/roles.py` (the `provider` verb), `tools/work/roles.json` (a builder's `models`
    map), `tools/work/digest.py`, `digest_data.py` and their test, `.opencode/commands/digest.md`, the
    `.playwright-mcp/` line of `.gitignore` (OpenCode's Playwright MCP logs, which fail a lane's detector), and the Spawning
    and Telemetry lines of `docs/workflow/tools.md`. `deploy.py --global --force --real-home` brings the pacer's `limits` and its
    `limits.jsx` panel. Check: `python3 -I -X utf8 tools/work/roles.py provider` prints `roles: builders on opencode`
    (nothing switched). A Gemini builder lane runs in fresh conversations of 20 steps, carried by
    `.bt/lane/handoff-<n>.md` (`provider.PROFILES` `compact`; agy has no headless compaction key).
29. Team: copy `tools/work/tests/kit_tree.py` again (in the kit's tree it now sweeps the `kit-team-*` temp copies a
    killed run left, once older than 6 h; in a project it changes nothing). Check:
    `python3 -I -c "import sys; sys.path.insert(0, 'tools/work/tests'); import kit_tree; print(kit_tree.STALE_S)"`
    prints `21600`.
30. Nothing to merge by hand: team's `tools/work/eta.py` changed one comment only. The kit names neither the source
    project nor the owner: the deny snapshot is `scripts/tests/source-denies.json`, `test_deny_parity.py` compares it
    with a checkout named by `VIBECODE_SOURCE`, and `scripts/tests/test_no_source_names.py` fails on any tracked file
    that names either (the repository's own GitHub URLs and the bundled ctxpick plugin's licence holder are kept).
31. Merge `tools/ci/gate_core.py`, `gate_ship.py`, `gate_cache.py`, `gate_history.py`, `shares.py`, `autodeploy.py`,
    `tools/work/integrate.py`, `spawn_check.py`, `reads.py`, the `gate.py` and `ready.py` lines of
    `docs/workflow/tools.md`, and copy `tools/work/tests/test_spaced_paths.py` (new). Team: merge
    `tools/work/ready.py`, `coord-watch.py`, `ready_check.py` and their tests (`test_coord_watch_ready.py`,
    `test_flow_ready.py`). Reviewers: merge `tools/work/review-pack.py`. Check:
    `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_spaced_paths.py` ends `OK`.
32. Nothing to merge by hand: the kit's own `scripts/tests/test_unpushed_messages.py` (not deployed) fails on a commit
    message not pushed yet (`git log @{upstream}..HEAD`, subject and body) that names the source project or the owner,
    by `test_no_source_names.py`'s words and exceptions. Pushed messages are never read; with no git, no checkout or
    no upstream it skips and says why.
33. **Take these together** (`kit-lessons-at-decision`): `upgrade --apply` adds `tools/work/lessons.py`,
    `owner_words.py`, `.opencode/plugins/ctx-guard.js`, `docs/LESSONS.md` (yours from then on: an upgrade never
    opens it) and `tools/work/tests/test_lessons.py`, `test_ctx_guard.py`. Merge `tools/work/role_ctx.py`,
    `role_gate.py`, `roles.py`, `roles.json` (each role's `budget.retire`; a registry you keep as yours:
    `roles.py set <role> budget.retire=<tokens>` per role, else the gate takes 1.4 times `budget.ctx`),
    `audit_prompts.py`, `integrate.py`, `check-docs.py`, their tests (`test_role_gate.py`, `test_role_registry.py`,
    `test_audit_prompts.py`, `test_coord_audit.py`, `test_integrate_args.py`), `AGENTS.md`, `docs/PLANNING.md`,
    `docs/PROMPTS.md` and `docs/workflow/tools.md`, `architect.md`, `product.md`, `owner-profile.md`; then
    `python3 -I -X utf8 tools/work/roles.py gen`. Team: merge `tools/work/coord-watch.py`, `flow.py`,
    `guards_owed.py`, `guard-debt.py` and their tests (`test_coord_watch.py`, `test_flow.py`, `test_guards_owed.py`,
    `test_guard_debt.py`), and `docs/workflow/coordinator.md`, `coordinator-core.md`, `coordinator-more.md`,
    `coordinator-ops.md`, `coordinator-mistakes.md` (its tags) and `integrator-brief.md`. Solo: merge
    `docs/workflow/coordinator-core.md`. Then move each lesson your project wrote into a `docs/workflow/` brief to
    the register (`python3 -I -X utf8 tools/work/lessons.py add "<rule>" --act <act> --guard "<guard>"`) and run
    `lessons.py check`: file or decline each old `LESSON` line and candidate it names. Check:
    `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_lessons.py` ends `OK`.
34. **Then these** (`kit-lessons-at-decision`, part 2): `deploy.py status` and the plan now print a `fix missing
    (CHANGELOG upgrade step <n>): <issue>: <files>` line per fix of steps 33 and 34 your files lack, and `status`,
    `--apply` and a deploy end with this machine's check. `upgrade --apply` adds `tools/work/machine_check.py`,
    `oc_cli.py`, `tools/work/tests/test_machine_check.py`, and a state file the kit added after your deploy that you
    lack (`docs/LESSONS.md` of step 33: an upgrade before this one skipped it). Merge `tools/work/roles.py` (each role
    agent opens with its brief, this project's rules over machine-wide ones and its search roots; `find /` denied;
    a role with an edit allowlist may write `.work/` scratch), `owner_profile.py` (the fallback profile only when no
    rules file a session loads holds the rules: the global `AGENTS.md`, the `instructions` of the global configs, of
    `OPENCODE_CONFIG` and of `OPENCODE_CONFIG_CONTENT`), `friction.py`, `session-audit.py`, `role_data.py`,
    `cache-ttl.py`, `tokens-since.py` and `tools/jobs/jobs.py` (each finds `opencode` through `oc_cli.which()`), their
    tests (`test_role_registry.py`, `test_owner_profile.py`) and `AGENTS.md` ("never guess a path or search from
    `/`"); then `python3 -I -X utf8 tools/work/roles.py gen`. Team: merge `tools/work/coord-beat.py`. Then run
    `python3 -I -X utf8 tools/work/machine_check.py check`: for the rules files it names, ask the owner, and only on
    their yes run the `scope --yes` command its last line prints (each file is copied beside it first; a work tool's
    file is never written). `deploy.py --global` again: the pacer's `oc_cli.py`; the snippet's new `M_ARCH` limit is
    yours to merge. Check: `deploy.py status <folder>` names no `fix missing`, and
    `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_machine_check.py` ends `OK`.
33. All setups: copy `tools/work/gate_coord.py` and `tools/work/coord_denies.py` (new: `role_gate.py` and `roles.py`
    import them, an `ImportError` without), merge `tools/work/role_gate.py`, `roles.py`, `roles.json` (the
    coordinator's `outward_allow`), `tests/test_role_gate.py`, `tests/test_role_registry.py`, the `coord_denies.py`
    and `roles.py gate` lines of `docs/workflow/tools.md` and `docs/workflow/coordinator-core.md`; team also the
    model-id line of `docs/workflow/coordinator-mistakes.md` and the outward line of `coordinator-more.md`; merge
    `docs/PROMPTS.md`, `tools/work/git_argv.mjs`, `.opencode/plugins/git-guard.js`, `tests/test_git_argv.py` and,
    team, `tools/work/flow-templates/` and `tests/test_flow.py`. Then
    `python3 -I -X utf8 tools/work/roles.py gen`; a send your project makes by hand goes into `outward_allow` first, on the owner's yes.
    Check: `roles.py check` prints `the files match the registry`; the global agent: `deploy.py --global --force
    --real-home`.
35. **A worktree removal asks again** (`kit-force-remove`): `upgrade --apply` takes `tools/work/roles.py` (its
    `agent.ask`). Your `tools/work/roles.json` is yours: add to the coordinator's `agent`
    `"ask": ["opencode_worktree_remove"]` and an `"ask_why"`, then `python3 -I -X utf8 tools/work/roles.py gen`.
    Check: `.opencode/agents/coordinator.md` holds `{action: "opencode_worktree_remove", resource: "*", effect: ask}`
    after its `opencode_*` allow, and `deploy.py status <folder>` names no `fix missing`.
36. **A push from a second repository's worktrees:** merge `tools/work/git_argv.mjs`,
    `.opencode/plugins/git-guard.js`, `tools/work/tests/test_git_argv.py` and the coordinator and git-guard lines of
    `docs/workflow/tools.md`. Only if your coordinator pushes there: add `git -C <dir>/* push <remote>` to the
    coordinator's `outward_allow` in `tools/work/roles.json`, then `python3 -I -X utf8 tools/work/roles.py gen`. Check:
    `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_git_argv.py` ends `OK`.
37. **Compaction thresholds from `budget.ctx`:** merge `tools/work/role_ctx.py`, `tokens-since.py`,
    `machine_check.py`, `tests/test_role_ctx.py`, `tests/test_machine_check.py` and the `tokens-since.py` line of
    `docs/workflow/tools.md`; team also `tools/work/coord-watch.py`. Check: `python3 -I -X utf8 -m unittest discover -s tools/work/tests -p <file>`
    ends `OK` for `test_role_ctx.py` and `test_machine_check.py`.
38. **`/catchup`:** copy `.opencode/commands/catchup.md` and `docs/workflow/catchup.md`; merge the `/catchup` line
    of `docs/workflow/tools.md` and the `docs/workflow/catchup.md` budget of `tools/work/check-docs.py`. Check:
    `python3 -I -X utf8 tools/work/check-docs.py` names no `docs/workflow/catchup.md` line.
39. **A search of a known login is refused:** `upgrade --apply` takes `.opencode/plugins/git-guard.js`; one you edited: merge
    `searched`, what stands above it from `const real` on, and its call in the hook. pi: `.pi/extensions/guards.ts` too.
    Merge `tools/work/tests/test_git_argv.py` and `test_pi_extensions.py`. Check: `python3 -I -X utf8 -m unittest discover
    -s tools/work/tests -p test_git_argv.py -k test_a_search_prints_no_login` ends `OK`. Restart OpenCode or pi.

## core v3.1.0.21

The texts that agents work by get new words, in the new kit, `core/`. Only words change, and the lengths at which `kit roles check` warns; no command and no setting of yours.

- **The main point stands first in what you read,** with the details that can be said in quick words; the explanation stands below it. A question opens with one or two key words, then comes the question itself, then what it is about.
- **An order to an agent says what is wanted and what it must cover,** what is known with its place, and what is open. What the coordinator only suspects or would pick stays out, so that the agent looks for itself.
- **No doc is cut to get below a size limit.** The librarian names it, `kit ready` and `kit docs` say so too. Doubles and contradictions still go.
- **`product` weighs a task before it reads its code,** and gives a heavy one to a `pregroomer` at once, which now also makes a fault happen and measures it. The report of `pregroomer` names your messages by their number and does not copy them.
- **`hand` does no work that ends in a verdict** others build on: it says neither what you meant nor whether somebody's work is right.
- **A locked route has milestones,** where the coordinator's text said stations.
- **`reviewer`, `plan-review`, `pregroomer` and `hand` are told** what they are there for.
- **What a report did not look at gets a next step only where it matters:** it could change the result, or it touches data, keys or money.
- **A guess that is marked as one keeps its mark until there is proof,** which then takes its place. The steps around that are gone.
- **`reviewer` no longer asks about a machine that is silent.** Its question on waits that never end stays.
- **`kit roles check` warns from the new length of each role's text:** 14 limits rise by 0.2 to 2.5 %.
- **Restart OpenCode after the update:** a chat that is open keeps the old words.

## core v3.1.0.20

A job may change the size at which chats are shortened, in the new kit, `core/`.

- **Another `input` limit under `models` in `.kit/kit.json` passes the gate of the job that brings it.** Until now `kit roles check` held it against the number that OpenCode had from the main folder, and refused.
  The two are the same only after the merge, so no job could change that size, nor take a change back.
- **In a job's folder the different number is named:** `ROLES ok, but model opus-5.6: input limit 500000, models.json says 571429: ...`. In the main folder it is refused as before.
- **A wrong number shows only after the merge:** run `kit roles check` in the main folder then. The start of a role names it too, and goes on.
- **A model or an effort that OpenCode does not have is refused in both,** as before.

## core v3.1.0.19

A sentence of an agent that you quote in a message is shown as the agent's, in the new kit, `core/`.

- **You answer an agent by copying its sentence in quote marks; other agents took it for your words.** Now it reads `[the agent builder wrote, 2026-01-31 09:05: 'It is done'] no it is not`, wherever
  the kit shows your message or hands it on: `kit words`, `kit find`, `asks.md` and the message to a builder, the plan and its log, the start of a role, your settings.
- **By code, no model:** marked is a quote of three words or more that stands in an earlier message of an agent in that chat. Your messages stay as they are.
- **Not marked:** what you had said before the agent did, what the agent itself only quotes in double quote marks, a sentence that you put into other words, and what comes from a page, a program or another chat.
- **A quote of your message counts** with the mark in it and without.
- **The first `kit find` after the update builds its index anew,** once; that took about half a minute with 800 chats.
- **Pages that were written before** stay as they are.
## core v3.1.0.18

A clear go counts at the first try, in the new kit, `core/`.

- **The last line of a question shows what to send:** ``Waiting for your yes: let `<job>` in``. Until now it showed the bare name, which did not count when it was sent.
- **`let <job> in` counts with a remark below it,** when the job has its review. Not when the line is a quote, and not when the remark says no, puts it off with a word that
  the kit knows, or names a job. A word that it does not know, such as "tomorrow", stops nothing.
- **The same go sent twice counts once,** also with a `\` at its end, and so does the bare name right below that last line. Until now each copy stopped the other.
- **A yes word in a job's name is no yes:** "show me approved-list" let `approved-list` in, right below the question. Nor is the yes in the kit's own last line, when it is quoted with a remark.
- **A row counts as named by its number:** `P12 go`, or `12 go` on a line of its own, for `kit plan word` and the start of a role. In an agent's message a number names nothing.

## core v3.1.0.17

A second test run no longer waits beside a free place, in the new kit, `core/`.

- **The second test run starts as soon as a place is free.** A run that had its place still stood in the line and so counted twice: with
  `gate_slots` at 2, the next one mostly waited until the first had ended. Now a run leaves the line once it has its place. The order stays:
  a run of `main` first, then the urgent one, then who came first. `kit gate status` no longer counts a run that goes on among those that wait.

## core v3.1.0.16

The private copy of the notes keeps a long doc too, in the new kit, `core/`.

- **`kit backup` copies a doc of up to 100 MB,** the most that GitHub takes of one file. Until now a doc that grew over 2 MB dropped out of the copy's newest state. A doc is what stands
  in the project's docs folder, also under another name (`docs_folder`). Its keys are blanked as before.
- **Any other note over 2 MB still stays home** and is named in `.work/kit/backup.log`, where the docs now come first.
- **What it costs:** a doc of 5 MB that changed took about 2 seconds to mask, 5 when it is full of pictures.

## core v3.1.0.14

A test run after a merge skips what was just tested on the same files, on a second machine too, in the new kit, `core/`.

- **A part that passed on another computer is reused,** as one that passed here has been: under 12 hours old, on the same files, with the same settings and gate code. Only
  while that computer says the same name, system, release and processor of itself; one that does not say runs its parts again. A part that was red is never reused.
- **One part can say that it always runs:** `"cache": false` on the part in `.kit/ci.json`. It is for a part that reads more than the files, such as a commit's message or
  mail address. Until now only the reuse of all parts could be switched off.
- **What it costs:** one short question to each other computer in a run. A test that fails only now and then is run less often, so it can show up later.
- **An old `remote` part** (without `host`) runs each time, as before.

## core v3.1.0.13

The guards follow OpenCode 2.6.6 more closely, in the new kit, `core/`.

- **A patch is read by OpenCode's own rules,** in one place for the guard and its log. What a changed file itself says of patches is its text and is not
  taken for a file. A patch that names no file, or has a line that begins as a header and is none, is refused with the right form.
- **The tool `cd` of OpenCode is refused for every agent.** OpenCode has it only with its experimental switch `machines`. The way past is a full path, or
  `workdir` for a shell command. `cd` with `path` null, back to the chat's own folder, passes.
  A chat that used `cd` before this version is still in that folder: let it call `cd` with `path` null once, or begin a new one.
- **The check before an update of OpenCode names each new tool that an agent could call,** also those behind its switches.

## core v3.1.0.11

While the coordinator works, only you and a broken `main` get in, in the new kit, `core/`.

- **What agents say and what the kit's own programs tell waits until the coordinator's turn has ended,** as the results of its agents do since v3.1.0.1. Then each has a turn of
  its own, the oldest first. So does the notice that a job has stopped. A chat that rests is woken at once, as before.
- **Your messages and answers never wait.** Nor does the notice that the tests of `main` are red, which code alone can give: an agent that calls its own news urgent waits too.
- **`Now.md` has a line while something waits:** how many, since when and from whom.
- **What it costs:** news comes later, at the latest when a long turn ends, and each has a turn of its own, where several could share one. The reminder of what you are
  owed, the list of the day too, comes behind the next answer, no longer with your message.
- **To switch it off,** also for the results of agents: a file `.work/one-at-a-time.off` in the hidden folder. It holds from the next message on.

## core v3.1.0.10

The second half of the reworded lines: what the guard, the gate, the engine and the installer say, in the new kit, `core/`.

- **A refusal says who does what it asks for:** the coordinator, the owner in OpenCode's own `build` chat or in a terminal, or whoever started it. Most lines
  that told an agent to install a program, to move or delete a file, or to close a program that it did not start, now tell it to ask first.
- **What is refused and what passes is the same as before.** Only the words changed.
- **Where a change would be thrown away, most lines now name a way that keeps it,** such as `git stash push` in place of `git restore`.
- **After `kit settings back` the restart is named too.** If OpenCode started while the settings could not be read, only the owner can restart it, by
  `opencode service restart`; the lines say so, and that it cuts every agent on this computer. The guide has a way out that works in that state as well.
- **Settings that something wrote over are not saved by mistake:** `kit deploy` tells the agent to ask you whether to keep an uncommitted change of
  `.kit/kit.json`, before it is committed or taken back.
- **Each agent that another one may start says when it is called,** in the list that OpenCode shows to agents. Before, that line held only its name. A role of
  the project's own takes it from its `when` in `.kit/kit.json`, and a kind of a role can have a `when` there now too.
- **You can still go back to an older version:** `kit deploy <project> --from <version>`, run by the project's own copy. The older version does not know the new
  line in the agent files, so the installer takes those files out first and lets it write its own. Take a `when` of a kind out of `.kit/kit.json` before.

## core v3.1.0.9

The texts that agents work by, and most lines that `kit` prints, gone through once more, in the new kit, `core/`.

- **No new job starts without your decision, and silence is no yes.** The agents' texts name what counts: your answer to a question that named the job, its
  number with `go`, a plan you approved, a fault you reported, or a red `main`. Any other order gets one question back first. No agent goes on with its own
  pick after a wait any more. This stands in the texts: `kit` itself still takes `Ask:` and `Waiting:` as a reason to start a role, and
  `kit ask --wait` still goes on with the pick when the time is up.
- **Fewer questions at once:** an agent names in the chat only those that hold up work now. The others stay on the page, `kit ask open`, and `kit` no longer
  tells the coordinator after each command to name them all.
- **A job is closed once it was first handed in.** Its builder still mends what the job broke or left out, and changes what you want otherwise in what it
  brought in. Anything more becomes the next job.
- **Builder and reviewer look for more, by name:** who may use each way in, what runs at the same time, memory and other leaks, settings and flags, untrue
  comments, how the work grows with the data, and calls that would overload a server. The security role looks for leaks and for things at the same time too, and trusts no comment.
- **Good practices and patterns are chosen, not listed:** the architect, the builder and the reviewer take the one that fits best where it makes the work simpler or
  easier to change, never for its own sake.
- **More faults have a line of their own:** a secret key in the code or in what a browser loads, text from outside in a database query or a page, a call with no
  time limit, a recursion too deep for its data, changes saved only in part, and two parts that do not agree on what they pass on.
- **A recommendation comes with its reason** and, where the agent knows one, the strongest point against it. That you want it counts only after these.
- **In docs, notes and lists nothing is written twice,** not even once for agents and once for people.
- **A `fix:` says who does it.** Where it would end a program, delete or move a file, or install something, it now names the owner or the
  coordinator, or says "if you started it".
- **A lesson with no check is no fault any more.** Only what a program can tell for certain, and is worth its upkeep, gets one.
- **The start of a review lists 18 removed tests, not 20,** and names how many more there are: the core values on top of each order grew.
- **The warning limits of the roles' texts** (`brief_tokens`) went up to their new lengths.
- **Not changed here:** what `kit gate`, `kit deploy`, the guard and the engine print.
## core v3.1.0.8

A project in the temp folder keeps to itself, in the new kit, `core/`.

- **A test or a throwaway copy in the temp folder does not reach the OpenCode you work in:** the kit refuses there to ask, start or restart it, in one line that
  says what to do. It does not ask the pacer from there either. A copy whose own home lies in the temp folder too works as before.
- **A project that lies outside the temp folder notices nothing.** One that you keep in the temp folder can start no chats there: move it out.
- **To try a copy there:** `"engine": "fake"` in its `.kit/kit.json`.

## core v3.1.0.7

3.1.0.6 and two things more, in the new kit, `core/`.

- **The coordinator can bring the project's settings back by itself: `kit settings back`.** When something wrote over `.kit/kit.json`, no chat was seen and
  nothing started until the owner typed a command. Now the coordinator brings back the file as the last commit has it, and tells the owner. What stood there
  is kept in `.work/kit/settings/`, also a change that nobody had committed yet. It works for this one file and this one commit, for no other role, and
  every other way to throw away work that is not committed stays refused.
- **While that file is cut off or empty, the coordinator's chats go on by the settings of the last commit.** Every other role stays stopped, as before.
- **Not covered:** a whole file written over the settings of a project whose coordinator runs on a provider that only those settings name. Then ask for
  the command in OpenCode's own `build` chat.
- **Chats that waited for the same used-up limit go on one after the other, also on a busy computer.** When the computer was full, or had stood still for a
  moment, several of them could go at the same time and hit the limit's provider together. Now each keeps its place, as a rule 5 seconds after the one before. The gap can be
  shorter after a quick answer, `kit waits go` lets a chat go at once, and two OpenCode servers on one project can still send at the same moment.

## core v3.1.0.6

3.1.0.5 and one thing more, in the new kit, `core/`.

- **`kit find` and `kit relate` read a doc to its end, however long it is.** Until now a doc over 1 MB was left out of the search, and `kit relate` read none
  of its text. That holds for docs that git tracks and for a `docs_folder` in `.work/`. Any other note in `.work/` over 1 MB still stays out and is named in the
  answer, and `kit relate` still does not read a file of code over 1 MB.
- **The price:** the first search after a long doc changed reads all of it again, about 0.6 seconds for each MB. The first search after the update builds
  the index anew.

## core v3.1.0.5

3.1.0.3 and one thing more, in the new kit, `core/`.

- **A list of what the owner approved or asked for and does not have yet: `kit owe`.** Each thing is a box, with the message it comes from, who has it
  and what proves it. No agent can tick one: a program does when it sees the proof (the wordings stand in the version in use, the job is in and its
  reviewer says where they saw it, the question was answered), or the owner does by typing `box 4 done`.
- **What nobody has any more shows by itself** within 5 minutes: a job was dropped, handed in or merged without it, or its row left the plan. It goes
  on after the owner answered a question with a plan and a price. The coordinator hears of it with its next turn, and no chat is woken.
- **A project can refuse a hand-in that leaves a box behind:** three lines in `.kit/profile.py`, see `core/owed/README.md`.
- **A project can have the coordinator's long answers checked by an agent of its own,** which starts by itself when ten of them wait: with the file
  `.kit/answers-check.md`, the order for that agent. Without the file nothing starts and nothing is counted.
- **Nothing to do after the update,** and nothing changes until the coordinator writes the first box. The look costs no tokens.

## core v3.1.0.3

3.1.0.2 and one thing more, in the new kit, `core/`.

- **The guards load only from the project's own files.** What your own OpenCode settings switch off stays off in the hidden folder, but for two parts
  of OpenCode that the limits of the roles need (`opencode.config.agent`, `opencode.tool.input.repair`). What the settings of the project itself switch
  off by `-<name>` does not stay off there; `kit roles gen` and `kit roles check` name it.
- **A project keeps an add-on off by one line:** `"keep_out": ["prompt-polish"]` in `.kit/kit.json`, then `kit roles gen`. It takes vibecode's own
  add-ons (`news`, `now`, `pacer`, `prompt-polish`) and refuses any other name.

## core v3.1.0.2

3.1.0.1 with the text of every role and the core values written anew, and the code they lean on, in the new kit, `core/`. For the owner in plain
words: [What changed](core/guide/what-changed.md).

- **No mend goes in unread.** `kit mend` is shut, for the reviewer too: a job whose only mistakes are small goes in with them, and they are listed.
- **Small faults beside a job are named, not mended.** The `architect` gathers them in one row that waits for the owner's yes. A red `main`, something
  that just broke and a fault that came in with a merged job are mended at once.
- **What waits for the owner opens on their words alone.** A row with the status `held: the owner's yes` cannot be lifted, dropped or marked done by the
  coordinator's own move, and a plan that was shown is no longer built when they say nothing.
- **`kit send --told` sends unread work only on a clear yes** to a message that names the newest commit by its first 7 letters.
- **The `researcher` writes only in `.work/research/`** with its editing tools, checks its quotes by a program and runs nothing that it fetched. No role
  is started any more for a `Result:` that lies where it may not write.
- **The `helper` gets four lines of the core values and no goal** above its order (`values` in `roles.json`), and says where else to read. Whoever sent it
  searches once more before they build on "not found".
- **The `librarian` runs on Opus,** at about twice the price.
- **`security` looks at the whole first,** and also when a job opens a new way in for foreign text. **`auditor` reads texts and pages** that are no code.
- **An eleventh core value:** what a thing costs to keep counts as much as what it costs to make, never at the price of quality.
- **Longer texts:** each role but the `helper` reads more at its start, the `coordinator` about 2,600 tokens, the `security` role about 2,400, the core
  values counted in. `brief_tokens` went up with them.
- **To go back:** `git revert -m 1 <the merge commit of the update>`. No file of a project is saved in another form.

## core v3.1.0.1

3.1.0 and one thing more, in the new kit, `core/`.

- **While the coordinator works on something, the results of its agents wait.** Each comes in when a turn has ended, one at a time, and gets a turn of
  its own. The owner's messages never wait: they go in at the next step, before all that waits. Until now a result went in between two steps, in
  the middle of the work, or together with the owner's message. The queue is OpenCode's own, so a restart or a stop loses nothing. The plug-in
  that does it: `core/engine/one-at-a-time/`.
- **What it costs:** a result waits until the turn ends, and each has a turn of its own, so there are some more calls to the model.
- **To switch it off:** an empty file `.work/one-at-a-time.off` in the hidden folder. It counts from the next step on, without a restart; without the
  file it is on again.
- **When it cannot ask OpenCode what waits, results come in at once, as before,** and OpenCode's log says why, in a line with `[one-at-a-time]`.
- **Not held:** a result for another role than the coordinator, a message that one agent sends to another, and the kit's own notices. After a step in
  which a guard refused every call, one result can still come into the middle.
- **`update_check.py` tries it too** before an update of OpenCode, and takes about 7 minutes now.

## v3.1.0

For the owner in plain words: [What changed](core/guide/what-changed.md). The entries are about the new kit, `core/`, and the
`vibecode` command. In the older kit only a few texts changed, how its git hook reads a push and how its
tools ask OpenCode.

### New in it

- **The owner's open messages come back whole after a chat was shortened,** as many as fit into 40,000 characters;
  the rest stands in `.work/kit/open-words.md`. v3.0.0 kept 8,000 characters, 400 of each message.
- **A chat that the owner opens on the coordinator, or on another role, holds the goal and the core values from its first message on.** In v3.0.0
  each order had them, and such a chat only once it was shortened.
- **A copy of the notes every 30 minutes** (`kit backup`), into `~/.vibecode-notes/` in the owner's home, on the same disk, with
  known keys blanked. On by default. Off: `kit owner set backup no`. A private repository on top: `kit owner set backup <address>`.
- **No agent opens a pop-up any more** (the tool `question`): one that waits for a click held the whole chat. A question comes as a message.
- **"push it", typed by the owner and nothing else in that message,** lets the coordinator make one plain `git push` of what is
  tested, reviewed and without a key. Where OpenCode does not show what waits in a chat, or who wrote it (`opencode mini`),
  that does not count, and the refusal gives the owner the line to push it themselves.
- **No new job goes in without a review unless the owner says so:** `kit merge --unreviewed` needs the owner's words for that job. Taking
  back one whole merge of the last 50, when it does harm and nothing changed its files since, needs none, unless it brought a test or a rule
  for agents, changed the kit's core with the owner's yes, deleted, moved or emptied a file, or had put one back to what it once was.
- **A change of vibecode's own files in a project waits for the owner's yes,** and `kit status` lists it (`CORE`). A yes counts for the
  jobs that the message right before it named, and only when it is a clear one: "no", "wait" or "yes, but" lets nothing in. Once
  they were asked about a job, `let <job> in`, alone in a message, counts at any time; for a role's model `put the <role> on <model>` does. A role file in `.opencode/mode/`, `modes/` or `agent/` counts as such a change: OpenCode reads it too.
- **Changed: a core value of the project's own no longer wins over one of the kit's.** What stands under `## Core values` in
  `.work/goal.md` adds to them. In v3.0.0 it won where the two clashed, and roles can write that page. The owner's words in the
  chat still win.
- **An open pull request can be told to the coordinator within the hour,** by its number and author: until now it stood unseen until somebody
  typed `kit pulls`. Off until the owner says so (`kit pulls hourly on`): then their own `gh`, where it is signed in, asks GitHub once an hour for the open
  ones of `origin`. Nothing is taken by it.
  When GitHub stops to answer for a day, that is said once.
- **The role `security`,** called for a changed guard, by a release and by `/audit security`. `Now.md` says when the guards were not
  tried yet on this OpenCode.
- **`kit restart`:** on the owner's word OpenCode is restarted from outside, and everybody goes on where they stood.
- **A question to the owner says what each answer does** and what waits for it. Five questions tell an agent what waits for a
  yes, what goes on after an hour and what it just does.
- **The first box of the README** puts the `vibecode` command in place, and with it the new kit. Until now it led to the older one.
- **A clear wish that one builder can do** skips the long planning.
- **An agent without a sign of life is told to the coordinator after 12 minutes,** not only shown on the page after 70.
- **What still stands is told to the coordinator again every two hours,** stopped jobs with it, all in one message, until it is over or
  marked: `kit watch quiet <key> --until <date> --why "<reason>"`. Not what the owner stopped. v3.0.0 told each once, so it could stand unseen.
- **A problem of the kit itself comes again every two hours too:** a rule that broke, the page that is not made, the copy of the notes that comes to nothing.
- **A start of the owner's app that failed after a merge is told to the coordinator,** with why, and again every two hours. v3.0.0 told nobody.
- **A password in what your app, a deploy or a test prints no longer goes on into a chat** with the last line of its log: `kit app status`, a test run, a
  walk, a ship and the messages show `<masked>` for what looks like one. The log files themselves stay as they are.
- **An open edit in `.vibecode`, where the docs lie, is told as one in the project's folder is.** v3.0.0 looked at the project's folder alone.
- **A model that is gone no longer stops a role:** the nearest older one of the same provider stands in, never a stronger
  one, and the chat says so. At a subscription it may count up to 25 % more.
- **The add-ons `/todo`, `/pacer` and `/polish` work in a project's chats.** New is `now`, the pop-up `/whatsup`:
  `vibecode addons install now`.
- **`vibecode` opens the coordinator's last chat;** `vibecode --new` begins a new one.

### Guards

- **Keys typed into OpenCode's own sign-in, keys in its settings and renewed logins** are hidden from a chat by their value.
- **Of a plug-in that the owner's settings name by a web address, only the host is shown.** v3.0.0 printed the address when it came into a
  project, and a key in its path could stand in the chat.
- **The ways to fetch a program and run it in one step are closed to agents:** `npx <tool>`, `npm exec`, `bunx`, `uvx`, `pipx run`,
  `uv tool run`, `uv run --with`, `dlx` and `create` of `npm`, `pnpm`, `yarn` and `bun`, and their like of `deno`, `go` and `dotnet`.
  An installed one runs with `npx --no <tool>`, and so do the project's own commands (`npm run`, `uv run`). So no agent begins a
  project with `npm create` any more; the owner's own chat may.
- **No agent writes what starts by itself:** a start-up entry, a scheduled task, a shell profile.
- **On Windows a path written as `/c/...` is read as `C:/...` by each guard,** in a command, in a file tool and as the folder of a shell call.
  In v3.0.0 an agent could commit on `main` that way, write over a guard's own file and print a `.env`, for OpenCode takes such a path
  in every shell. In Git Bash a commit or merge in any other folder that begins with `/` is refused. On every system the plain forms of
  the same way past by `env -C <folder> git ...`, `CDPATH` and bash's `$'...'` are closed.
- **A project's own settings run nothing unasked:** where its `opencode.json` sets more than a few harmless things, `vibecode`
  shows them and asks once before it opens the project.
- **The timer starts none of the kit's own files that a pull changed,** and the next message says which.
- **One machine that the owner names** (`kit owner yes live.<machine>`): there the coordinator may set things up.
- **Where vibecode itself is built, a reviewer mends nothing small by itself any more** in its code or in a text that agents work by: that
  goes back to the builder, for nobody would read it. In other projects this holds only for a job on `.vibecode` itself.
- **A project may hold back private mail addresses in a push** (`"mails": "noreply"`). Off until set.
- **Where the owner gets a line to push finished work by hand,** it says first in which files a password or key may stand.
- **`kit gate ship`, and publishing by itself, stop** at a file such as `prod.env` or a key in a line, as `kit send` and "push it" do; one that
  holds no secret the owner pushes by hand. A new or changed `.env.example` stops a publish too: when its values are made up, the owner
  pushes it by hand, and the same `kit gate ship` once more does the rest, such as the deploy.

### Mended

- **A project's own timed job, such as a backup, is no longer called carried over at the move from the older kit.** v3.0.0 had it written into
  `.kit/jobs.json`, which nothing runs, so it stopped without a word. The look names it now under what you lose, with its times and its
  script, and you are asked whether it gets a timer of its own. Moved with v3.0.0? Look for that file: [UPDATE.md](UPDATE.md), at the top.
- **The vault shows what a preview runs.** Its table "Merged + preview" held only what is on `main`: it looked for the jobs under names that
  the kit's preview does not write.
- **A chore that agents do by hand again and again is told by itself again.** The older kit did that once a day; v3.0.0 showed it only to who typed
  `kit habits routines`. Your coordinator hears of the three dearest now, each once until it happens twice as often.
- **A case taken out of a test's table, or a check out of a test that keeps its name, is named in the job's report again.** The older kit refused
  a job that did not say so, v3.0.0 showed it to the reviewer alone. After the merge your coordinator tells you which, and why.
- **Git hooks stay out of a folder that several projects share.** v3.0.0 wrote its own there, and git then refused merges on
  `main` in all of them. They are taken out at the next start in a project that has v3.1.0.
- **A job that changes `.vibecode/tools/kit` can be merged:** 14 of the kit's own tests were always red there.
- **A slow OpenCode is left alone.** v3.0.0 asked through `opencode api`, which ends a server that gives no answer for about 6 seconds and
  starts another: every chat and command at work was cut. The kit asks the server itself now, and `vibecode addons` and the older kit's
  tools name its address.
- **The clock runs with Git's bash as the shell in OpenCode's settings too.** Its line was an error there every 5 minutes, so no work
  went on by itself and nobody was told why. With `cmd` there it still does not run. The next update writes the line anew. The one of
  `vibecode addons install metrics` had the same fault: type that once more.
- **`vibecode light --grow` tells the new coordinator of the card.** It ended with an error at that last step, and left two files uncommitted.
- **The guards hold OpenCode up far less:** at each edit and at some git commands all of it waited until git had answered them.
- **A test file of the kit started by hand inside a project** (`selftest.py <file>`, or python on the file) no longer puts the tests' made-up
  settings over the project's `.kit/kit.json`: by `selftest.py` it runs in a copy, and another start that would write into the project is
  refused with the line to use. `kit selftest` started from a git hook no longer commits its copy into the owner's repository.
- **The end of a job loses no commit without a word.** A commit that its builder had taken back, or had made beside the work, went with the
  job's folder: it is kept now, and the coordinator is told. What is kept of a job lies in `.work/kit/kept/`, where no agent may delete; what
  v3.0.0 kept in `.work/<job>/` moves there at the next `kit drop`. `kit drop --dead` goes on past a folder that git cannot read.
- **No agent is told any more to save a rule after a mistake,** and none gets old lessons at its start. The record stays.
- **No agent deletes in the vault** (`.work/vault/`): the owner's notes and their history lie there. v3.0.0 let each role do it.
- **With two coordinator chats open, news and questions go to the one the owner wrote to last,** and `vibecode` opens that one. In v3.0.0
  they went to the chat that moved last, so an old one that moved once got all that followed. Does the other one still have work running,
  both chats are told once, and `Now.md` says under "Waits on you" which one gets the news. An old chat that only stands open is no conflict.
- **What the owner is told to try can be pasted into any terminal:** `kit ready` refuses a command with a relative path that names no folder
  in full. The older kit did so too; v3.0.0 let it through.
- **The number:** `kit status` and `kit deploy` say the release's. v3.0.0 said 0.1.0.

### To take it

- **The license changes with this version:** from MIT to PolyForm Shield 1.0.0 with one more permission. Using it stays free, also at
  work, and so does changing your copy. New: nobody may offer a product that competes with vibecode.md, made out of it or with it, not
  even for free. Releases that were published with the MIT License stay under it, version 3.0.0 among them, so who does not want this
  stays on v3.0.0. The terms: [LICENSE](LICENSE).
- **By the owner's sentence "upgrade vibecode"** ([UPDATE.md](UPDATE.md)), from the older kit and from v3.0.0. From v3.0.0 it is one job, tested and
  merged like any other. How long its tests may take stands at the [top](#changelog).
- **The next `vibecode` in the project may ask once in the terminal** whether the owner set it up there themselves. Where the
  project's `opencode.json` sets more than a few harmless things, no chat of the kit starts before that.
- **A project's own role called `security`** needs another name first, in `.kit/kit.json` and as `.kit/briefs/<name>.md`. Else the update stops and
  says so.
- **v3.0.0's own code writes the report of that job.** The reviewer may ask for more in it than stands there. Nobody else has
  the job in hand, so the coordinator is told after some minutes and mends the report.

### Known

All of them: [Known faults](core/guide/known-faults.md). For who works on the kit or wants to know what the guards do not hold:

- **A script gets past the guards:** it can commit on `main`, send a file away, write over a settings file, or post into a chat
  in the form of what the owner types. As in v3.0.0.
- **A commit behind `cd` into a pattern** (`cd ../lan*`) passes the guard of `main` unread. As in v3.0.0.
- **The yes to a change of vibecode's own files** leans on the reviewer, who says whether the change is one. In a project it counts
  for the file, not for its very text. A line in a project's own `AGENTS.md` or `goal.md` is not held by it, nor where vibecode is
  built the texts outside `core/`. After a yes the merge stops at whatever the
  owner wrote later and shows it; whether that is a "no", the coordinator reads, not code. A "no" in other words beside an "ok" or a "yes"
  ("ok, that is a mess") still counts as a yes when an agent quotes it as one. So does a yes to one number of several ("yes to 1"), for each
  job that this question named. The kit prints the whole message.
- **What a job took out can come back unread** when that job is taken back as harm. The kit sees it only where the file stood again just as it
  did before that line came, not where the line was there from the start, was moved in from another file, or
  other lines had changed too. A rule file for agents and a job
  with the owner's yes to a change of the core always wait. The coordinator is told to tell the owner.
- **Not every "the owner said yes" between agents is checked.** A command that wants the owner's words looks them up in their chats; what
  one agent writes to another is not looked up, and the other may believe it.
- **A project whose files of vibecode were changed cannot take an update yet,** also where the change went in by a job and the owner's yes:
  `kit deploy` refuses with `changed by hand`. Take the change back first.
- **`kit pull` is only for `ship` on `request`.** On the default, `hand`, it refuses to run and names `git pull --ff-only`, which does not
  look whether a commit touches `.vibecode`.
- **An agent may offer a way that the project had ruled out.** The question does not always say so.
- **A plain `build` chat of OpenCode** can wait in OpenCode's own window for a permission. The kit does not see that.
- **Ways to fetch a program that stay open:** a download that goes into a shell (`curl .. | sh`), fetching first and running in a second
  step, installing (`npm install -g`, `pip install`, `cargo install`, `winget`, `brew`), `docker run`, `nix run`, and a script that does it.
- **A guard's file in `.opencode/plugins/` that is broken by hand** leaves that guard out after the next start of OpenCode.
  `kit status` says so, no chat does. As in v3.0.0.
- **One login of over 400 letters,** printed in pieces of 12 to 28 letters, shows more of itself than in v3.0.0.
- **With the add-on `/polish` on,** what the owner types in a project's chat goes to its small cloud model first, where the chat
  runs on a provider that the add-on names. v3.0.0 kept it out of a project's chats.
- **With the add-on `/pacer` installed,** the plan's usage is read every 5 minutes, also while pacing is off.
- **A question of the owner that was answered in the chat** can stay among their open messages until two agents say it is done.
- **How fast it is and what a job costs** was not measured against v3.0.0.

## v3.0.0

**The new kit, `core/`, is the one to take.** For the owner in plain words: [What changed](core/guide/what-changed.md).

- **A project of the older kit moves by one sentence to its coordinator, "upgrade vibecode"** ([UPDATE.md](UPDATE.md),
  [move.md](core/guide/move.md)): it looks, asks one question, puts the new kit in and cleans up in one commit.
- **The kit lies in one hidden folder, `.vibecode`,** with a git of its own; the project's git passes over it. Plans and
  lessons lie there too, on this one disk: a copy of them in the home folder came with v3.1.0.
- **Plain code starts, tests, reviews and lands the jobs,** reminds an agent that stopped too early, and ends a job that
  stands still. `Now.md` shows how things stand.
- **A key that a command prints is hidden** (`core/guard/key-wall.js`), when the kit knows it or it looks like one. One
  typed in by hand or a renewed login could still show; both are hidden since v3.1.0. The read tool and a search open
  no known login file; a script still can.
- **A hidden folder that came with somebody else's project** opens only after the owner's yes at the keyboard.
- **The kit's git hooks read paths their own way:** each commit of docs that the kit made itself in the hidden folder was
  refused, and with `GIT_ICASE_PATHSPECS` set code in `DOCS/` passed as docs.
- **Missing for now:** `/ask`, `/digest`, `/catchup`, tests at night, a brake on macOS when memory runs out.

## v3.0.0-beta.38

- **One sentence updates a project** (`UPDATE.md`): the project's coordinator reads that page and does all of it, on a
  branch; the owner only restarts OpenCode.
- **The kit's new registry entries come in by a script** (`skills/vibecode/scripts/new_entries.py`): an upgrade never
  writes `tools/work/roles.json`, and without its new entries the git guard held less and 317 of the project's kit tests
  were red. It adds what is missing; a value, an allow or a deny that differs is printed, never changed.
- **A saved copy is never written over:** an agent file you edited goes to `.work/kit-upgrade/<version>/old/`, and the
  next one to `old-2/`. Until now a second upgrade under the same version number replaced the first copy.

## v3.0.0-beta.37

The first three entries under "Everything new since v2.3.0". Its version file still said `3.0.0-beta.36`.

## v3.0.0-beta.36

What changed in `core/`:

- `kit move` takes the older kit out of a project and puts this one in, with a look first, and one line brings the
  older one back.
- The example keys in the tests of `kit find` are put together at run time, so that a scanner takes none for a real
  one.
- A guide in plain words, in `docs/guide/`: what the kit does, how a wish becomes merged work, its parts, and how to
  start.

## v3.0.0-beta.35

The new core, `core/`, comes with the kit; what changed stands under "Everything new since v2.3.0".

## v3.0.0-beta.34

The kit's version (`skills/vibecode/VERSION`) from this beta on; what changed stands under "Everything new since v2.3.0".

## v3.0.0-beta.32

The kit's version (`skills/vibecode/VERSION`) since this beta: the v3 betas' entries stand under "Everything new
since v2.3.0". Only the major decides `vibecode`'s stop, so the number need not follow each beta.

## v2.3.0

Tagged v2.3.0 on 2026-12-09. Synced with the source project's workflow of 2026-12-08 to 2026-12-09.

### New

- **Every role is a coloured agent with its command.** `roles.json` gives each role a `color` (`#rrggbb`;
  `roles.py set <role> color=#rrggbb` writes it and regenerates); the coordinator is ochre (`#9d7634`) and the primary agent in every
  setup. A subagent role's command runs as its own child session (`agent:` and `subtask: true`).
- **The coordinator ships in every setup, solo included.** Solo gets a short `docs/workflow/coordinator.md` and
  `coordinator-core.md`: it routes your words to the roles and builds nothing; there is no builder agent in solo.
- **A designer role** (`docs/workflow/designer.md`, agent and `/designer`): look specs and reviews, never code.
- **The spawn gate.** `.opencode/plugins/spawn-gate.js` runs `roles.py gate` (`tools/work/role_gate.py`) before
  each subagent call and refuses a `general` spawn, a role that is off, or one the caller may not start; its log is
  `.work/telemetry/spawn-gate.log` (`roles.py gate --stats`: 7 days).
- **`lk grep` and `lk why`.** `lk.py grep <text> <paths>` builds `git grep`'s argv as a list; `lk.py why` shows a
  saved pytest run's reds. The lookup rules now read: `map.py --find`, `lk look`, `lk grep`, a line range.
- **The vault keeps your edits.** `tools/vault/vault_git.py` gives the vault its own local git: your edits are
  committed before each build and the build after, so an Obsidian overwrite can be discarded. `vault_yaml.py`
  merges `*.base` files by meaning: a key both sides changed is a conflict named in the alert.
- **Team: `flow.py broadcast`** sends one prompt to each live lane when how lanes gate, wait or lock changes
  (`flow-templates/broadcast.md`).
- **Team: the routine miner and the alive alarm.** `tools/work/mine.py` ranks the shell routines you type by hand;
  `.opencode/plugins/alive-alarm.js` (`tools/work/alive.mjs`) shows its nag and the alerts of the systems an
  optional `tools/work/critical.json` names.
- **Writing rules** (`docs/workflow/writing.md`, 4 KB, pointed at from `AGENTS.md`): write it final the first
  time, no open deferral (a thing not done gets a row id, or a trigger and an owner), and the reply shapes.
- **An opt-in reply style** for your global `AGENTS.md`: `opencode-global/reply-style.md` (its README section;
  it is copied only where no `AGENTS.md` exists).
- **A coordinator in every folder:** `deploy.py --global` copies `opencode-global/agents/coordinator.md` to your
  OpenCode config's `agents/`. It reads a project's `AGENTS.md` and coordinator brief when there are some, else works
  as a plain coordinator; a project's own `.opencode/agents/coordinator.md` replaces it. `default_agent` is not set.
- **Install commands** in `README.md`, ready to paste, for both desktop systems.
- **Lessons folded** into the lane, coordinator and reviewer briefs: restore and mutant checks, typographic
  characters checked by bytes, git in tests, the spawn prompt, estimates from measurements, and a reviewer table
  of the probes that caught real bugs.

### Changed or broken

- The helper rule is a count: before a 3rd file you will not edit, or one over 300 lines, hand the read to `helper`.
- With the spawn gate deployed, a fresh `general` subagent call is refused in the project, OpenCode's own `build`
  agent's included: spawn a role's agent by name (a big read: `helper`). To turn the gate off, delete
  `.opencode/plugins/spawn-gate.js` and restart OpenCode.
- Every open deferral in the skill's docs got a row id, or a trigger and an owner.
- The lane brief and `HANDOVER.md` no longer tell a builder to `git mv` its spec to `done/`: `integrate.py` moves it
  at the merge, and a spec moved on the branch broke the backlog's link to it before review. A test in
  `test_integrate_args.py` fails if any doc tells a lane to move it again.

### Upgrade a project deployed with v2.2.0

1. Deploy this version into an empty folder with the project's answers file (as for v1.0.0, step 1 below).
2. Copy `tools/work/role_gate.py`, `lk_args.py`, `lk_why.py`, `tools/vault/vault_git.py`, `vault_yaml.py`
   and `.opencode/plugins/spawn-gate.js`; merge `roles.py`, `roles.json`, `lk.py`, `vault_merge.py`, `vaultify.py`,
   `check-docs.py` and the tests `test_role_registry.py`, `test_lk.py`, `test_vault_merge.py`.
3. Team and fleet: copy `mine.py` with `test_mine.py`, `alive.mjs`, `flow-templates/broadcast.md` and
   `.opencode/plugins/alive-alarm.js`; merge `flow.py` and `test_flow.py`.
4. Copy `docs/workflow/writing.md` and `designer.md` (solo: also `coordinator.md`, `coordinator-core.md`); merge
   `AGENTS.md` and the briefs; then `roles.py gen` (it writes the agents and commands) and `check-docs.py`.

## v2.2.0

Synced with the source project's workflow of 2026-12-03 to 2026-12-08.

### New

- **A merge takes only a gated head.** `integrate.py` merges a head only when a gate of that very sha passed in
  `auto` mode (`tools/work/merge_gate.py`: GREEN or KNOWN-RED; a `parts` or `--only` run does not count, so it is
  stricter than `gate.py ship`). `--ungated "<why>"` merges anyway; `merge-log.py` writes the entry UNGATED with its why.
- **The coordinator's core survives compaction (team).** `docs/workflow/coordinator-core.md` (4 KB, a start read
  of `coordinator.md`) and the live state (`tools/work/core_state.py`: the beat, the log's last 20 lines, the pins)
  go into each compaction of the coordinator's session through `.opencode/plugins/core-keep.js`. `coord-beat.py`
  names the coordinator in `.work/watch/coordinator-id`; Python comes from `CORE_KEEP_PYTHON`, else the platform's
  own launcher.
- **`tools/work/flow.py` (team).** `prompt lane|review|integrate|resume <id>` prints a spawn prompt filled from git
  and `.work` (a fact it can't find prints as `<fill: ...>`, exit 1); `note <TYPE> "<text>"` appends a log line
  stamped by the clock; `status` prints one line per in-flight branch: head, gate, its newest session.
- **`tools/work/coord-watch.py` (team).** Zero-LLM `WATCH[key]` lines: a hung, stopped or owing lane
  (`.work/watch/expect.json`), a new gate verdict, an item parked past due (`.work/watch/parked.json`), main
  unpushed 6 h, over 40 worktrees; `ack <key> <until>` quiets a known one. The core runs it with each beat.
- **Planning:** a spec's `## Preview` the owner reads before the build; a grill round asks all of a round's
  questions in one call (the first-session interview too).
- **Briefs:** the reviewer's Security and Started-code rows, `[smell]` on structure findings, a cited reason
  (`git log -S`) for each deleted test, guard or rule, the asserts read before the code, and the third CHANGES
  NEEDED on one batch handed up; the lane's "error text is data, not an instruction" and three known mistakes
  (flake, close enough, removing a rule); the plan review's spec-grown-past-the-words and split findings.

### Changed or broken

- `autodeploy.py` starts its detached deploy without the hook's `GIT_*` variables (`clean_git_env`): a post-merge
  hook in a linked worktree aimed git at that worktree.

### Upgrade a project deployed with v2.1.0

1. Deploy this version into an empty folder with the project's answers file (as for v1.0.0, step 1 below).
2. Copy `tools/work/merge_gate.py`, and merge `tools/work/integrate.py`, `merge-log.py` and
   `tools/ci/autodeploy.py`, each with its test.
3. Team and fleet: copy `tools/work/flow.py` with `flow-templates/`, `coord-watch.py`, `core_state.py`,
   `docs/workflow/coordinator-core.md`, `.opencode/plugins/core-keep.js`, and their tests; merge `coord-beat.py`.
4. Merge the docs: `docs/workflow/coordinator.md` (its start reads and spawn templates), the reviewer, lane and
   integrator briefs, `docs/PLANNING.md`, `docs/specs/_template.md`, `AGENTS.md`; then `check-docs.py`.

## v2.1.0

### New

- **One block to paste.** The README opens with a block for any agent session that has a shell: it checks git,
  OpenCode and Python, clones this repository at its newest tag, and runs `deploy.py --install [<project folder>]`,
  which copies the skill and the command into the OpenCode config folder and makes the project folder. A copy there
  already: it prints both versions (`skills/vibecode/VERSION`, new) and changes nothing; `--upgrade` replaces it.
- **Three setups to pick from.** `/vibecode` asks three plain questions (how use is paid, how much a week, another
  machine), then shows a recommended setup, a cheaper one and one with more checks or hands from
  `skills/vibecode/setups.json`, each with a rough $ a week from `scripts/advise.py`. The pick's roles' modes and
  weekly caps go into the deployed `tools/work/roles.json` (answers key `SETUP`).
- **A first-run tour.** A fresh deploy (no `docs/BACKLOG.md`, no `.work/coordinator-log.md`) writes `.work/first-run.md`:
  5 steps (team, fleet) or 4 (solo), each due at a moment (the first start, the first plan, batch, merge, feedback).
  The coordinator's or the builder's start runs `python3 -I tools/work/tour.py` and ends its reply with the step due
  (at most 700 B, role lines from `roles.json`); `tour.py done` marks it, `tour.py skip` deletes the note, and
  it expires after 10 starts or 14 days. The last step names the diagrams, `roles.py show`, the compaction settings
  and `deploy.py --global`. `check-docs.py` caps the start-read lines naming `tour.py` at 160 B.

- **Two coordinator checks from Hermes Agent's delegation.** `roles.py may` also exits 1, with a `fix:` line naming
  the worktree on `main`, when the role's `.opencode/agents/<role>.md` is missing in this tree or the tree's
  coordinator kit differs from `main`'s (`lk.py`'s `MAIN`; `tools/work/spawn_check.py`): never a fallback to `general`.
  `tools/work/reply.py check builder|reviewer --id <id> -` (team) turns a child's reply into one JSON line, or one
  `REPLY REFUSED:` line the coordinator pastes back as its one correction turn; it refuses only a broken shape, sha
  or id, and lists more lines than the brief allows under `warn`. Each has a unittest;
  `coordinator.md` and `coordinator-mistakes.md` name them.
- **Four coordinator tools from the source project.** `tools/work/keepwarm.py` names the idle sessions to ping
  before their prompt cache expires (`--provider`, default anthropic); `tools/work/reads.py` prints the KB each
  session read, by kind (code, docs, start reads, search, shell, helper), from `opencode.db`;
  `tools/work/guard-debt.py` (team) lists the `## Rules` of `.work/coordinator-now.md` whose guard is not code yet
  and `--check` fails when the logged debt rose; `order.py reserve <name> --by <who>` takes a row name once across
  parallel worktrees (`row_ledger.py`, a locked ledger in `.work/watch/row-numbers.md`) and `order.py check` is red
  on a row with no ledger line or a name with two numbers. Each has a unittest; `coordinator-more.md` names them.
- **`tools/work/lk.py`: look, tail, samediff.** `look <pattern|name>` prints `git grep` hits grouped by file under
  their declarations (`map.py`'s outline), capped at 40 lines and 4 KB with what it left out; `tail <file>` the last
  numbered lines (`--grep` to filter); `samediff <tested> <new>` exits 0 when a branch that merged main still holds
  byte for byte the diff that was tested. Stdlib only; `lane-more.md` section 1 names it.
- **`/vibecode lite`: one hidden card, no docs.** For any folder, new or with code (offered first where code is):
  `deploy.py --lite` writes `.opencode/skills/this-project/SKILL.md` and nothing else; OpenCode lists its description
  (at most 157 B, under 100 tokens a request) and loads it on use. `--lite-check` prints its sizes against the caps
  (description 157 B, card 4 KB, its folder 20 KB); `--lite-detach` removes it. A full deploy over a card takes its
  project and idea (not asked again), keeps it, and names its path in the product lead's prompt (the kit's roles deny
  the skill tool). A full deploy now prints a ⚠️ line where the project's own `AGENTS.md` keeps the kit's rules out,
  or where the kit's `AGENTS.md` makes OpenCode stop reading the project's `CLAUDE.md`. Upgrade: merge
  `scripts/deploy.py`, `SKILL.md`, `templates/lite/` and `templates/always/docs/PROMPTS.md`'s product lead line.
- **`cost.py`: what the sessions cost, per role, in at most 15 lines.** Sessions, median steps, cached read per
  session and per step, cache write, output and list $, then per role the `helper` calls that ran and those refused
  (with the first refusal's words); `--role <r>` lists that role's sessions, heaviest first. Reads the opencode
  database read-only, this project's sessions only. Upgrade: copy `always/tools/work/cost.py` and its test.
- **Coordinator audit, two more checks** (team): `coord-audit.py` now flags lanes started from a spec or row that never query the knowledge map (`lanes querying kmap`, seed: at least half), and tracked changes in the worktree that has `main` out (`main tree dirty`; a git error trips, never reads as clean). Children now count by their root session's folder too, so lanes spawned in the home folder are no longer missed. Upgrade: merge `team/tools/work/coord-audit.py` and its test; `docs/workflow/telemetry.md` section 5.

### Changed or broken

- **The coordinator starts first in a team project.** `/vibecode` ends with "Open a new session in `<folder>` and
  type `/coordinator`" (solo: `/product`); `docs/PROMPTS.md` lists the coordinator first, and with no backlog row it
  sends you to `/product`. The reply is at most 12 lines: the sessions' table and prompts stay in `docs/PROMPTS.md`.
- **The interview's Scale, Reviewers and Tests questions are gone:** the setup fills them. An answers file without
  `SETUP` deploys as before.

- **A second `gate.py run` of one commit no longer wipes a live gate.** It deleted the run's folder and wrote its
  own `gate.pid` over the first's, so the live gate's logs went and `coord-beat` lost it. Now `run` takes the mark
  exclusively once its plan is made; while the mark's gate lives it prints `GATE <sha8> RUNNING - ...` and exits 4,
  nothing made, wiped or written; a dead gate's mark is taken over. Upgrade: merge `always/tools/ci/gate.py` and its
  test.
- **The helper's allow rules hold a `*` only last.** An allowed word is `<w> *` and `<w>`, a git read `git <v> *`
  and `git <v>`; a deny keeps its four forms. Refused now: a program before an allowed word (`hostname rg`,
  `t''ouch x ls`, `t\ouch x cat`, `nice 'touch' x ls`) and any verb behind `git -C <path>` (`git -C . tag log` made
  a tag before). A git read in another folder is `cd <folder>; git log -5`: `cd` joins the helper's words, and a
  `{` after `cd` is refused. Measured live on PowerShell 7 and zsh (opencode 2.4.1). Upgrade: merge
  `always/tools/work/roles.py` and `roles.json` (`allowlist`, the helper's `shell_allow` and body), then
  `python3 -I -X utf8 tools/work/roles.py gen`.
- **`roles.py gen` and `check` in the kit use its `dot-opencode/`.** A run in a templates folder wrote a stray
  `.opencode/` beside the tracked one; now the folder is `dot-opencode/` wherever one is, else `.opencode/`. A
  deployed project changes nothing. Upgrade: merge `always/tools/work/roles.py`.
- **Windows, macOS and Linux run the same commands.** Every tool is Python, started as `python3` (floor 3.10: a
  tool under it exits 2 with one line). Gone: `tools/work/lock.ps1` and `lock.sh` (now `tools/ci/lock.py`, lock file
  `.work/<name>.lock`), `tools/work/new-lane.ps1` (now `tools/work/lane.py new|remove`), and
  `tools/work/remote-run.ps1` (now `tools/work/remote-run.py`). The far side of a remote run needs only `bash`,
  `git` and `python3`; its old copy of `lock.sh` goes.
- **A locked hand run stops at the first failed command.** `lock.py` takes argument lists, not a shell string:
  `lock.py e2e <id> -- <stack up> --then <runner> <files>` runs the files only if the stack came up, and exits with
  the failed command's code (the old scripts ran a whole line, so the files ran after a failed stack too). The
  machine's defaults for a locked run move from `tools/work/lock-env.*` (a sourced script) to `.work/lock-env.json`
  (names and values). A caller that holds the lock says so by `CI_LOCK_HELD=<name>` alone (`HELD=1` and `-Held` went).
- The role registry's launchers are `python3`, `python3 -I`, `python3 -X utf8`, `python3 -I -X utf8`: a role on
  the allowlist (the helper) is refused a bare `python`.
- The briefs no longer pass `--session $env:OPENCODE_SESSION_ID` (`kmap.py` reads the variable itself), and
  `AGENTS.md` lists its PowerShell traps under that name.
- Every `opencode` call finds the CLI by `shutil.which` (`opencode.cmd` on Windows), with no shell.
- **macOS is proven by a run** (OpenCode 2.4.1, zsh 5.9 and bash 3.2): `/vibecode` deploys, the suites pass, and
  the helper's permissions were measured live (`roles.json` `shell_measured_mac`). From those runs:
  - The helper is refused a write tool, a shell or a launcher in front of an allowed word (`touch x ls`,
    `zsh -c '...' cat`, `osascript`, `open`, `tee`, `mkdir`, `command`, and kin): `allowlist.interpreters` grew. A
    search for one of those words (`open`, `find`, `install`) goes to the grep tool. Still open: such a name quoted,
    escaped, by path or by expansion (`'touch' x ls`).
  - `AGENTS.md`'s budget is 11 KB (a fresh deploy's is tested per scale), and it lists the zsh and bash traps met.
  - Every printed `git init` is `git init -b main` (a macOS git made `master`; `lane.py` wants `main`).
  - `remote-run.py` exits 1 with one line when the second machine gives no answer in 120 s (was a traceback).

### Upgrade a project deployed with v2.0.0

1. Deploy this version into an empty folder with the project's answers file (as for v1.0.0, step 1 below).
2. Copy over `tools/ci/lock.py`, `tools/work/lane.py` (team) and `tools/work/remote-run.py` (remote), each with
   its test; then delete `tools/work/lock.ps1`, `tools/work/lock.sh`, `tools/work/new-lane.ps1`,
   `tools/work/remote-run.ps1`, and on the second machine the copied `lock.sh`. A `tools/work/lock-env.*` of
   yours becomes `.work/lock-env.json` (`{"NAME": "value"}`) on each machine; a hand-written locked command becomes
   `-- <command> --then <command>`.
3. Merge `tools/work/roles.json` (its `allowlist.launchers`, `allowlist.interpreters` and `protect.shell`), then run
   `python3 -I -X utf8 tools/work/roles.py gen` and `roles.py check`.
4. In the docs you merge by hand, change each printed `python -I`, `python -X`, `python -m` and `python tools/`
   to `python3`: `AGENTS.md`, `docs/HANDOVER.md`, `docs/MACHINES.md` (its step that copied `lock.sh` goes),
   `docs/workflow/*` (the lane and reviewer briefs also drop `--session $env:OPENCODE_SESSION_ID`), and the
   READMEs under `tools/`. `git grep -n -E "python (-[IXm]|tools/)"` lists what is left.
5. Merge the tools whose code changed: `tools/ci/gate.py`, `tools/ci/autodeploy.py`, `tools/work/role_data.py`,
   `tools/work/role-telemetry.py`, `tools/work/coord-beat.py` (team), and the version guard at the top of each
   entry tool (a diff against the scratch copy shows them).
6. Nothing for the first-run tour: it is for fresh folders, so `tools/work/tour.py` and the `**Tour:**` start-read
   line can stay out.

## v2.0.0

The planning roles, the knowledge map and the role registry: a big rework of who does what and what each role reads.

### New

- **Knowledge map** (`tools/kmap/`, `docs/kmap/`): a no-model map of specs, backlog rows, decisions and code. `kmap.py <id>` ranks what relates to a thing, `kmap.py list <x>` shows what is in it, and a recall meter with golden queries tells you when the map misses.
- **Role registry** (`tools/work/roles.json`, `roles.py`): each role's mode (`on`, `on-request`, `off`), model, effort, weekly budget and value metric in one file. `roles.py gen` writes the `.opencode/agents/*.md` files from it, `roles.py check` fails on drift, and `roles.py may <role>` runs before every spawn. Shipped budgets are seeds until you set your own.
- **Agent files** for every role under `.opencode/agents/`, plus a read-only **helper** role with a closed shell allowlist, for big reads with small answers.
- **Plan reviewer**: a fresh session per planning pass checks the plan against the owner's words (`/plan-review`).
- **Researcher and designer** roles, on request only.
- **Build order** (`tools/work/order.py`): an owner's word about the order goes into `docs/BACKLOG.md` in one command.
- **Role telemetry and value rating** (`role-telemetry.py`, `role_value.py`): per role, the raw commands a project tool already covers, spend at list prices, and whether the role pays for itself.
- **Background jobs** (`tools/jobs/jobs.json`, `jobs.py`): one manifest that `jobs.py sync` turns into opencode automations, the same commands on Windows and macOS.
- **Coordinator audit** (team): `coord-audit.py`, a daily job that checks the coordinator's own runs (spawns, prompts, helper share, gate errors, rounds to green, unguarded lessons) against seeded limits, and alerts only on a newly tripped check.
- `.opencode/opencode.json` in each project: turns off the skills list for the built-in general agent.

### Changed or broken

- ⚠️ **Renamed roles:** the planner is now the **product lead** (`/product`, `docs/workflow/product.md`), the CTO the **architect** (`/architect`, `docs/workflow/architect.md`). `/planner`, `/cto` and `docs/workflow/cto.md` are gone. An answers file with `M_PLANNER` and `M_CTO` still deploys.
- Gate: every `git` step of the ship has a timeout and never waits for a prompt.
- `integrate.py --no-row` merges without a merge-log row.
- `gate.py ship --try` is optional: it defaults to the report's **Try it**, and the ship refuses with `NO TRY` when there is none. A run without a timeout keeps the terminal.
- A job whose script the checkout lacks is left out of `jobs.py list` and `sync` (a solo deploy runs no `coord-audit`).
- The metrics collector records each gate's mode (the rounds check reads it): refresh it with `deploy.py --global --force --real-home`.
- `check-docs.py` budgets the new briefs, and goes red on the words "source project" in a brief, an agent file or `helper.md`.
- `deploy.py` warns when the plan reviewer would run on the product lead's model.

### Upgrade a project deployed with v1.0.0

1. Deploy v2.0.0 into an empty folder with the project's answers file:

   ```
   python3 -I -X utf8 skills/vibecode/scripts/deploy.py <scratch> <answers.json>
   ```

2. Copy over every file the project lacks: `tools/kmap/`, `docs/kmap/`, `tools/jobs/`, `.opencode/agents/`, `.opencode/opencode.json`, and the new `tools/work/` scripts (`roles.*`, `role_*.py`, `role-telemetry.py`, `order.py`, `helper.md`, `model-prices.json`, `telemetry_sessions.py`; team: `coord-audit.py`).
3. Diff the files you have against the scratch copy and merge by hand: `AGENTS.md`, `docs/workflow/*`, `docs/PROMPTS.md`, `docs/HANDOVER.md`, `tools/ci/gate.py`, `tools/work/integrate.py`, `tools/work/cause.py`, `tools/work/check-docs.py`, `tools/jobs/jobs.json`.
4. Delete `.opencode/commands/planner.md`, `.opencode/commands/cto.md` and `docs/workflow/cto.md`; fix any of your own docs that link them.
5. Check and wire up:

   ```
   python3 -I -X utf8 tools/work/roles.py check
   python3 -I -X utf8 tools/work/check-docs.py
   python3 -I -X utf8 tools/jobs/jobs.py sync
   ```

   `jobs.py sync --apply` creates the automations. Refresh your own OpenCode plugins with `deploy.py --global --force --real-home`.

## v1.0.0

The first release: coordinator, planner, CTO, librarian, executors, reviewers and integrator, with the local CI gate, worktrees, test locks, the docs vault, the pacer and the plugins.
