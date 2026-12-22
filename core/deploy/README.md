# deploy: one copy of the kit in a project

| File | What |
|---|---|
| `deploy.py` | `kit deploy <project> [--from <sha or folder>] [--dry-run]` |
| `remove.py` | `kit deploy <project> --remove [--dry-run]` |
| `look.py` | `kit status [<project>]`; what stands on disk and in `HEAD`, against the kit's commits |
| `stub.js` | what OpenCode loads as a plugin: one per guard, with the guard's name in it |

**`kit deploy`**
- It copies a commit of the kit, never open edits: by default the last one that changed `core/` on `main` (on `core` while `main` has none). `tests/` stay out.
- Before it writes anything it tries git, Python, the coding tool and every guard, its `setup` too, and names each file in its way. A file the kit did not write is never replaced; a folder that is a link is refused.
- First time: one commit on the project's `main`, with only the kit's files in it.
- Later: the batch `kit-<version>-<sha7>`; the gate tries it, the tick merges it. A version that comes back gets `-2`.
- **Cut off or refused half way: run it again.** It compares the disk and `HEAD`, commits what a run left, puts back from `HEAD` what is gone, and goes on with an open batch. One run at a time; a second one exits 3.
- The way back: `--from <older sha>`.
- **`--dry-run`** makes the same checks, `kit roles gen` with the project's settings too, and writes nothing. It cannot know what only the real run meets: a commit that the project's own git hook refuses, or, at a later deploy, a refusal of `kit start` or `kit ready`.
- It ends with the rules of the tick that are off, and the command that turns them on. After a first deploy all are off.
- The kit's own repository is refused: it runs `core/` as it stands.

**`kit deploy <project> --remove [--dry-run]`: the last step of the way back**
- Call the `kit.py` of the kit's folder: it also works when `git revert` has taken the copy out before.
- It removes the timer and its session, the stubs, the agent files, `tools/kit/`, empty `.kit/` files and the kit's git hooks, and commits that. A git hook that was there before comes back.
- **Only what is byte for byte the kit's goes** (line ends aside). What someone changed stays and is named. A changed stub stops the run at once: left alone, it would refuse every command.
- A changed git hook is kept beside as `<name>.kit-removed`; git does not run it.
- `.work/` stays, with the lines in `.gitignore` that hide it: it holds the records and reports. Where `main` is in a second worktree, a `.gitignore` in `.work/` itself hides it in the first one.
- It refuses while a batch is open or OpenCode is off. Cut off half way: run it again.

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
