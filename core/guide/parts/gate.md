---
kind: part
kit: core
order: 3
answers: What does gate do, and what do I see when it goes wrong?
does: Runs your tests on each job and on main, and publishes what passed
trouble: Tests are red, or could not run
---
# gate

**Your tests run on the job's own commit, in a clean copy, so "works on my side" does not count.**

## What it does for you

- **It runs your own command,** the one in `.kit/ci.json`.
- **A red test runs again alone.** So a shaky test is told apart from a broken one.
- **After each merge it tests `main` as a whole,** because two good jobs can still break each other. If another job landed in between, this is the first time the two are tested together.
- **It publishes** a tested version to your server: when you say `ship it`, or by itself if you set that.
- **It repeats no work:** a part whose files did not change keeps its result.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| Tests of a job are red | the builder gets the log and fixes it. You see "the tests failed, being fixed" |
| Tests of `main` are red | **Stuck** says so. Finished jobs wait until it is mended; the coordinator starts a job for it |
| No tests are named | nothing can pass. Tell the coordinator which command runs them, or that there are none yet: [step 4](../start-here.md) |
| The run broke off | it starts again once by itself |

**Good to know:** the gate is only as good as your tests. In a part with `paths` set, a change outside them is not tested by that part: see [Known faults](../known-faults.md), number 5.

**Works with:** [branch](branch.md) asks for the run, [tick](tick.md) reads the result. All words and settings: [REFERENCE](../../gate/REFERENCE.md).

**All details:** [README of gate](../../gate/README.md)
