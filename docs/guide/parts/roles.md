---
kind: part
kit: core
order: 1
answers: What does roles do, and what do I see when it goes wrong?
does: Says who works for you, on which model, with which rights
trouble: A model is missing or the wrong one is used
---
# roles

**Three roles work for you: a coordinator you talk to, a builder, and a reviewer who did not build it.**

## What it does for you

- **The coordinator** turns your wish into a job, and decides when something is stuck. It writes no code.
- **The builder** builds one job in its own copy of the project.
- **The reviewer** reads the finished change with fresh eyes. It may not change it.
- **A new chat opens on the coordinator,** so you only have to type.
- **You set the ceiling:** no agent starts on a stronger model than the one you allow (`Strongest model` in [the settings](../daily-use.md)).

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| OpenCode does not have the model | the job does not start, and it stands under **Stuck**. Nothing weaker is taken in secret. Name the model's id under `models` in `.kit/kit.json` |
| The chat runs on another effort than you expect | the line under the input shows the real one. What you once picked by hand for a model wins |
| Someone claims you said yes | the kit looks for your exact words in your own chats, and refuses when they are not there |

**Your own changes** go into `.kit/kit.json`: another effort, a weaker model, a banned command, a role of your own. A project can only make a role stricter, never freer.

**Works with:** [engine](engine.md) starts the sessions, [guard](guard.md) enforces the rights, [tick](tick.md) decides when.

**All details:** [README of roles](../../../core/roles/README.md)
