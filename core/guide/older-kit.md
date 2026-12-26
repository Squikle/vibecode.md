---
kind: start
kit: older
order: 5
answers: What is the older kit, how do I start it, and how do I move a project away from it?
---
# The older kit

**A whole team of agents for one project: some plan, some build, some check. You talk to the coordinator. It runs in OpenCode.**

Take it when you want tests at night; they run once a timer is set up for them. It is bigger than [the new core](what-changed.md): more roles, more documents, more to read.

## How a wish travels

```mermaid
flowchart LR
  You(["You"]) --> C["Coordinator"]
  C -- "big wish" --> P["Product lead<br/>what and why"]
  P --> A["Architect<br/>how"]
  A --> V["Plan reviewer<br/>does the plan match your words?"]
  V --> C
  C -- "small wish, or a ready plan" --> B["Builders<br/>each in its own copy"]
  B --> R["Reviewer"]
  R -- "changes" --> B
  R -- "good" --> M["Tests, then into main"]
```

## Who works for you

| Role | Does |
|---|---|
| **Coordinator** | takes your words, keeps the order of work, starts the others, merges |
| **Product lead** | turns a big wish into a plan |
| **Pre-groomer** | digs into one heavy task for the product lead |
| **Architect** | decides how it is built, keeps the code in shape |
| **Plan reviewer** | checks the plan against your words |
| **Builder** (also called executor or lane) | builds one job in its own copy |
| **Reviewer** | checks the finished change |
| **Integrator** | steps in when a merge does not go through |
| **Librarian** | keeps the documents short and free of contradictions |
| **Designer** | the look, when you ask |
| **Researcher** | answers a bigger question, when asked |
| **Helper** | a cheap model that looks something up |

You start only two of them yourself: the coordinator, and the product lead when you want to plan.

**Fewer hands are possible.** At the set-up you pick a size, from one builder alone up to six at once. The small sizes have no coordinator session.

## Start it

- **`vibecode`** in a terminal: asks which project, updates the kit's files there, and opens the chat. Put this command in once: [the main README](https://github.com/Squikle/vibecode.md/blob/main/README.md).
- **`vibecode --env opencode`** in a new folder: sets this kit up there. Without `--env` it would be [new vibecode](start-here.md).
- **`/vibecode`** in a new OpenCode chat: sets up a new project. It asks two questions and offers three sizes.
- **`/vibecode lite`** for a project that has code already: one small hidden file, no documents.

| Command | For |
|---|---|
| `vibecode` | open a project |
| `vibecode --env opencode` | open this folder without a question, or set the older kit up in it |
| `vibecode switch opencode` | bring a coordinator that worked in another tool over to OpenCode |
| `vibecode status` | who works where, and what is missing |
| `vibecode update` | get the newest kit |

In a chat, each role has a command. The ones you need: `/coordinator`, `/product`, `/ask`, `/catchup` (after days away), `/digest` (the project in numbers).

## Move a project to new vibecode

**The project's own coordinator does it, by a page: [move a project](move.md).** Ask it for that. New vibecode lies in one hidden folder, `.vibecode`; the older kit's files leave the project in one commit, after tests and a review. The new kit works in OpenCode only.

- **What stays yours:** the code, `README`, architecture and pages for people. The plans, the backlog and the lessons go into the hidden folder.
- **There is no command back.** The old files stay in git, and the old `.work/` stays where it is until you say it may go.

## What goes wrong, and what you see

- **The coordinator falls asleep.** Finished work then waits, because it is the one that passes it on. Write to it, or start a new chat with `/coordinator`.
- **An update leaves some files alone.** You had changed them. The kit's version lies in `.work/kit-upgrade/`, to be merged by hand.
- **A jump to a new main version** is not done by itself. `vibecode` prints the line that does it.

**All details:** [the main README](https://github.com/Squikle/vibecode.md/blob/main/README.md), [its planning side](https://github.com/Squikle/vibecode.md/blob/main/skills/vibecode/knowledge-and-roles.md), [its vault](https://github.com/Squikle/vibecode.md/blob/main/skills/vibecode/vault.md), [every tool](https://github.com/Squikle/vibecode.md/blob/main/docs/workflow/tools.md).
