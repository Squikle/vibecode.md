---
kind: part
kit: core
order: 1
answers: What does roles do, and what do I see when it goes wrong?
does: Says who works for you, on which model, with which rights
trouble: A model is missing or the wrong one is used
---
# roles

**You talk to a coordinator. It hands each piece of work to the role that is made for it, and nobody checks their own work.**

## What it does for you

- **The coordinator** turns your wish into a job, and decides when something is stuck. It writes no code.
- **The builder** builds one job in its own copy of the project.
- **The reviewer** reads the finished change with fresh eyes. It may not change it.
- **For a big wish** the product lead plans, an architect says how it is built, a designer how it looks, and a fresh reader checks the plan. They start only when you ask, or in a chat you open with one of them (`/agents`).
- **For the rest** there are a librarian for the docs, a researcher, an auditor, and a hand for side jobs. A cheap helper does the long reading for all of them.
- **The security role** tries to break in: can a web page, a foreign package or a fooled agent get at your files and keys? It looks at each change of a guard and at each new way in for foreign text. Ask it yourself in a chat of its own (`/agents`, then `security`).
- **You say which model a role runs on:** "auditor on Opus", or "pictures of the designer on Sonnet". The coordinator writes it down with your words.
- **Nobody is forgotten:** a role that stops without its result is told to whoever started it.
- **The vibecode expert** answers how and why vibecode works, and plans a change to it. It builds nothing. [How to ask it](../daily-use.md#ask-about-vibecode-itself).
- **A new chat opens on the coordinator,** so you only have to type.
- **You set the ceiling:** nobody starts on a stronger model than the one you allow (`Strongest model` in [the settings](../daily-use.md)). Only a chat that you open yourself keeps the model you see in it.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| OpenCode does not have the model | the nearest one of the same provider that costs no more stands in, and the chat and the page name both. At a subscription it may count up to 25 % more, and that is said too. When there is none, the job does not start and you are asked. Name the model's id under `models` in `.kit/kit.json` |
| The chat runs on another effort than you expect | the line under the input shows the real one. What you once picked by hand for a model wins |
| Two of your words disagree: a role on a strong model, and a lower ceiling | the start is refused, and you see both of your words |
| Someone claims you said yes | where a command wants your words, the kit looks for exactly these in your own chats, and refuses when they are not there. What one agent only tells another is not checked: [Known faults](../known-faults.md), number 9. A role that starts on your word is shown your whole message, what it answers and what you wrote after it |

**Your own changes** go into `.kit/kit.json`: another effort, a weaker model, a banned command, a role of your own. A project can only make a role stricter, never freer.

**Works with:** [engine](engine.md) starts the sessions, [guard](guard.md) enforces the rights, [tick](tick.md) decides when.

**All details:** [README of roles](../../roles/README.md)
