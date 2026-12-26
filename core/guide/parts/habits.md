---
kind: part
kit: core
order: 19
answers: What does habits do, and what do I see when it goes wrong?
does: Names what the agents waste, before you see it
trouble: It says none, or the same line does not come again
---
# habits

**It sees what your agents waste or do again and again, and says what would help. You need not find it yourself.**

## What it does for you

- **What is wasted?** `kit habits` prints at most ten lines: who, how often, one example, and what to do. A line comes once, and again only when it happens twice as often.
- **What is done by hand each time?** Once a day `kit habits` looks for it too, and your coordinator hears of the three dearest without asking, each once. `kit habits routines` lists all, the dearest first. That is where a command would help.
- **Is a rule of the kit wrong?** `kit habits refusals` shows a wall that agents get past minutes later. That is a fault of the kit.
- **Which code is odd?** `kit habits doubt` names places that two builders or more doubted.
- **Where did a chat's tokens go?** `kit habits chat <id>`.
- **It changes nothing and costs no model.** It proposes. You decide.

You need none of these commands by heart. Ask in your chat: "what do the agents waste?"

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `none` | nothing stood out in that time. Ask for more days: `--since 14d` |
| `told before and not grown` | you or your agent saw these lines already. `kit habits --all` shows them again |
| `WRONG?` beside a rule | agents get past that wall soon after. Report it to the makers of the kit |
| it takes half a minute, once a day a minute or two | it reads each call of a week. Once a day is enough |

**Works with:** [engine](engine.md) and [tally](tally.md) hand it the chats, [guard](guard.md) writes down what it refused.

**All details:** [README of habits](../../habits/README.md)
