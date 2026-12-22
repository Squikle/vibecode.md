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
- **It checks your words:** when an agent says "the owner agreed", this part looks it up.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| OpenCode is closed | nothing new starts. `Now.md` can still be written, but not who is at work |
| OpenCode was updated and agents act strangely | there is a check by hand for this case, about 3 minutes and free: see `by_hand.py` in the README |
| An agent broke off | `Now.md` says that it failed or is silent, and since when |

**OpenCode only, today.** This is the part that another coding tool would need its own version of.

**Works with:** [tick](tick.md) and [roles](roles.md) use it all the time, [find](find.md) reads old chats through it.

**All details:** [README of engine](../../../core/engine/README.md)
