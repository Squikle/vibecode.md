---
kind: part
kit: core
order: 11
answers: What does docs do, and what do I see when it goes wrong?
does: Names docs that rot before anybody stumbles over them
trouble: A job is stopped for a link
---
# docs

**A dead link, a broken table, a doc that grew too big: each is named with its file and line.**

## What it does for you

- **Only new faults stop a job.** What was wrong before stands in the list as `was there` and stops nothing. Nor does a doc that is too big: it is told as `over`.
- **It says what it did not look at:** web addresses, files it could not read, limits nobody set. So "ok" never means more than it saw.
- **It explains your settings:** `kit docs settings` lists each one, what it does and what it is in your project. Passwords and keys are never shown.
- **It costs no model** and changes no file.

## Set it up

Tell the coordinator what you want; it enters both by a small job. By hand you cannot commit these files.

1. Each job is checked before its merge. This goes into `parts` in `.kit/ci.json`:
   `{"name": "docs", "cmd": "python3 -I -X utf8 tools/kit/kit.py docs check", "paths": ["*"], "light": true}`
2. Limits, if you want any, go into `.kit/docs.json`. `kit docs --help` shows its form, `kit docs sizes` how big your docs are now.

## When it goes wrong

| What you see | What to do |
|---|---|
| `NEW docs/a.md:12: ... no file` | the link leads nowhere: mend it, or bring the file back |
| `this row has 3 cells, its header 2` | a `\|` too many: inside backticks it parts cells too, so write `\\|` |
| `is never closed` | a block of code or a comment without its end hides all text below it |
| `over ... its limit is 30 KB` | nothing is stopped. Move the old parts to another file, and leave a link |
| `no line in docs/ARCHITECTURE.md` | a new source file: say there in one line what it is for |
| `told ... which is gone here` | a doc names a file that this job moved or took away: correct it, or leave it if it tells of old times |

**Works with:** [gate](gate.md) runs it before a merge, if you name it there.

**All details:** [README of docs](../../docs/README.md)
