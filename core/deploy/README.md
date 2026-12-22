# deploy: one copy of the kit in a project

| File | What |
|---|---|
| `deploy.py` | `kit deploy <project> [--from <sha or folder>] [--dry-run]` |
| `remove.py` | `kit deploy <project> --remove [--back <commit>] [--dry-run]` |
| `back.py` | its commit: the kit and the change before it undone as one merge |
| `move.py` | `kit move <project> [--dry-run] [--leave-chats]`: from the older kit to this one |
| `older.py` | what that kit left there: its own files, and what the owner made of them |
| `look.py` | `kit status [<project>]`; what stands on disk and in `HEAD`, against the kit's commits |
| `stub.js` | what OpenCode loads as a plugin: one per guard, with the guard's name in it |

**`kit deploy`**
- It copies a commit of the kit, never open edits: by default the last one that changed `core/` on `main` (on `core` while `main` has none, else on `origin/main`: a clone that stands on a tag). `tests/` stay out.
- Before it writes anything it tries git, Python, the coding tool and every guard, its `setup` too, and names each file in its way. A file the kit did not write is never replaced; a folder that is a link is refused.
- First time: one commit on the project's `main`, with only the kit's files in it.
- Later: the batch `kit-<version>-<sha7>`; the gate tries it, the tick merges it. A version that comes back gets `-2`.
- **Cut off or refused half way: run it again.** It compares the disk and `HEAD`, commits what a run left, puts back from `HEAD` what is gone, and goes on with an open batch. One run at a time; a second one exits 3.
- Back to an older version of the kit: `--from <older sha>`.
- **`--dry-run`** makes the same checks, `kit roles gen` with the project's settings too, and writes nothing. It cannot know what only the real run meets: a commit that the project's own git hook refuses, or, at a later deploy, a refusal of `kit start` or `kit ready`.
- It ends with the rules of the tick that are off, and the command that turns them on. After a first deploy all are off.
- The kit's own repository is refused: it runs `core/` as it stands.

**`kit move <project> [--dry-run]`: a project of the older kit (3.0.0-beta.31 and later) moves here, in one command**
- **`--dry-run` is the look:** what the owner loses, what is carried over and where it now lives, what stays. It names files and roles, never what stands in them, and refuses what the move would refuse.
- **The move:** the older kit out in one commit, `kit deploy`, `kit status`, the project's tests, `kit tick mode all live`. It stops at the first wrong thing and says where the project stands, how to go on (the same command) and how to go back.
- **Whose a file is:** the older kit's when it reads as `tools/work/kit.json` says, or as that kit's own `roles.py gen` writes it. An edited one goes too, and the look names it with the git command that shows the edit: an old guard beside the new ones would stop the deploy.
- **Carried over:** the owner's lines of `AGENTS.md` and of the briefs of coordinator, builder and reviewer; roles of the project's own, models, efforts, forbidden commands and the number of builders; the test parts and known red tests; the owner's keys in `.opencode/opencode.json`. A line that names a tool of the older kit is lost, and named by its number.
- **The new coordinator** is told in `.kit/briefs/coordinator.md` where the older kit wrote down how far the work was.
- **Refused, and nothing changes:** work in a lane that is not in `main`, a chat at work, an open edit in a file that goes, a merge or revert half done, and all that `kit deploy` would refuse, such as a file of the owner's under a name that the new kit needs. A project worked on in pi or Claude Code needs `--leave-chats`: the new kit works in OpenCode only.
- **The older kit's timers in OpenCode go,** and only those: that kit's whole command, this very folder and its own name must all fit. Any other that calls it is named and left alone. A way back does not make them again: it prints the command that does.
- At the end the project is in the list that `vibecode` shows, unless it lies among the temporary files.

**`kit deploy <project> --remove [--back <commit>] [--dry-run]`: the whole way back, in one command**
- Call the `kit.py` of the kit's folder. OpenCode runs, and no batch is open.
- **Where to:** the tag `before-core`, set before the change to this kit. What was committed between it and the first deploy is undone together with the kit, and named. `--back` names another commit; `--back HEAD` takes out the kit alone. Without a tag the kit alone goes too.
- **An older kit was here** (`tools/work/main_hook.mjs`) and would not come back, as the tag is missing or stands too late: refused, with the commit to go back to. git cannot tell a late tag from a right one where that kit went long before the change: `--back before-core` says that the tag is right.
- **`kit move` stopped or was cut off while the kit came in:** the same line takes out what was written and brings the older kit back.
- **A change by hand before the kit is in, the kit is not** (`kit deploy` was refused): it names the commits since the tag, and the `git revert` that undoes them. The owner gives that command: some of them may be the owner's own. `--back HEAD` is the end of it.
- **One commit, or nothing changes.** git works the result out first, as a merge (`back.py`). Later work stays. No history is rewritten, nothing is pushed.
- Refused, each with its files and the next command: an open or staged edit in a file it changes, later work on the same lines, a revert, merge or rebase half done. An edit in a file that git was told not to show (`skip-worktree`, `assume-unchanged`) counts too, and a `skip-worktree` file that would be taken out is refused, as git would stop at it. Other open edits stay as they are.
- It removes the timer and its session, the stubs, the agent files, `tools/kit/`, empty `.kit/` files and the kit's git hooks.
- **Only what is byte for byte the kit's goes** (line ends aside). What someone changed stays and is named. A changed stub stops the run at once: left alone, it would refuse every command.
- **A git hook** is the kit's only when it reads as some version of the kit wrote it. The one before it, or the older kit's, takes its place in one step. With lines added below, it is kept as `<name>.kit-removed`. Any other is left alone, and so is a hooks folder outside `.git`, such as `.husky/`.
- `.work/` stays: it holds the records and reports. Where no `.gitignore` of the project hides it, it gets one of its own; `kit deploy` does the same for a first worktree that is not `main`.
- Cut off half way: run it again. If git then names an `index.lock`, git itself was killed: delete that file first.

**`kit status`** (the tick runs it every 5 minutes)

| Line | Exit | Meaning |
|---|---|---|
| `KIT <v> in sync` | 0 | the copy is the newest commit of the kit's branch |
| `KIT <v> behind <w>` | 0 | it is an older commit of that branch; `<w>` carries a sha when the version is the same |
| `KIT <v> not proven: <why>` | 0 | it fits its own manifest, and no more is known: a second machine, or a kit commit that is not merged |
| `KIT edited: <files>` | 1 | changed, gone or added by hand, on disk or staged. An agent file after a change of `roles` in `.kit/kit.json`: `kit roles gen`, and commit it |
| `KIT not committed: <files>` | 1 | taken out of the index, or a deploy was cut off or failed half way: run `kit deploy` again |
| `KIT guard not loaded: <names>` | 1 | as a second line; only for the main checkout, and only while the coding tool runs. Every `kit deploy` ends with the same look and the same exit |

**Traps**
- The import in the stub must be plain text. With a path put together at run time, OpenCode loads a changed guard only at its next start.
- A plugin whose `setup` throws loses its hooks. So the stub catches that, refuses by itself and adds a command `<guard>-refusing`, the only sign `guards()` can see.
- The copy in a lane is written by the lane's own `kit roles gen`: called as `kit`, the main checkout's older one would run. `status` runs it too and catches `common.write`: a role file written in another way is not seen.
- A `python` that is the Windows store's stub exists, answers nothing and fails. So `python` is run, not looked up.
