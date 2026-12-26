---
kind: part
kit: core
order: 2
answers: What does branch do, and what do I see when it goes wrong?
does: Takes one job from its start into main
trouble: A job is stuck, waits, or cannot go in
---
# branch

**One job, one separate copy of the project, one clean step into `main`. Your own folder stays usable all the time.**

## What it does for you

- **A copy per job.** A half-built job never breaks what you are looking at.
- **A line.** When all builders are busy, or two jobs touch the same files, the next one waits and starts by itself.
- **Nothing goes in unchecked:** your tests are green, the review says ready, and the report has a line for each old test that is gone. The chat tells you which, and why.
- **All or nothing.** A merge that is cut off is finished or undone by the next one.
- **It cleans up** the copy after the merge. The report stays in `.work/`.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| Your own open edit is in a file the job changes | `Now.md` says it is held up and names the file. Commit it or move it away |
| Two jobs clash | the builder gets it back and fixes it. You do nothing |
| Red tests or a bad review, twice | the job stands under **Stuck** and the coordinator decides |
| You no longer want a job | say so in the chat. What was committed is kept in the job's record, so the chat can get it back |

**One known fault lives here:** an edit you save in the very moment of a merge can get lost with some editors. See [Known faults](../known-faults.md), number 2.

**Works with:** [gate](gate.md) tests the job, [guard](guard.md) says whether a review is needed, [tick](tick.md) gives the go.

**All details:** [README of branch](../../branch/README.md)
