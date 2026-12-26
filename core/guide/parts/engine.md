---
kind: part
kit: core
order: 8
answers: What does engine do, and what do I see when it goes wrong?
does: Is the only part that talks to OpenCode
trouble: OpenCode is closed or changed after an update
---
# engine

**The one place that knows OpenCode. It starts agents, passes messages and sees who is at work.**

## What it does for you

- **One place to mend** when OpenCode changes, and one place to add another tool some day.
- **It only reads** OpenCode's own database. Every change goes the official way.
- **It keeps the clock's timer** inside OpenCode.
- **It looks your words up:** where a command wants your yes, the agent has to quote you, and this part looks for the quote in your chats. What one agent only tells another is not checked: [Known faults](../known-faults.md), number 9.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| OpenCode is closed | nothing new starts. `Now.md` can still be written, but not who is at work |
| OpenCode has an update | first let it be tried: `update_check.py` in the README, about 5 minutes and free. It says "safe to update" or what breaks, and leaves your OpenCode as it is |
| OpenCode was updated and agents act strangely | the same check without a version tries the installed one |
| An agent broke off | `Now.md` says that it failed or is silent, and since when |

**OpenCode only, today.** This is the part that another coding tool would need its own version of.

**Works with:** [tick](tick.md) and [roles](roles.md) use it all the time, [find](find.md) reads old chats through it.

**All details:** [README of engine](../../engine/README.md)
