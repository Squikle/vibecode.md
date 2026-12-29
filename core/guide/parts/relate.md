---
kind: part
kit: core
order: 12
answers: What does relate do, and what do I see when it goes wrong?
does: Knows what belongs to what
trouble: It names the wrong things, or a check says FAULT
---
# relate

**A map of your project, so an agent starts at the right files and misses less of what a change touches.**

## What it does for you

- **One question, one short answer:** which plans, decisions, files and tests belong to a job, and which lines to read.
- **It keeps itself up to date.** It reads your docs, your code and what each merge changed.
- **It learns.** What a job changed belongs to it from then on.
- **It never guesses.** If a word fits several things, it lists them.
- **It costs no model.** It is plain code on your machine.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `nothing here is called ...` | no job, file or module has that name. Ask with another word |
| `FAULT ...` from `kit relate check` | a plan names something that is gone. An agent can correct the line it names |
| Two things are linked that have nothing to do with each other | `kit relate review` lists what it learned. `kit relate review --undo <pair>` takes one back for good |
| Odd answers | you delete `.work/kit/relate.sqlite`; no agent may delete there. It is built again at the next question |

**You can use it too:** `kit relate <a word>` in a terminal answers "what hangs on this?".

**Works with:** [find](find.md) searches what was said, this knows what belongs together. [branch](branch.md) makes the merges that it learns from.

**All details:** [README of relate](../../relate/README.md)
