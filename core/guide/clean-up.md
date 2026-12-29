---
kind: start
kit: core
order: 8
answers: What piles up in a project, how do I see that it is finished, and how does it go?
---
# Clean up

**For the coordinator. `kit drop --dead` lists and deletes nothing. You judge each row; with `--go` the ones you did not keep back go.**

When: `kit batch` says `<n> dead lanes`, the disk gets full, or the owner asks.

## What piles up

| What | It is finished when | How it goes |
|---|---|---|
| the lane of a job of the kit | the job is merged, or the owner gave it up | `kit drop <id>`. After a merge it goes by itself |
| any other worktree, or a merged branch with none | its row says `GOES`, and you know whose it was | `kit drop --dead --go`, see below |
| a scratch folder outside the project | the job that made it is over, and you know which job that was | first look in it for a git repository with commits of its own. Then the owner deletes it: give them the path and the size |
| a file in `.work/kit/kept/`, when `kit batch` says of it `its record is gone` | `main` has that commit, or the owner does not want the work | look at the commit first: it may have been merged. The line ends by itself once `main` has it; else the owner deletes the file |
| old logs in `.work/ci/` | their commit is in `main`, and nobody asks about that run | the owner deletes them. Reports and reviews in `.work/<id>/` stay |

## How to go about it

1. Run `kit drop --dead`.
2. Read each `GOES` row. Do you know whose it was? If not, it stays: put its name behind `--keep`.
3. Let the rest go: `kit drop --dead --go --keep <name> <name>`. It looks at each once more, and uses no force. What brings each back is in `.work/kit/dead.log`.
4. A `LOOK` row never goes by itself. It says why. Settle that, then list again:

| The row says | What to do |
|---|---|
| `but not <files>`, `git ignores <files>` or `only a personal ignore list hides <files>` | work that is not committed, or a file such as `.env`: ask whose it is |
| `no branch holds <commit>` | wanted, or not known: `git branch <name> <commit>` keeps it |
| `it cannot be looked into: <why>` | git's reason stands behind it: leave it, and tell the owner |
| `not merged, and no commit for <n> days` | ask the owner: finish it, or give it up |
| `a branch with no commit of its own, so it may be a mark` | ask who made it. Nobody knows: leave it, it costs nothing |
| `its folder is not there`, `its folder is no worktree any more` | git's record of it may be the last that knows a commit: `git log -g worktrees/<name>/HEAD` shows them. One that no branch holds: `git branch <name> <commit>` keeps it, for git drops such a record by itself in time. Leave the record: the guard refuses `git worktree prune` |

5. Tell the owner in one line what went and what waits for them.

## Never

- **Never with force:** no `git worktree remove --force`, no `git branch -D`, no deleting of a worktree's folder by hand.
- **Never what is not saved:** changes that are not committed, commits that are not merged.
- **Never a worktree with submodules:** commits made in a submodule may be nowhere else, and this list does not look there. Put it behind `--keep`.
- **Never what you cannot name:** a folder nobody knows, or the work of another session. Ask, or leave it. A folder too many costs disk, one too few costs work.
