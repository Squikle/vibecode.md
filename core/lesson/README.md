# `lesson`: what went wrong once, written down to be looked up

**No agent is told a lesson at its start or at its hand-in: it is a record and no rule.** A rule comes only by the owner's yes.

For agents, and for who changes this part. For the owner: [Lessons](../guide/parts/lesson.md).

## Commands

| Command | What it does |
|---|---|
| `kit lesson add "<rule>" --act <act>[:<role>] [--guard "<check>"] [--from "<where>"]` | files it under the next number. One that says the same as an older one is refused with that number; `--new` files it all the same |
| `kit lesson for <act>[:<role>]` | every lesson with that tag, the most repeated first |
| `kit lesson for <act>[:<role>] --job <id>` or `--about "<text>"` | at most 3 that fit the job, also untagged ones, and at most 2 tagged ones that came back; the last line says how many more have that tag |
| `kit lesson again <id> --why "<why>" [--guard "<new check>"]` | the count goes up. Without the reason why its check missed it is refused |
| `kit lesson guard <id> "<check>"` | the check that holds it from now on; the one before stays readable |
| `kit lesson tag <ids> --act <act>[:<role>]` | gives lessons their act, such as `L4 L7-9` |
| `kit lesson owed [--all]` | the 12 without a check that came back most; `--all`: each one that no check holds. It asks git, so it never belongs in a tick |
| `kit lesson check` | a lesson without an act, a number twice, a `lesson candidate: <rule> \| check: <check>` in a report or review that nobody filed, a private list that git sees, a list in the place nobody reads. Exit 1 when it names one |
| `kit lesson decline "<candidate>" "<why>"` | a candidate that is no lesson: its first 60 letters without signs, as `check` prints the command |
| `kit lesson take <file>... [--act <act>]` | lessons kept in another file |

**Acts:** `start` (starting or merging work), `build`, `review`, `plan`, `design`, `docs`, `answer` (a reply to the owner). `build` is for each role that builds, `build:builder` only for the builder. The older kit's `spawn`, `merge` and `pace` are read as `start`.

## What counts as a check

`owed` looks on `main`, never in a branch.

| In the guard's text | It holds when |
|---|---|
| `` `tools/a.py` ``, `` `tools/a.py:20` `` | the file is there and has that line |
| `` `tools/a.py:20` `refuse_cold` `` | the word stands within 20 lines of it |
| `test_name`, `` `WATCH[key]` `` | the code has it. A doc does not count |
| `` `a.py prune` ``, `` `kit gate` `` | the file has that word in quotes; the kit has that command |
| `` batch `id` ``, `fixed-by id` | it was merged |
| `` commit `sha` `` | it is on `main` |
| `lesson 12's guard` in a line of code | always, whatever the text says |

With `owed` or `to-do` in the text a file is only where the check will go. A guard of words, or in a doc, is owed as soon as the mistake came back.

A lesson came back when it was counted up, or when later lessons name its number. The larger of the two counts.

## Files

- `.work/LESSONS.md` of the main checkout: private, one for all lanes, never in git. Each write asks git first: when it has the list, or does not ignore the whole of `.work/`, nothing is written, and the one line says what to do. The same when git gives no answer or `.work` is a link. Its form is `## L<n>. [<acts>] <rule>` and lines such as `- Guard:`. It has no size limit: it is searched, never read whole.
- `.work/.LESSONS.before/`: the last 10 states, one more with each change. To go back, copy one over the list. Who deletes `.work` deletes the list and these states.
- `"lessons": "docs"` in `.kit/kit.json`: the list is `LESSONS.md` in the docs folder, and each lane commits what it files. After a change of this line, `kit lesson check` names what the list left behind knows and this one does not, a lesson or a newer count, check, act or note, and the `take` that brings it over. `for`, `add` and `owed` say the same.
- `.work/kit/lesson.json`: the last number given out, so that two lanes never take the same.

| File | Its job |
|---|---|
| `rules.py` | the list: read, choose, file, count, check, take |
| `fit.py` | which lessons fit a job, by rare words and names in code |
| `guards.py` | does a check stand on `main` |
| `take.py` | reads the forms of other lists |
| `both.py` | two lists side by side: is a lesson here already, and what does its copy know that this one does not |

**For other parts:** `lesson.rules.told(act, role=None, about="") -> [lines]` and `lesson.rules.owed() -> [lines]`. No list gives `[]`.

## Taking a list over

- A line with several numbers is one lesson; the others are under `Also`, and `again` finds it by each of them.
- A line that says more of an earlier number joins that lesson. `Repeats 12` raises its count.
- A note in a label stays: `Rule (sharper now): Two` becomes `Two (sharper now)`.
- A table with more columns than a number and a reason is refused with its line.
- A number that another lesson has here already becomes a new one, and the command says which.
- **Here already** is only: the same rule with the same story, word for word; or, between the list's two places (`.work/` and docs), the number it had there, the same `Filed` line and at least one word of the rule in common. Then its wording here stays, and the command names it.
  The `Filed` line is asked for because each computer has a private list of its own that begins at L1. Without one, a lesson reworded in one place is filed once more.
- **All else is filed as new and named.** A lesson twice in the list is seen, one mixed into another is lost. The same rule with another story keeps its own number, with a line `Same rule as: L5`. Two made one by hand come back once: take the second out of the other file too.
- **What only the file knows comes over:** a note, a check, acts, and each repeat. `again` leaves a `Missed` line, so what was counted in both places is added up and nothing is counted twice. The same reason on the same day in both places counts once: it looks like a copy.
- **A number that stands twice in the list here** stops the command, and the one line says where. Give the second one the next free number first.
- **Changed on both sides:** the check here stays and the other one is under `Guard before`, the acts are those of both, and the command names the lesson.
- **A `docs/LESSONS.md` that is no list of mistakes,** such as a course with numbered lines: `check` names it each time.
  With another name for that file, such as `docs/COURSE.md`, it ends: ask the owner, for it is the project's. Do not take it over, and do not set `"lessons": "docs"`: the course would become the list.
- What looks like a password or key becomes `<masked>`, and its lesson is named. `The last pass: green` is a sentence and stays. So does a password of letters only behind `pass:`, so read the list before it goes into git.
