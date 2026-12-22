# deploy: one copy of the kit in a project

| File | What |
|---|---|
| `deploy.py` | `kit deploy <project> [--from <sha or folder>] [--dry-run]` |
| `look.py` | `kit status [<project>]`; what stands on disk and in `HEAD`, against the kit's commits |
| `stub.js` | what OpenCode loads as a plugin: one per guard, with the guard's name in it |

**`kit deploy`**
- It copies a commit of the kit, never open edits: by default the last one that changed `core/` on `main` (on `core` while `main` has none). `tests/` stay out.
- Before it writes anything it tries git, Python, the coding tool and every guard, its `setup` too, and names each file in its way. A file the kit did not write is never replaced; a folder that is a link is refused.
- First time: one commit on the project's `main`, with only the kit's files in it.
- Later: the batch `kit-<version>-<sha7>`; the gate tries it, the tick merges it. A version that comes back gets `-2`.
- **Cut off or refused half way: run it again.** It compares the disk and `HEAD`, commits what a run left, puts back from `HEAD` what is gone, and goes on with an open batch. One run at a time; a second one exits 3.
- The way back: `--from <older sha>`.
- **On the kit's own repository** it makes only the stubs, which point at `core/guard`, and the agent files, and commits them on `main`. Run it there again after a change of a guard's name or of `roles.json`.

**`kit status`** (the tick runs it every 5 minutes)

| Line | Exit | Meaning |
|---|---|---|
| `KIT <v> in sync` | 0 | the copy is the newest commit of the kit's branch |
| `KIT <v> behind <w>` | 0 | it is an older commit of that branch; `<w>` carries a sha when the version is the same |
| `KIT <v> not proven: <why>` | 0 | it fits its own manifest, and no more is known: a second machine, or a kit commit that is not merged |
| `KIT edited: <files>` | 1 | changed, gone or added by hand. An agent file after a change of `roles` in `.kit/kit.json`: `kit roles gen`, and commit it |
| `KIT not committed: <files>` | 1 | a deploy was cut off: run `kit deploy` again |
| `KIT guard not loaded: <names>` | 1 | as a second line; only for the main checkout, and only while the coding tool runs |

**Traps**
- The import in the stub must be plain text. With a path put together at run time, OpenCode loads a changed guard only at its next start.
- A plugin whose `setup` throws loses its hooks. So the stub catches that, refuses by itself and adds a command `<guard>-refusing`, the only sign `guards()` can see.
- The copy in a lane is written by the lane's own `kit roles gen`: called as `kit`, the main checkout's older one would run. `status` runs it too and catches `common.write`: a role file written in another way is not seen.
- A `python` that is the Windows store's stub exists, answers nothing and fails. So `python` is run, not looked up.
