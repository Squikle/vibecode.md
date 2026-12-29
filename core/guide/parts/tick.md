---
kind: part
kit: core
order: 4
answers: What does tick do, and what do I see when it goes wrong?
does: Does what is due, by itself
trouble: Nothing moves any more
---
# tick

**The clock of the kit. It looks at every job, does the next step, and stops what failed twice. No model runs in it.**

## What it does for you

- **It runs right after each step,** and every 5 minutes as a safety net.
- **It moves work on:** starts jobs, sends red tests back, merges, tests `main`, cleans up.
- **It reminds once.** An agent that ends its turn before its step is done gets one message. If that does not help, the job stops and the coordinator is told.
- **Your stop holds.** Press stop in an agent's chat, and its job stands until you write there or tell the coordinator to go on.
- **It watches your messages too.** One without a reply is reminded once, then stands in `Now.md`.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| You just put the kit in | all its rules are off. Switch them on: [Start here](../start-here.md), "Switch it on" |
| The clock is dead | the date in the first line of `Now.md` has passed. After 15 minutes your next message in a chat also brings a line `TICK DEAD`. Run `kit tick once`; it says what is wrong |
| The clock dies again and again, and `kit tick once` finds nothing wrong | does `shell` in OpenCode's own settings name `cmd`? The clock cannot run there. Name PowerShell or Git's bash, or take the line out, then say "restart OpenCode" |
| `TICK DEAD` says that the kit in `.vibecode` differs from its last commit | the timer starts it only as it was committed there, for a pull may have changed it. Only you can say whose change it is; an agent asks you. Yours: ask your own `build` chat to commit it in `.vibecode`, with `VIBECODE_MAIN=1` set for that one command. Not yours: tell the coordinator to take it back. Only then run `kit tick once`: it says whether your project's own git holds files in `.vibecode` too, and how to take them out |
| OpenCode is closed | no agent works and no message is sent. Nothing counts as failed; it goes on when OpenCode runs |
| A job was stopped | it stands under **Stuck**. The coordinator ends the stop when the cause is gone; one that you stopped waits for your word |

**To pause everything:** `kit tick mode all off`. Agents that are at work finish their turn, and nothing new starts.

**Works with:** [branch](branch.md) and [gate](gate.md) do the steps it orders, [view](view.md) shows the result, [engine](engine.md) keeps its timer.

**All details:** [README of tick](../../tick/README.md)
