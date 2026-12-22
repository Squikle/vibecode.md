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

- **Each project has its own copy,** in `tools/kit/`. A change to the kit never surprises a running project.
- **It looks before it writes.** With `--dry-run` it writes nothing at all.
- **It never replaces a file of yours.** One in its way is named, and it stops.
- **An update is a job like any other:** tested first, then merged.
- **The way back is one commit.** Your later work and all reports stay.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| "not the kit's, and in its way" | move or rename the named files, then run it again |
| Cut off half way | run the same command again |
| `KIT edited` | someone changed the copy by hand. Changes belong into the kit itself |
| The way back is refused | it names the open edits or the open job that block it. Nothing was changed |

## Before you leave the older kit

1. **Set the tag first,** before you remove anything of the older kit:
   ```
   git tag before-core
   ```
2. Clear away what is in the way, then put the core in.
3. Taking the core out later brings the project back to that tag's kit.

Set too late, the older kit does not come back by itself. The command notices most of these cases and names the commit to use.

**Works with:** [gate](gate.md) tests an update, [tick](tick.md) is switched on after the first install. Commands: [Daily use](../daily-use.md).

**All details:** [README of deploy](../../../core/deploy/README.md)
