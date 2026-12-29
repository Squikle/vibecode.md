---
kind: part
kit: core
order: 7
answers: What does find do, and what do I see when it goes wrong?
does: Finds what was said or decided before
trouble: It finds nothing, or not everything
---
# find

**A search through your old chats, docs and reports, so nobody asks you twice.**

## What it does for you

- **Agents look here first** before they ask you or research something again.
- **Your words count most.** At an equal match, what you said stands above what an agent said.
- **It costs no model.** It is a plain word search on your machine.
- **Passwords are hidden** before anything is stored, where a word beside them gives them away.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `NOTHING FOUND` | all that it reads was searched and nothing fits; it reads no output of tools and no large or secret file. Try other words: it matches words, not meaning |
| `NOT READ` | a part could not be read, so something may be missing |
| Odd results | you delete `.work/kit/find.sqlite`; no agent may delete there. It is built again at the next search |

**Not perfect at hiding:** a password written without the word "password" near it is not recognised. Do not paste any into a chat.

**Works with:** [engine](engine.md) hands it the chats, [roles](roles.md) are told to use it.

**All details:** [README of find](../../find/README.md)
