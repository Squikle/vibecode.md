---
kind: part
kit: core
order: 17
answers: What does tally do, and what do I see when it goes wrong?
does: Counts what the work took, in money and time
trouble: A number is missing, or it says unknown
---
# tally

**Numbers instead of a feeling: what it cost, how long it takes, who is at work now.**

## What it does for you

- **What did it cost?** `kit tally cost` shows the money for each role, `kit tally days` the last days side by side.
- **When is it done?** `kit tally eta <job>` says how long a job takes here, small or big: it cannot know the size of yours. Under ten merges it says `no estimate`.
- **Who is at work?** `kit tally now` lists each agent with its topic, how full its chat is and what it has cost so far.
- **Is a role worth it?** `kit tally value` says `keep`, `trim`, `may go` or `unknown`. It only advises. You decide.
- **It costs no model.** It only counts, and it changes nothing.

You need none of these commands by heart. Ask in your chat: "what did today cost?"

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `NO PRICE` | the kit does not know what a model costs. Its requests are counted and named, and their money is in no sum. Tell your agent its price |
| `>= $5.00, 3 missing` | at least that much: three requests have no price or were cut off |
| `unknown` | there is too little to go by. That is an answer, not a fault |
| `may have ended` | an agent gave no sign of life and OpenCode did not answer. Is OpenCode running? |

**With a subscription** you do not pay these amounts. They show what the same work costs at list prices, so you can compare.

**Works with:** [engine](engine.md) hands it the chats, [roles](roles.md) hold the prices, [branch](branch.md) knows what was merged.

**All details:** [README of tally](../../tally/README.md)
