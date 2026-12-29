---
kind: start
kit: core
order: 4
answers: What is the core made of?
---
# The parts of the core

**Nine parts do the work, each with one job. You touch only two of them: `Now.md` ([view](parts/view.md)) and the chat.** More parts [help them](#parts-that-help) and come one after the other.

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
| [gate](parts/gate.md) | runs your tests on each job and on `main`, and publishes what passed |
| [tick](parts/tick.md) | does what is due, by itself |
| [view](parts/view.md) | writes `Now.md` and holds your settings |
| [guard](parts/guard.md) | refuses what could lose work or leak a password |
| [find](parts/find.md) | finds what was said or decided before |
| [engine](parts/engine.md) | is the only part that talks to OpenCode |
| [deploy](parts/deploy.md) | puts the kit in, renews it, takes it out |

## Parts that help

Each comes with an update; one with a link here has a page of its own, like the nine. Is one in your version? `kit --help` names the commands that are `not built`. An agent that meets one goes on without it.

| Part | Commands | What it is for |
|---|---|---|
| [lookup](parts/lookup.md) | `kit map`, `kit who`, `kit grep`, `kit section`, `kit tail`, `kit test` | agents find code and run tests with short answers, so a chat stays cheap |
| [plan](parts/plan.md) | `kit plan`, `kit decide` | your wishes in order, a written plan for the big ones, and what you decided |
| [lesson](parts/lesson.md) | `kit lesson` | what went wrong is written down and can be looked up; it is no rule |
| [restart](parts/restart.md) | `kit restart` | OpenCode is restarted, and everybody goes on where they stood |
| [app](parts/app.md) | `kit app` | your app restarts by itself after a merge, off until the project says how it starts |
| [pulls](parts/pulls.md) | `kit pulls` | changes that other people offer on GitHub: each is told in plain words, and taken only when you say so |
| [walk](parts/walk.md) | `kit walk` | the steps you are asked to try are tried in a browser first, off until the project says how |
| [preview](parts/preview.md) | `kit preview` | you open work that is not merged yet, at its own address, once the project says how a second copy of your app starts |
| design | `kit design` | the collected rules of good looks, for whoever designs a screen |
| [pictures](parts/pictures.md) | `kit pictures` | a look is measured: what overlaps, what jumps, what is hard to read |
| pack | `kit pack` | a reviewer gets the change, its tests and the last run in one file |
| prove | `kit prove` | each new test is run on the code before and after the change |
| follow | `kit follow` | a second computer gets what is merged, off until you name one |
| warm | `kit warm` | a builder in review is kept in the cache, so going on with it costs little |
| [docs](parts/docs.md) | `kit docs` | broken links and docs that grew too big are named before the merge, once you have it set up |
| vault | `kit vault` | your docs as an Obsidian vault |
| [relate](parts/relate.md) | `kit relate` | what belongs to what in your project |
| [tally](parts/tally.md) | `kit tally` | what the work took: time, cost for each role, and an estimate for the next job |
| [habits](parts/habits.md) | `kit habits` | what the agents waste or do again and again, and what would help |
| [watch](parts/watch.md) | `kit watch` | what stands still is said by itself, and what you set aside comes back on its day |

## Where they keep things

**They share small files** in `.work/`, one folder per job. No server, and no database but two search indexes that are built again when they are gone. So a restart loses nothing: the next tick reads the files and goes on.

Next: [branch](parts/branch.md), the part that everything else serves.
