---
kind: part
kit: core
order: 9
answers: What does deploy do, and what do I see when it goes wrong?
does: Puts the kit in, renews it, takes it out
trouble: A file is in its way, or the copy was changed by hand
---
# deploy

**One command puts the kit into a project, the same command renews it, and one takes it out again.**

## What it does for you

- **Each project has its own copy,** in the hidden folder `.vibecode/`, with the plans, records and jobs. Your git does not see it: all it gets is one line in `.git/info/exclude`.
- **It looks before it writes.** With `--dry-run` it writes nothing at all.
- **It never replaces a file of yours.** One in its way is named, and it stops.
- **An update is a job like any other:** tested and reviewed first, then merged.
- **Your own OpenCode setup stays out.** Your plug-ins, skills, tool servers and rule files work everywhere else as before, but not in this project's chats. It names them, and one line in `.kit/kit.json` brings one back: [`let_in`](settings.md). Vibecode's own `/todo`, `/pacer` and `/polish` work here too, once `vibecode addons` has installed them.
- **To take it out** end its timer (`--remove`). All that landed in your project stays. The plans, reports and open jobs lie in the folder `.vibecode`: save what you want to keep, then delete it. `.vibecode-empty` in your home folder is empty and serves all projects: it goes with the last one.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| "not the kit's, and in its way" | the named files may be yours, so an agent asks you before it moves or renames them; then run it again |
| "does not come after the one there" | your clone of vibecode is older than the project's copy: bring it up to date |
| Cut off half way | run the same command again |
| "no words of the owner" after `--from` | that kit is no commit on a branch or tag of your own clone, so it may be a stranger's, and it runs at once. If you want it, say so in the chat: the agent quotes you with `--words` |
| `KIT edited` | someone changed the copy by hand. Changes belong into the kit itself |
| The way back is refused | it names the open edits or the open job that block it. Nothing was changed |

## You come from the older kit

The project's coordinator moves it, by a page: [move a project](../move.md).

**Works with:** [gate](gate.md) tests an update, [tick](tick.md) is switched on after the first install. Commands: [Daily use](../daily-use.md).

**All details:** [README of deploy](../../deploy/README.md)
