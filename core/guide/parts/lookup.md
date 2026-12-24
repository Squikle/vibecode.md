---
kind: part
kit: core
order: 20
answers: What does lookup do, and what do I see when it goes wrong?
does: Finds code and runs a test, with short answers
trouble: A test tool says red though no test failed
---
# lookup

**Agents find code and run tests with short answers, so a chat stays cheap and has room for the work.**

## What it does for you

- **An agent reads less.** It asks what a file holds, or who uses a function, and then reads only those lines.
- **One section, not the whole doc.** Long docs are read by heading.
- **A test answers in a few lines:** what is red, and why.
- **No green without a test.** If no test ran, or the run broke off, it says red.
- **Nothing is left out in silence.** A cut answer says how much is missing.
- **It costs no model.** It is plain code on your machine.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `no hits` | the word is in no text file of the project. Files that git ignores and a repository inside the project are not searched |
| `RED: no test ran` | the file holds no test, or no test names the file you gave. Name a test file |
| `not known as a pass: ...` | the test tool said a word that this part does not know, so it does not call the run green. Read the log |
| `ERROR (exit 0, it broke off)` | something ended the tests in the middle. Run them again; look at the test that was on |
| `a run that began has no end of its own: ...` | a log holds several runs, and one of them broke off. Run that one again |
| `cannot tell, look at <log>: ...` | the log is from a tool that this part cannot read. Read it yourself |
| `NEW` behind a red test | it is not on your list of known red tests, so it is a new fault |
| Your tests are not Python | it cannot run them, but it reads their result: `kit test --log <report>` |

**You can use it too:** `kit who <name>` in a terminal answers "where is this used?".

**Works with:** [gate](gate.md) has the list of known red tests, [find](find.md) searches chats and docs instead of code.

**All details:** [README of lookup](../../lookup/README.md)
