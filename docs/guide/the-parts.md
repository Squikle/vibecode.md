---
kind: start
kit: core
order: 4
answers: What is the core made of?
---
# The parts of the core

**Nine parts, each with one job. You touch only two of them: `Now.md` ([view](parts/view.md)) and the chat.**

```mermaid
flowchart TB
  You(["You"]) -- "a wish" --> Roles["roles<br/>who does the work"]
  View["view<br/>your page"] -- "Now.md" --> You
  Roles -- "starts a job" --> Branch["branch<br/>one job, start to merged"]
  Branch -- "asks for a test run" --> Gate["gate<br/>your tests, and publishing"]
  Tick["tick<br/>the clock"] -- "does the next step" --> Branch
  Tick -- "starts agents" --> Roles
  Tick -- "refreshes" --> View
  Guard["guard<br/>the walls"] -- "checks every command" --> Roles
  Roles -- "looks up old chats" --> Find["find<br/>the memory"]
  Engine["engine<br/>talks to OpenCode"] -- "carries messages" --> Roles
  Deploy["deploy<br/>in, newer, out"] -- "puts the kit in" --> You
```

| Part | What it does for you |
|---|---|
| [roles](parts/roles.md) | says who works for you, on which model, with which rights |
| [branch](parts/branch.md) | takes one job from its start into `main` |
| [gate](parts/gate.md) | runs your tests on the exact version, and publishes it |
| [tick](parts/tick.md) | does what is due, by itself |
| [view](parts/view.md) | writes `Now.md` and holds your settings |
| [guard](parts/guard.md) | refuses what could lose work or leak a password |
| [find](parts/find.md) | finds what was said or decided before |
| [engine](parts/engine.md) | is the only part that talks to OpenCode |
| [deploy](parts/deploy.md) | puts the kit in, renews it, takes it out |

**They share small files** in `.work/`, one folder per job. No server, no database of their own. So a restart loses nothing: the next tick reads the files and goes on.

Next: [branch](parts/branch.md), the part that everything else serves.
