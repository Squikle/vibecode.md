---
kind: part
kit: core
order: 10
answers: What does plan do, and what do I see when it goes wrong?
does: Keeps your wishes in your order, and what you decided
trouble: A wish does not start, or stands in the wrong place
---
# plan

**Your wishes stand in one list, in the order you want. What you said about them is kept word for word.**

## What it does for you

- **You say "this first", "later" or "drop it" in the chat.** The coordinator moves the wish in the same turn and keeps your words with it.
- **Nobody moves it back.** The coordinator cannot put a wish against your word, and a check finds one that moved by another way.
- **What you dropped stays dropped,** until you ask for it again.
- **Your newest word counts.** An older message of yours about the same wish changes nothing any more, and words that you never wrote are refused.
- **A "yes" counts for the wish that the question named,** by its title, also days later, until you write something newer about it.
- **Nobody can quote half of what you said.** Your whole message is kept, with its "not", and the question before it.
- **What you decided binds later jobs.** Each job can look up the decisions about its files.
- **A big plan is checked against your words first.** Until then none of its wishes starts.
- **A wish that nobody has planned for a week** is named, so it is not forgotten.

Where you read it: `docs/BACKLOG.md` has the list, `docs/log/order.md` your words on the order, `docs/DECISIONS.md` what you decided. Each file appears when it is first needed.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| A wish does not start | `kit plan next` names the reason: it waits for another wish, for its plan, or for a review |
| `needs grooming` | it is only a title so far. Ask for a plan, or say that it may start as it is |
| "neither their message nor what it answers names ..." | the question before your "yes" did not name the wish. The agent asks once more, by its title |
| "these words of the owner were not found" | you wrote them in another program, or not at all. If it goes against no word of yours, the coordinator may still move the wish, as its own move and not as your word, unless the wish is on hold for your yes |
| `look: ...` | the wish is ready, but its status has a remark that no code can judge. The coordinator reads it and clears it |
| `WRONG` in `kit plan check` | a wish stands against your word, or its spec is missing. Tell the coordinator |
| `not committed` | there were open edits in that file. They are still there. Whoever made them reads them, then runs the printed command; an agent that did not make them asks the owner first |

**Not perfect:**

- A wait in plain words, such as "after the holidays", holds the wish until somebody changes it. No code can judge it.
- The first line of your message goes into `docs/log/order.md`, all of it into the plan of a wish that is made from it, and git keeps both. If you paste something private, do it in a message of its own.
- "Do the search first" does not name a wish that is called just "Search". The agent asks which one you mean, or moves it as its own move.

**Works with:** [branch](branch.md) builds a wish and merges it, [view](view.md) shows what is at work.

**All details:** [README of plan](../../plan/README.md)
