---
kind: start
kit: core
order: 7
answers: What is broken today, and how do I stay clear of it?
checked: 3.0.0-beta.35
---
# Known faults

**Four faults are known in 3.0.0-beta.35. Only the first can cost you something you typed. Fixes for all four are in work.**

This is the only page that lists them. A fault that is fixed is taken out here and nowhere else.

## 1. An edit saved during a merge can get lost

- **When:** you save a file by hand in the very moment a finished job goes into `main`, and that job changes the same file. It needs a merge that is cut off or refused half way.
- **How likely:** rare, a matter of seconds. An edit that was saved before is seen, and the merge waits for it.
- **You see:** nothing. Your last change is just not in the file.
- **Stay clear:** commit your own edits soon. Do not work by hand on files that a job under **In line** or **Moving** changes.

## 2. An agent can still commit straight on `main`

- **When:** three rare ways of writing a git command get past the guard. They go back to the last branch, enter a folder that is gone, or make a second copy of `main`.
- **How likely:** rare, by accident only. The second is the likeliest: a mistyped folder.
- **You see:** a change in `main` that no job and no review stands behind. Small commits in `docs/` are normal, the coordinator makes those.
- **Stay clear:** look at `git log --first-parent main` now and then. Code there should come from a merge.

## 3. A green that is wrong

- **When:** you limited a test part to some folders (`paths` in `.kit/ci.json`), and the real cause of a red lies outside them. It is mended there, and the mending is taken back before anything was published. The gate may then use an old green.
- **How likely:** very rare. Without `paths` it cannot happen.
- **You see:** green, and it is not.
- **Stay clear:** leave `paths` out, or name every folder that the tests depend on.

## 4. "Try it" may name a folder that is gone

- **When:** the builder wrote "in the lane's folder" into its report. That folder is removed after the merge.
- **How likely:** it happened in both trials.
- **You see:** a line in `Now.md` that sends you to a folder that is not there.
- **Do this:** run the same command in your project's own folder.

## Smaller things seen in the trials

- **A browser is left running.** A builder that opened one for a look may not have closed it. End it by hand.
- **A chat runs on another effort than the kit asks for.** OpenCode remembers what you last picked by hand for that model, and that wins.
- **The way back and your own edits.** If you put an edit aside with `git stash` first, bringing it back can end in a conflict. The edit is still in the stash.

How a part behaves when things go wrong: [The parts](the-parts.md).
