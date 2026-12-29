# vibecode

**v3.1.0**: what changed and how to upgrade a deployed project: [CHANGELOG.md](CHANGELOG.md). **An agent asked to update a project ("upgrade vibecode")? Read [UPDATE.md](UPDATE.md) first and follow it.** It moves a project of the older kit (`tools/work/kit.json`) to the new one. **Open only projects you trust:** [why](#before-you-open-a-project).

## Start here

### Paste this into any agent session that has a shell

Your agent checks what vibecode needs, copies it into your home folder and puts the command `vibecode` in place.
Your project stays untouched: the next step, `vibecode` in its folder, sets it up.

```text
Put vibecode on this computer for me. Do exactly this and nothing else:
1. Run each check: git --version (2.38 or later); opencode --version (2.4.1); node --version (20); python3 -c "import sys; print(sys.version_info[:2])" (on Windows python, not python3; it must print (3, 10) or later). Never look a name up: one that does not run is missing. If one is missing or older: tell me which and where to get it (https://git-scm.com/install, https://opencode.ai/docs/, https://nodejs.org, https://www.python.org/downloads/); install nothing and stop.
2. Clone https://github.com/Squikle/vibecode.md into a folder vibecode.md in my home folder. There already: git switch main, then git pull --ff-only in it; if one is refused, show me what it says and stop.
3. Run in that folder: bin/vibecode install (Windows: bin\vibecode.cmd install). Show me what it prints. If it says a folder is not on PATH, show me the line for my system from its README.md, under "Start here".
4. Tell me: "Open a new terminal in your project's folder and type vibecode": it says what it will add, sets the project up and opens OpenCode.
```

### Before you open a project

**Open only projects you trust.** A project's `opencode.json` can run programs on your computer and send your provider key elsewhere. vibecode asks you once before it opens a project whose settings can do that, and shows them. Before you say yes to `Set it up?` it starts nothing in the folder, git neither. It does not see what you open in OpenCode by hand, nor a file that arrives while a chat runs. A `/command` that a project brings can run a program when you type it, also under a name you know, such as `/goal`.

**Do others push to this project?** A plain `git pull` of their work can still change or delete `.vibecode`: the timer then starts nothing there and your next message says so, and your plans come back from a copy ([Known faults](core/guide/known-faults.md), number 1). Only where your finished work goes out by merge requests can the coordinator pull for you and refuse such a commit.

**Give a project away without its `.vibecode`.** If a whole folder comes back from somebody, move its `.vibecode` out of the project and do not open it, then run `vibecode` there: it sets up a fresh one. Your own plans are in the `.vibecode` you kept; if you kept none, they are in the one you moved.

### Your project has the older kit?

**Say to its coordinator: `upgrade vibecode`.** It looks, asks you one question and does the move; at the end it tells you how to open the new chat. What is different then: [What changed](core/guide/what-changed.md).

### Or by hand: the `vibecode` command: open a folder, type `vibecode`

It asks which project, deploys or upgrades the kit there, then opens its chat in OpenCode, idle: it sends nothing, so you pick the model first, then type the line it prints. A project on the new core opens with the coordinator's last chat; `vibecode --new` begins a new one.
Once: one line clones the kit and puts `vibecode` on PATH (a shim in `~/.local/bin`, else the first writable PATH folder in your home); then open a new terminal. It needs git and Python 3.10 or later; `vibecode update` renews it.
**A new project:** say in your first message which command runs your tests, or that there are none yet; until the coordinator knows that, no job lands. More: [Start here](core/guide/start-here.md).

| OS | The install line |
|---|---|
| Windows (PowerShell) | `git clone https://github.com/Squikle/vibecode.md $HOME\vibecode.md; & $HOME\vibecode.md\bin\vibecode.cmd install` |
| macOS, Linux | `git clone https://github.com/Squikle/vibecode.md ~/vibecode.md && ~/vibecode.md/bin/vibecode install` |

When it says the folder is not on PATH, add `~/.local/bin` once: Windows `[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$HOME\.local\bin", "User")`; zsh `echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc`; bash the same into `~/.bashrc`.

**Updates:** `vibecode update` fetches the kit from GitHub into this clone (fast-forward only; a clone with edits or commits of its own is refused, untouched) and brings the copies outside your projects up: the skill, its command and each extra (`vibecode addons`) installed in OpenCode's config folder. A file you edited there is kept and named; an extra with such a file stays as it is, all of it. Your projects' files are never touched: `vibecode` in a project upgrades its kit files. `vibecode` checks once a day and says when the kit is behind; `vibecode update --auto on` updates by itself instead, `vibecode update --check` only says. Offline: one line, and everything runs on the kit you have.

**An update was cut off** (the computer went out in the middle of it): `vibecode` goes on working, and the next `vibecode update` finishes it. Only when it says `index.lock` instead, or `vibecode` prints nothing at all (Windows: `vibecode.cmd` was left empty): `git -C <clone> show FETCH_HEAD:bin/start.py > <clone>/bin/start.py` (Windows: in `cmd`, not in PowerShell), then `python3 -I -X utf8 <clone>/bin/start.py update`. Files you changed are named, never overwritten.

| Command | What it does |
|---|---|
| `vibecode` | Opens OpenCode; when `opencode --version` does not run, it prints where to get it. A folder with no kit: the new core goes in ([`core/`](core/README.md), its newest released version) and OpenCode opens; it asks once when the folder has files, and refuses files without a commit. With `--env` the older kit: `deploy.py --install`, then the setup chat (`/vibecode`); when you quit it with the kit deployed, the coordinator's chat opens. A deployed folder: `deploy.py upgrade --apply` (your edited files are kept) when `tools/work/kit.json` records a version of the kit's major; another major, or no version in it: the plan only, nothing written, and the `deploy.py upgrade <folder> --apply` line to run after reading it; no readable record: nothing run, that line with `<answers.json>` (the answers file the deploy took). `vibecode switch` does the same. Then the coordinator's chat: the seat's last one resumes (`opencode --continue`), else a new one. |
| `vibecode --new` | The same, with a new coordinator chat instead of the last one. |
| `vibecode --env opencode` | The same, without the questions: this folder. In a folder with no kit it sets up the older kit, not the new core. |
| `vibecode switch opencode` | Moves a coordinator that worked in another coding tool to OpenCode. It refuses while this project's work runs: a lane's process, or a gate or suites run whose command line, or a parent's, names the project's folder or one of its worktrees (another project's runs never count); it lists each by pid, and `--wait` waits until none runs. Then it deploys that env's agents and commands, writes `.work/seat-handover.md` (the lanes with their env and session, the checkpoint's state, open pins, the ledger's last 20 lines), points `.work/seat.json` at it (the old env stays `lane_host` of the worktrees started in it), opens the new chat idle and prints the line that reads the handover. |
| `vibecode status` | The seat, the lanes each env hosts, and each env's missing agents, commands or context file. |
| `vibecode addons` | The extras for this whole computer ([`machine/`](machine/README.md)): installed or not, which version, what each does; `install <name>`, `remove <name>` (moved aside, never deleted). |
| `vibecode light` | Try it in a small project, with one hidden file: a card that tells each new OpenCode chat what the project is, how to run and test it, where things are and what was decided. Say to an agent in that folder: "Run `vibecode light --help` and make the card of this project." It looks and writes, you see the card before it is saved, on this computer only or in git. `--check`, `--off` (gone without a trace; one you committed stays in git's history), `--grow` (the full kit; its coordinator is told of the card). |
| `vibecode update` | The kit from GitHub and its copies outside projects (Updates, above); exit 0 done, 1 behind (`--check`), 2 refused, 3 offline. |

**Which project:** `vibecode` first lists the folders that have the kit, with the kit each runs on (`new vibecode`: the new core; `old vibecode`: the older one), branch, last CLI and last use; then it runs in the one you picked, as if you had typed it there. Enter takes this folder. A folder with no kit is the last row, `no vibecode yet: set it up here`, and Enter takes the project it lies in, else the last used one, never that row. A number is always a row's. A project on a drive or host that gives no answer within a second is shown as `not reachable`. When this folder itself is that slow, it stays the first row and Enter picks nothing: type a number. It looks beside this folder and beside each project started before (`~/.vibecode-projects.json`, yours to delete, with its `.lock`; `~/.vibecode-yes` beside it lists the hidden folders made on this computer: without it `vibecode` asks once more before it opens one), one level deep; git worktrees are left out, but the one you are in. It does not ask with `--env`, without a terminal, or when there is only this folder; when that has no kit, the new core is offered there at once.

How the chat opens: idle, with no prompt in its command line, so nothing is spent before you pick the model (`/models`). OpenCode (2.4.1 has no agent start flag) prints "press Tab to the `coordinator` agent", and the line to type (`/coordinator`, or `/vibecode` in a new folder).

## The older kit

**From here on this page is about the older kit, which `/vibecode` sets up.** The box above gives you the new one: [its guide](core/guide/start-here.md), [its parts](core/README.md).

An opencode skill and command that set up a fresh project folder for a **multi-agent build**: you talk to one coordinator, which owns the build order; a product lead decides what to build, an architect decides how, a fresh plan reviewer checks the plan against your words, executors build it in worktrees, reviewers judge it before the slow tests, the coordinator merges it (an integrator steps in on a conflict or a red), and a librarian keeps the docs short. Each runs in its own session, on the model that fits its job; a no-model knowledge map tells each of them what relates to what.

- [How it works](#how-it-works): the diagrams, from [who starts whom](#1-who-starts-whom) to [the machinery around the agents](#6-the-machinery-around-the-agents) (CI, deploy, pacer, plugins and what each saves) [the vault](#7-the-vault-what-happened-as-a-database-for-no-model-tokens) (the logs as a free database) and [the knowledge map](#8-the-knowledge-map-and-role-telemetry) (what relates to what, and which roles bypass their tools)
- [The roles](#the-roles) · [Commands](#commands) · [Keeping tokens low](#keeping-tokens-low)
- [What `/vibecode` does](#what-vibecode-does) · [Install](#install) · [Usage](#usage) · [Template flags](#template-flags) · [Layout](#layout)

## How it works

### 1. Who starts whom

The owner starts two sessions: the coordinator (the entry point) and, to plan, the product lead. The product lead starts its pre-groomers, the architect's gate and a fresh plan reviewer for each pass; everything else is started by the coordinator. Any session may hand a cheap lookup to a small model, and ask the knowledge map what relates. What sits between them (CI, deploy, the pacer's gate in front of the coordinator): [diagram 6](#6-the-machinery-around-the-agents).

```mermaid
flowchart LR
  M((Owner)) --> C[Coordinator<br/>entry point, owns the order]
  M --> P[Product lead<br/>what and why]
  C -->|forwards their words| P
  P -->|one per heavy task| G[Pre-groomer]
  P -->|each pass: the gate| A[Architect<br/>how it is built]
  P -->|each pass, fresh| PR[Plan reviewer]
  C -->|sweeps, design calls| A
  C --> L[Librarian<br/>docs only]
  C --> E[Executors<br/>in worktrees]
  C --> R[Reviewer<br/>fresh per review]
  C --> I[Integrator]
  R -. "[smell] tags" .-> A
  I -. "doc size line" .-> L
  ANY["any session<br/>owner, product lead, architect, executors..."] -. "/ask: one lookup<br/>or up to 5 at once" .-> H[Small-model lookup]
  ANY -. "kmap.py: what relates<br/>no model" .-> K[(knowledge map)]
```

### 2. A big task, from the owner's words to the running app

The owner's yes covers the whole pass: pre-groomers, the architect's gate (`How to build` for heavy rows, a one-line `Fit:` for light ones) and a fresh plan review against their verbatim words. An owner word about the order goes into the backlog in that same turn (`order.py word`), never into a planning session.

```mermaid
sequenceDiagram
  autonumber
  actor M as Owner
  participant C as Coordinator
  participant P as Product lead
  participant G as Pre-groomers
  participant A as Architect
  participant R as Plan reviewer
  participant E as Executors
  M->>C: a feature, feedback, "X first"
  C->>C: an order word: order.py word, BACKLOG that turn
  C->>P: .work/inbox/product.md (their words, ids)
  P->>M: which tasks get a pre-groomer? (one question)
  P->>G: one brief per chosen task
  G-->>P: .work/groom/id.md (options, requirements, tech weight)
  P->>G: steer: what does not fit (2 rounds max)
  P->>P: writes the specs with Links lines, proposes each row's place
  P->>A: the gate: How to build (heavy), a Fit line (light)
  A-->>P: sections written, open edges back
  P->>R: .work/plan/pass/ (their words, the pass)
  R-->>P: PLAN OK, OK WITH NOTES or CHANGES, a coverage table
  P->>M: ONE question: open calls, the review's owner items
  P-->>C: PLANNED ids tech=.. review=..
  C->>C: order.py check
  C->>E: executors build in order
```

### 3. T-shaped grooming

The product lead is the bar: it sees every spec, decision and the order. Each pre-groomer is a stem: it digs into one task with a fresh, small context and writes a report; the product lead checks it against the wide view, steers it, and writes the spec itself.

```mermaid
flowchart TB
  P["Product lead: all specs, decisions, order, architecture budgets"]
  P --- G1["Pre-groomer: task A<br/>need, today, options, requirements"]
  P --- G2["Pre-groomer: task B"]
  P --- G3["Product lead grooms small task C itself"]
  G1 --> R1[".work/groom/A.md"] --> S1["spec A (product lead)"]
  G2 --> R2[".work/groom/B.md"] --> S2["spec B (product lead)"]
  G3 --> S3["spec C"]
```

### 4. The batch loop

Review before the slow tests. A green or green-with-notes review ends in the reviewer's own fixes and gate, so the executor retires at READY FOR REVIEW; only a real major goes back to it, and a fresh reviewer then checks the delta only (docs or tools only: on the mid model). A reviewer averages ~44k context per call, an executor 86-148k. A design question goes to the architect, a product question to the product lead.

```mermaid
flowchart LR
  A["spec ready<br/>How to build if heavy"] --> B["executor builds<br/>types + unit, docs, report"]
  B -->|"READY FOR REVIEW<br/>(executor retires)"| R{reviewer}
  R -->|"green, or only minors and nits"| F["reviewer fixes its own notes<br/>in the executor's worktree, runs the gate"]
  F -->|"READY TO MERGE"| I["coordinator: integrate.py, gate, ship<br/>(an integrator on a stop)"]
  R -->|"real blocker or major"| E2["executor fixes<br/>(it knows the design)"]
  E2 -->|"READY FOR REVIEW"| R2{"fresh reviewer<br/>delta only"}
  R2 --> F
  R -->|design question| T[Architect]
  T --> E2
  I --> APP[(running app)]
```

### 5. Clean stages

Every ~10 feature batches, on a critical smell, or when known red tests keep growing, the coordinator proposes a stage: no new features until the code and docs are clean again. The first one is heavy.

```mermaid
flowchart LR
  S[features paused] --> W[architect health sweep<br/>refactor rows by criticality]
  W --> O[the coordinator places them<br/>the owner sees the list]
  O --> X[executors refactor<br/>no behaviour change]
  X --> D[librarian pass<br/>contradictions, compaction, budgets]
  D --> Z[features again]
```

### 6. The machinery around the agents

The scripts and plugins between the sessions, and what each one saves. "row N" = that row in the full table, [docs/archive/optimizations-log.md](docs/archive/optimizations-log.md); **MEAS** = measured in the source project, **EST** = an estimate. Opt-in = off until you turn it on: the pacer, prompt-polish and ctxpick come with `deploy.py --global`, autodeploy with one line in `.work/ci/machine.json`. The pacer is a gate in front of the coordinator: everything that would wake it (the owner's prompt, a child's report, a shell result, a heartbeat) waits for one period and goes in as one model call.

```mermaid
flowchart TB
  M((Owner)) -->|types| PP["prompt-polish · opt-in · row 34<br/>typos, English, contradictions"]
  W["children's reports,<br/>shell results, heartbeats"] --> PG
  PP --> PG{{"pacer gate · opt-in · row 33<br/>wakes wait one period, then one call; /now skips<br/>~100-170k per held wake (EST)"}}
  PG --> C[Coordinator]
  CB["coord-beat.py · row 32<br/>one heartbeat call, not ~6 reads"] --> C
  C --> E[Executors]
  E -->|READY FOR REVIEW| RP["review-pack.py · row 26<br/>-35% ctxSum per review (MEAS)"]
  RP --> R[Reviewer]
  R -->|READY TO MERGE| I[Integrator]
  I --> G["gate.py run, in Docker · rows 2, 23, 27<br/>one JSON verdict, known reds · ~1.1M per merge (EST)"]
  G -->|GREEN or KNOWN-RED| S["gate.py ship · row 2<br/>log, push, vault, deploy: no LLM"]
  S --> HK["git hook on main"]
  HK --> V["vaultify · row 28<br/>docs vault, 0 LLM"]
  HK --> AD["autodeploy · opt-in · row 43<br/>~170-240k per merge outside ship (EST)"]
  S -. "waits for it" .-> AD
  AD --> APP[(running app)]
  subgraph ALL["in every session"]
    direction TB
    CP["early auto-compaction · rows 17, 36<br/>-38% cache reads (MEAS)"]
    X["ctxpick · opt-in · row 35<br/>then tick what stays (EST)"]
    CP --> X
  end
```

| Piece | Where it lives | Row |
|---|---|---|
| prompt-polish, pacer, ctxpick, todo (news) | `machine/` (your OpenCode config, not the project) | 34, 33, 35, 47 |
| coord-beat, review-pack | `tools/work/` | 32, 26 |
| flow (spawn prompts filled from git and `.work`, clock-stamped log lines, in-flight status), coord-watch (zero-LLM `WATCH[key]` lines, `ack`), core-keep (the coordinator's core through compaction), relpath-guard (refuses a lane's `[IO.File]` call on a relative path, which .NET reads against the main tree) | `tools/work/flow.py`, `coord-watch.py`, `core_state.py`, `relpath.mjs`; `.opencode/plugins/core-keep.js`, `relpath-guard.js` | - |
| merge cause (`cause.py`, `merge-log.py --from`), cache-ttl, tokens-since, union, cost (per role, in 15 lines) | `tools/work/` | 46, 51 |
| friction (environment errors lanes worked around, clustered) | `tools/work/friction.py` | 72 |
| doubt (code files lanes looked up the reason for, or flagged) | `tools/work/doubt.py` | 74 |
| the knowledge map (what relates to a spec, file, decision or module; no model) | `tools/kmap/`, `docs/kmap/` | 80, 83 |
| role telemetry (raw commands a tool covers, inline helpers, reads off the map, per role) | `tools/work/role-telemetry.py`, `docs/workflow/telemetry.md` | 79 |
| the role registry (mode, model, budget, value per role; agent files generated; `may` before a spawn), the read-only `helper`, the value rating | `tools/work/roles.py`, `roles.json`, `role_value.py`, `helper.md`; `.opencode/agents/` | 84 |
| background jobs (one manifest, one Python command on either OS) | `tools/jobs/` | 84 |
| the build order (an owner word into BACKLOG, stamped and logged; the order check) | `tools/work/order.py` | 76 |
| gate run + ship, known reds, autodeploy; the gated-head merge (`merge_gate.py`) | `tools/ci/` ([its README](skills/vibecode/templates/always/tools/ci/README.md)), `tools/work/` | 2, 23, 27, 43 |
| vaultify (docs and logs as notes, table views) and its git hook; the gate's history log | `tools/vault/`, `tools/ci/gate.py` | 28, 54, 71 |
| compaction config | the compaction snippet from `deploy.py --global` | 17, 36 |

### 7. The vault: what happened, as a database, for no model tokens

The sessions already append to files: the merge log, decisions, the coordinator's ledger, the gate's history. A script turns those and the docs into an **Obsidian vault**: one note per batch, merge, decision, question and **log line**, each line's `key=value` fields as properties, and table views (Bases) that filter, group and sort them: reds by test and machine, merges by day, every spawn of a lane. **On by default.**

```mermaid
flowchart LR
  A["append-only files<br/>MERGES, DECISIONS, the ledger,<br/>.work/log/gate.md, docs/log/"] --> V["vaultify.py: 0 LLM<br/>on each merge (git hook),<br/>every ~10 min (shell automation)"]
  D["docs/ at main"] --> V
  V --> O["Obsidian vault in .work/vault<br/>a note per event, Bases tables"]
  O -. "your edits survive: merged 3-way" .-> V
```

| | |
|---|---|
| **Cost** | building: 0 model tokens (~1 s for ~750 events, measured once). Writing: only the lines agents already append, ~100 output tokens each (EST). No agent reads the vault |
| **Open** | `<main checkout>/.work/vault` as a vault in Obsidian 1.9+; Dataview reads the same properties |
| **Your edits** | kept: the next build merges into them; a clash is parked, never overwritten |
| **Not a code project?** | research, writing, ops: the coordinator proposes a log shape for your events (`SOURCE`, `CLAIM`, `DEPLOY`, `INCIDENT`...) |
| **Off** | `deploy.py <target> <answers> --no-vault` |

What's logged, who writes it, the cost model, the line format and the ideas not built yet: **[skills/vibecode/vault.md](skills/vibecode/vault.md)**.

### 8. The knowledge map and role telemetry

Roles used to find what relates by grepping and by walking links: one grep for a feature word returned 234k chars of hits in the source project. `tools/kmap/kmap.py` builds a typed map from what is already written (specs and their `Links:` lines, the backlog, decisions, the architecture's tables, `docs/kmap/modules.md`, imports, tests, merges) with **no model, in about a second**, and answers one question ranked and cut to a budget, with a level of detail and a signal to stop. Each merge measures it: the map at the merge's parent against the files the merge changed, the MERGES entry's `Recall:` line (0.33 at 20 files over 80 merges in the source project, honest). Its misses, co-change and off-map reads become `found` links by evidence, or wait for the architect's review. `tools/work/role-telemetry.py` then counts, per role, the raw commands a tool already covers and the reads the map never gave; a flag climbs a ladder from "read three examples" to a fix, measured, not blocked.

```mermaid
flowchart LR
  S["specs + Links, backlog, decisions,<br/>architecture, modules, code, git"] --> B["kmap build<br/>no model, ~1-2 s"]
  B --> DB[(".work/kmap/ one map per state")]
  DB --> Q["kmap topic --level 0-3 --role<br/>ranked, budgeted, says when to stop"]
  Q --> R[roles]
  DB --> C["kmap check<br/>dangling links, golden queries, hubs"]
  DB --> X["kmap export<br/>Obsidian notes"]
  R -. "kmap miss: a link it lacked" .-> S
  R --> T["role-telemetry every 4 h<br/>raw commands, off-map reads"]
  T --> F["one fix a week: a tool,<br/>a brief line, a link"]
```

| | |
|---|---|
| **Cost** | building: 0 model tokens; on the source project ~1,900 nodes and ~10,700 links in ~1.8 s, ~0.5 s a query (MEAS). One answer ~1 KB |
| **Does it point at the right code?** | leave-one-out over 181 merged specs: the top 20 files held **49%** of what the merge changed (58% of the files that existed), against 28% from the spec's own mentions. Optimistic: spec text read at HEAD |
| **Levels** | 0 a line per node · 1 facts (rules, declarations, decision text) · 2 sections and outlines with line numbers · 3 only what to read |
| **Stop signals** | a footer saying what was cut and what next; `(seen)` for nodes shown before in the session; a LOOP line on the third same ask; ambiguous topics exit 3 with candidates, never a guess |
| **Telemetry, measured** | 19-39% of each role's shell calls were raw commands a tool covers (7 days, upper bounds); `cut` typed inline 243 times |

The roles, models, schema, link tiers, decay checks, evals, background jobs and the rollout: **[skills/vibecode/knowledge-and-roles.md](skills/vibecode/knowledge-and-roles.md)**.

## The roles

| Role | Does | Model (picked at setup) |
|---|---|---|
| **Coordinator** | the owner's entry point: routes what they say, **owns the backlog's order** (an owner word goes in that same turn, `order.py word`), runs the lanes, keeps every machine busy with a ~10-minute heartbeat, resumes sessions after a usage limit, recommends model and effort, reports status (flags stale built branches) and reminds of blockers | mid model, medium effort |
| **Product lead** (was: planner) | grooms in breadth: vision, specs, new rows where it proposes them; asks once per pass which tasks get a pre-groomer; closes each pass with the architect's gate and a fresh plan review; takes a queue of jobs per session, retires before its chat is shortened | top (a premium model only with the owner's word), high |
| **Pre-groomer** | one per heavy task (the stem of the T): options, requirements, how it should feel | top, high |
| **Architect** (was: CTO) | architecture; in every pass a `How to build` for heavy specs and a `Fit:` line for light ones; health sweeps that turn smells into refactor rows with criticality (YAGNI, KISS, DRY, SOLID, DDD-lite; errors, logging, security); single design calls | as the product lead for gates and sweeps; top, high for a call |
| **Plan reviewer** | fresh and read-only, once per planning pass: every owner sentence mapped to a rule (a coverage table), what was overlooked, the architecture, testability, the order; `PLAN OK` / `OK WITH NOTES` / `CHANGES` | top, high; a different model than the product lead's when possible |
| **Librarian** | docs only: contradictions, compacted decisions, stale data removed, doc size budgets so every session reads less | mid, high |
| **Executor** | builds one batch (or a chain) in its own worktree, test-first, by a short "How to build" list in the spirit of [ponytail](https://github.com/DietrichGebert/ponytail): the smallest complete change, reuse first, deletion beats addition | top, medium (high when it needs thinking) |
| **Reviewer** | reads the diff against the spec before the slow tests; on green fixes its own minors and runs the gate (`READY TO MERGE`); tags blockers and majors by cause and structure problems `[smell]` for the architect; a delta review of docs or tools only runs on a mid model | top (mid for such a delta), high, fresh per review |
| **Integrator** | short-lived (~4 merges or 150k context): merges reviewed batches from its brief, a queue file and the report, never the specs; runs the gate, ships (push, vault, redeploy after code merges; with autodeploy on the app follows `main` by itself), writes the roadmap's "What's new" and a doc size line | mid, high |
| **Designer** (on request) | the look lead: a look spec (every state, sizes from the scale, motion, contrast) or a look review of a built thing; never feature code | top, high |
| **Lookup helper** | `/ask` (agent `helper`, read-only; every role may hand it a big read with a small answer): finds a fact in the docs or code with `grep` and answers in 10 lines with `file:line`; up to 5 numbered questions in one call, each answered under its number | small, low |

**A role of your own:** `python3 -I -X utf8 tools/work/roles.py add security-review --from reviewer` copies a role (its permissions, brief and command) under a new name, never wider than its source and `on-request` until you `set` it; `roles.py remove <name>` takes it out again ([tools](docs/workflow/tools.md)).

**Renamed:** the planner is now the product lead (`/product`, `docs/workflow/product.md`) and the CTO the architect (`/architect`, `docs/workflow/architect.md`). An answers file with the old keys `M_PLANNER` and `M_CTO` still deploys; projects set up before keep their files (deploy never overwrites).

## Commands

Every role gets an opencode command in the new project, each setting its own model, so you can talk to any of them in a new session at any time:

`/coordinator` · `/product <what to groom>` · `/architect <job>` · `/plan-review <pass>` · `/librarian <pass>` · `/pregroom <task>` · `/designer <job>` · `/reviewer <id> base head` · `/builder <batch>` · `/integrator <batch>` (team) · `/ask <question, or 1. .. 5. questions>` · `/digest [span or windows]` (the project's numbers, a window against the one before) · `/catchup [focus]` (back after time away: the live state read today, written down in reading order, then the decisions one at a time)

**Each role is an agent too** (`.opencode/agents/<role>.md`, generated from `tools/work/roles.json` by `roles.py gen`), in opencode's agent list (Tab) once setup ends, each in its own fixed colour: the **coordinator soft gold** (`#d7a657`), a primary agent you can start a session as; product blue, architect violet, plan reviewer sky, pre-groomer teal, librarian tan, helper grey, builder green, reviewer red, integrator orange, designer pink. A command names its role's agent, so the session wears that colour and those permissions; a subagent role's command runs as a child session and hands its answer back. Another colour: `roles.py set <role> color=#rrggbb`. Solo has a coordinator too: it routes and keeps the backlog's order, and `/builder` builds.

## Keeping tokens low

- **Read less:** doc budgets and start reads (`tools/work/check-docs.py`), briefs of at most 40 lines with the rest read by section, a big file read whole once, outlines (`tools/work/map.py`) and `git grep` before reading code.
- **Ask the map, not the tree:** `tools/kmap/kmap.py <topic>` for what relates, ranked and budgeted, with no model.
- **Wait less:** long runs in the foreground, never polled (polling was 37% of integrator cache reads); a small live queue file.
- **Carry less:** each role retires a little before its chat would be shortened, at a size set per model (`SIZES` in `role_ctx.py`: 340k of 350k for Opus, Sonnet and Fable), integrators after ~4 merges, reviewers fresh.
- **Wake less** (opt-in): the pacer holds the coordinator's wake-ups for one period and sends them as one model call.
- **Look for it:** the coordinator audits each retired session (`tools/work/session-audit.py`), and every 4 hours scans for friction, doubt and roles bypassing their tools (`role-telemetry.py`); repeat smells become fixes.

The token-saving features and their measured effect: [OPTIMIZATIONS.md](OPTIMIZATIONS.md); every cut, estimate and status: [docs/archive/optimizations-log.md](docs/archive/optimizations-log.md).

## What `/vibecode` does

1. **Checks the folder.** Empty or almost empty: goes on. Existing files: asks before deploying around them (nothing is ever overwritten).
2. **Takes the idea.** The command's arguments, or it asks for 2 to 5 sentences.
3. **Asks two plain questions** (one question-tool call): how model use is paid, how much you want built a week.
4. **Probes this machine** (OS, cores, RAM, GPU, tool versions) and picks an executor count.
5. **Picks models and effort** per role from the models actually available to you, then **offers three setups in one table**: a recommended one, a cheaper one and one with more checks or hands, each with what you get, what it risks, a rough $ a week and its speed. They come from `skills/vibecode/setups.json`; the $ comes from `scripts/advise.py`, never from the model. The same call asks for the **optional features** (off unless picked; today **Remote**); only a Remote pick asks for the second machine's ssh host, folder and system, and probes it.
6. **Deploys the templates** with `scripts/deploy.py`: `AGENTS.md`, `docs/` (vision, planning, backlog, roadmap, decisions, handover, machines, measurements, prompts, spec template), role briefs under `docs/workflow/` (with these diagrams as `workflow.html`), the role commands under `.opencode/commands/` and their agent files under `.opencode/agents/` (generated from the role registry `tools/work/roles.json`), the knowledge map under `tools/kmap/` with its modules and golden queries under `docs/kmap/`, scripts under `tools/work/` (integration, merge log, worktrees, test locks, remote runs, the docs budget check, a doc finder, a code outline, the build order, role telemetry, the session token audit, the coordinator's heartbeat, the review pack, the role registry and its value rating), the background jobs under `tools/jobs/`, the local CI gate (and opt-in autodeploy) under `tools/ci/` and the docs vault under `tools/vault/` (its git hook installed; `--no-vault` leaves it out). A folder in no repository gets `git init -b main` from `deploy.py` itself; then a first commit. It never adds a remote or pushes.
7. **Answers in at most 12 lines:** what was set up, what a week should cost, missing tools, and one sentence: "Open a new session in `<folder>` and type `/coordinator`" (solo: `/product`). The session prompts, with model and effort, are in `docs/PROMPTS.md`.

It writes no product code; the product lead's session plans the product.

## Install

Only for the older kit; the new one: [Start here](#start-here). The older kit runs on Windows, macOS and Linux with Python 3.10 or later, started as `python3`: every command it prints
says `python3`, and no tool needs PowerShell or a shell script. Check:

```
python3 -c "import sys; print(sys.version_info[:2])"
```

It must print `(3, 10)` or later. **On Windows, when it finds no Python** (not found, or it opens the Store):
install the Python install manager (Store or python.org), then a runtime (`py install 3.14`); let it add
`%LocalAppData%\Python\bin` to `PATH` when it asks (or add it under "Edit environment variables for your account"),
and open a new terminal. Its `python3` lives in that folder
([Using Python on Windows](https://docs.python.org/3/using/windows.html)); the full installer, deprecated since
3.14, documents none. A tool started by an older Python stops with one line naming the version it found.

The kit needs OpenCode 2.4.1 or later (`opencode --version`): the first with `opencode api` and its automations,
which `tools/jobs/jobs.py` makes. `deploy.py --install` and `jobs.py` stop on an older one with one line: the version
found, the minimum and the update command.

Then clone this repository at its newest tag and copy the skill and the command into your OpenCode config folder
(`$XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`). This sets up no project: you run `/vibecode` later, in the
folder you pick. Copy and paste:

**Windows** (pwsh):

```
$kit = "$HOME/vibecode.md"
if (Test-Path $kit) { git -C $kit fetch --tags --force } else { git clone https://github.com/Squikle/vibecode.md $kit }
$tag = (git -C $kit -c versionsort.suffix=-beta tag --sort=-v:refname)[0]; git -C $kit -c advice.detachedHead=false checkout $tag
python3 -I -X utf8 "$kit/skills/vibecode/scripts/deploy.py" --install
```

**macOS** (zsh; Linux: the same in bash):

```
kit=~/vibecode.md
if [ -d "$kit" ]; then git -C "$kit" fetch --tags --force; else git clone https://github.com/Squikle/vibecode.md "$kit"; fi
tag=$(git -C "$kit" -c versionsort.suffix=-beta tag --sort=-v:refname | head -n 1); git -C "$kit" -c advice.detachedHead=false checkout "$tag"
python3 -I -X utf8 "$kit/skills/vibecode/scripts/deploy.py" --install
```

It prints what it copied and where. A copy there already: it prints both versions (`skills/vibecode/VERSION`) and
changes nothing; **to upgrade**, run the same lines with `--install --upgrade` (it replaces the skill whole; projects
set up before keep their files). `--install <project folder>` also makes that folder, empty until `/vibecode`.

**Optional, for your own OpenCode** (not per project): `vibecode addons` lists each extra and installs it by its name. All at once: `python3 -I -X utf8 skills/vibecode/scripts/deploy.py --global --real-home` (`--real-home`: yes, your account's own config; without it, `--global` refuses there, so a test that forgot to isolate writes nothing)
installs the prompt-polish plugin, the ctxpick TUI plugin, the pacer and the todo list (`/todo`, the coordinator's
📌 lines) into your OpenCode config folder where missing,
then prints the `cli.json` line and a compaction config snippet to merge by hand. It never edits your configs. Details:
`machine/README.md`; how the pacer batches and paces:
`machine/pacer.md`.

## Usage

On Windows, macOS or Linux, once Install's `python3` check passes: make a new folder, open opencode in it, and run:

```
/vibecode [idea]
```

In a project that has code already, `/vibecode` offers **lite** first; `/vibecode lite` goes straight to it in any folder.
Lite writes one hidden file, `.opencode/skills/this-project/SKILL.md` (the card: what the project is, how to run and
test it, where things are, its decisions), and nothing else: no root file, no docs, no `.gitignore` line, no
new repository. It looks at the folder itself (at most 15 files and 40 KB) or takes your description, shows the card's
parts and writes them only on your "save". OpenCode lists the card's description to every session whose agent may use
skills (under 100 tokens a request) and loads the card when a session works there. An agent whose permissions deny
`skill` for `*` gets no list and never sees the card: allow `this-project` for it by name (the attach names such
agents). The card lives in git (committed alone) or on this machine only
(a line in `.git/info/exclude`). `/vibecode` again in that folder: update the card, grow into the full kit (nothing
asked twice; the card stays), or detach. Its sizes: `deploy.py --lite-check <folder>`.

## Upgrade

`deploy.py` writes a record, `tools/work/kit.json`: the kit's version, the answers used, each file's sha256 as deployed.
This renews the older kit only; to the new one leads [UPDATE.md](UPDATE.md). After `--install --upgrade`, from the project's root (or its `.vibecode/<part>`):

```
python3 -I -X utf8 <kit>/skills/vibecode/scripts/deploy.py upgrade . [--take-kit] [--keep-mine] [--apply]
python3 -I -X utf8 <kit>/skills/vibecode/scripts/deploy.py status .
```

- **No flag:** prints one line per file (`ADDED`, `UPDATED`, `REMOVED`, `EDITED`, `DIFFERS`), `SAME` as a count, and
  changes nothing. `--apply` writes it and the new record.
- **Overwritten (the kit's):** `.opencode/agents/`, `commands/`, `plugins/`, `opencode.json`, `tools/`, `docs/workflow/`,
  `docs/PLANNING.md`, `docs/PROMPTS.md`, `AGENTS.md`, each only where it is still as deployed. An edited one stays
  (`EDITED`); the kit's text goes to `.work/kit-upgrade/<version>/<path>` to merge by hand. The agents and the commands'
  model lines come from `tools/work/roles.json` (`roles.py gen`): a model set there is not an edit.
- **Kept, never opened:** `docs/BACKLOG.md`, `HANDOVER.md`, `DECISIONS.md`, `QUESTIONS.md`, `ROADMAP.md`, `MERGES.md`,
  `ARCHITECTURE.md`, `docs/specs/`, `docs/kmap/`, `.work/`, the lessons, `ci.json`, `known-reds.json`, `jobs.json`,
  `roles.json`. `.gitignore` and `.gitattributes` only get the kit's missing lines. The classes: `setups.json` `classes`.
  One the kit added after your deploy that you lack (a new register such as `docs/LESSONS.md`) is `ADDED` once, then
  yours.
- **Each fix by name:** `status` and the plan print `fix missing (CHANGELOG upgrade step <n>): <issue>: <files>` per
  fix of the newest steps your files lack; an edited file or `roles.json` keeps its line until you merge that step.
- **This machine:** `status`, `--apply` and a deploy end with `machine:` lines (`tools/work/machine_check.py check`,
  read-only): a machine-wide rules file that steers role sessions, a global agent named like one of yours, a role model
  that compacts late or never, a PATH `opencode` of another major line than the session's server (the tools refuse to
  run that one). For your own rules files it asks you first: on your yes, `machine_check.py scope --yes <files>` copies
  each file beside it, then appends a block under which a role session follows the project and a direct chat keeps
  every rule. A work tool's file is never written; security, credential and policy rules hold in both.
- **No record (deployed by 2.3.0 or older):** add the answers file (`upgrade . <answers.json>`). A differing file is
  `DIFFERS (origin unknown)`, its kit text parked, and counts as behind until `--take-kit` (replaces the code ones,
  `.opencode/`, `tools/`; yours go to `.work/kit-upgrade/<version>/old/`, as the generated agents do) or `--keep-mine`.
- **Optional:** only the vault: set `VAULT` in `kit.json`, then `upgrade . --apply` (its git hooks stay, inert).
- **Check:** `status`: `KIT 2.4.0 (kit 2.4.0): 0 behind, 2 edited, 0 missing`, then no `fix missing` line; exit 1 if
  behind or missing. Edited: the kit's text, parked in `.work/kit-upgrade/<version>/`, is still yours to merge.

## Template flags

The picked setup (`setups.json`) decides which template sets are deployed, and its roles' modes and weekly caps:

| Flag | Options | Effect |
|---|---|---|
| **Scale** | `team` · `fleet` · `solo` | team: coordinator + integrator + 2-3 executors; fleet: up to 6 executors, lanes on a 2nd machine; solo: one builder session runs the loop itself |
| **Reviewers** | `all` · `risky` · `none` | a fresh reviewer session per batch, only for risky batches, or none |
| **Tests** | `unit` · `e2e` · `perf` | e2e adds a shared stack and lock scripts; perf adds a performance gate on one reference machine |
| **Remote** | on · off (default) | a second machine over SSH for test runs and builder lanes; picked among the optional features of the set-up's pick, the only way it is asked; off: no `templates/remote/` file and no doc line of it |
| **Card** | a lite card in the target, or none | set by `deploy.py` itself: the product lead's prompt names the card's path, the mark takes the scale, the project and idea come from it |
| **Vault** | on (default) · off | on: `tools/vault/` and its git hook ([section 7](#7-the-vault-what-happened-as-a-database-for-no-model-tokens)); off: `deploy.py ... --no-vault` or `"VAULT": false` in the answers |

## Layout

```
skills/vibecode/SKILL.md          the skill
skills/vibecode/scripts/deploy.py copies and fills the templates
machine/command/vibecode_cli.py  the `vibecode` command (bin/vibecode, bin/vibecode.cmd run it by bin/start.py): project, env, deploy, chat, switch
skills/vibecode/scripts/projects.py      the projects `vibecode` lists at its start, as plain data, and the list file it keeps
machine/command/kit_update.py    `vibecode update`: the clone from GitHub, the installed copies by git history
skills/vibecode/vault.md          the vault: append-only logs as a zero-LLM database
skills/vibecode/knowledge-and-roles.md  the planning roles, the build order, the knowledge map, role telemetry, the role registry, background jobs
skills/vibecode/templates/        always/ team/ solo/ reviewers/ e2e/ remote/ (opencode-global/: opt-in, deploy.py --global;
                                  lite/card.md: the lite card, deploy.py --lite)
commands/vibecode.md              the /vibecode command
core/                             the new kit, for OpenCode, in the place of this one: core/README.md
```

## License

Free to use, also at work, and free to change for yourself. You may build your own software with it and sell that. One exception: nobody may
use vibecode.md to make and offer a product that competes with vibecode.md itself, copies of it included, changed or not, not even for free.
Software that contains a part of vibecode.md, or needs it while running for its main functions, may not compete with the licensor's other
products made with it either. The exact terms:
[LICENSE](LICENSE) (PolyForm Shield 1.0.0 with one more permission). The source is public, but this is not an "open source" license.
Releases that were published with the MIT License stay under it, version 3.0.0 among them. Parts that came from elsewhere keep their own licenses.
No code from outside; ideas and bug reports are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
