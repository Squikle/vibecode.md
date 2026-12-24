---
kind: part
kit: core
order: 6
answers: What does guard do, and what do I see when it goes wrong?
does: Refuses what could lose work or leak a password
trouble: An agent is refused something harmless
---
# guard

**Every command of an agent is read before it runs. What it knows to lose work, leak a password or send something out is refused.**

## What it does for you

- **Work is safe:** no wiping of edits, no forced push, no deleting outside the agent's own copy.
- **`main` is safe:** code gets in only through a tested and reviewed job.
- **Secrets are hidden:** a key that a command prints does not show when the kit knows it or it looks like one, and no known login file is opened. A key typed in by hand or a renewed login can still show.
- **Nothing leaves your machine:** no message, no upload, no comment.
- **It says what needs a review.** Every change of yours does, a text too. Only an update of the kit itself goes in without a second one.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| An agent is refused | a line `gate: <why>; fix: <what to do>` in its chat. It takes the other way by itself |
| Something harmless is refused | it happens now and then. The agent finds another way. Tell the coordinator if it keeps coming |
| A guard does not load | `Now.md` names it under **Stuck**, and no new work starts. Restart OpenCode |
| You want to do it yourself | use your own terminal: [what is refused there](../daily-use.md#in-your-own-terminal). OpenCode's own `build` chat is freer too |

**What it is not:** a wall against someone who wants to get past it. It stops slips, not intent. A script can still delete files, and in rare cases an agent can still commit on `main` by accident: [Known faults](../known-faults.md), number 4.

**Works with:** [roles](roles.md) says who may do what, [branch](branch.md) is the way in that stays open.

**All details:** [README of guard](../../guard/README.md)
