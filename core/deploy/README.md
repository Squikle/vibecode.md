# deploy: one copy of the kit in a project

| File | What |
|---|---|
| `deploy.py` | `kit deploy <project> [--from <sha or folder>] [--dry-run]`, `kit status [<project>]` |
| `stub.js` | what OpenCode loads as a plugin: one per guard, with the guard's name in it |

**`kit deploy`**
- It copies a commit of the kit, never open edits: by default the last one that changed `core/` on `main` (on `core` while `main` has none). `tests/` stay out.
- Before it writes anything it tries git, Python, the coding tool and every guard, and names each file in its way.
- First time: one commit on the project's `main`, with only the kit's files in it.
- Later: the batch `kit-<version>-<sha7>`; the gate tries it, the tick merges it. Cut off, run it again: it goes on with the same batch. A version that comes back gets `-2`.
- The way back: `--from <older sha>`.

**`kit status`** (the tick runs it every 5 minutes)

| Line | Exit | Meaning |
|---|---|---|
| `KIT <v> in sync` | 0 | the copy is the newest commit of the kit's branch |
| `KIT <v> behind <w>` | 0 | it is an older commit of that branch; `<w>` carries a sha when the version is the same |
| `KIT <v> not proven: <why>` | 0 | it fits its own manifest, and no more is known: a second machine, or a kit commit that is not merged |
| `KIT edited: <files>` | 1 | changed, gone or added by hand |
| `KIT guard not loaded: <names>` | 1 | as a second line; only for the main checkout, and only while the coding tool runs |

**Traps**
- The import in the stub must be plain text. With a path put together at run time, OpenCode loads a changed guard only at its next start.
- The copy in a lane is written by the lane's own `kit roles gen`: called as `kit`, the main checkout's older one would run.
- A `python` that is the Windows store's stub exists, answers nothing and fails. So `python` is run, not looked up.
