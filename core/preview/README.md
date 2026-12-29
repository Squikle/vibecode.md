# preview: work that is not merged, in the browser

The owner looks at open work before it is merged, on a second copy of the app. Their own app and its data stay as they are, but for what [walk](../walk/README.md) names under "What it cannot stop".

| Command | Does |
|---|---|
| `kit preview on` | all open jobs together. One that does not fit is left out, and named with the file |
| `kit preview <job>` | this job alone, as it would be once merged |
| `kit preview status` | the address, what is in, what was left out, what moved since |
| `kit preview off` | ends it, and returns when it is gone |

`on` and `<job>` answer at once with `starting`: the project's own build may take minutes. `status` tells the address once it is there. **Exit code:** 0 done or on its way; 1 refused, did not start, or did not go; 2 wrong arguments; 3 not now.

It needs `second` in `.kit/app.json`, as `kit walk` does: `core/app/README.md` has the format.

## What it does

- **Only commits count,** of every job that has a folder and is neither merged nor closed, but for jobs on vibecode itself. Main is read as it is in git.
- **One preview at a time in a project.** Another one takes its place, but only once it answers: what is open stays until then, and also when the new one does not start.
- **Opened again it is the same copy.** When a commit came since, `status` says `moved since`, and the next press takes it in. It never changes by itself: each start has an empty folder for its data and maybe another address, so an update by itself would take away what the owner is just trying.
- **The jobs are merged in the order they were asked for.** One that clashes is left out: `it does not fit with <job>: <file>`. A clash only in files that never change the app (`idle` in `.kit/app.json`) leaves nobody out: what is there stays, and a note says so.
- **A job alone that does not fit on main** is shown as its own branch stands, with a note.
- **When the app does not start with all,** it is tried without the job that changed last, then without the one before it, without the third, then without these three. So a job is blamed only when the app starts without it. It is not tried again until it or main moves.
- **When the project says "not now"** (exit 75) it is asked again every 30 seconds, for an hour.
- **What did not go,** because its `down` failed, is named by `off` (exit 1) and by `status`. Its checkout stays, as `down` runs there; the next `off`, `kit preview` or `kit walk` tries again.
- **It keeps away from the owner's port** as main's `url` names it, also when the job names another.
- **It ends by itself 4 hours after it was last opened** (`LIFE_S`).
- **After a crash nothing of it runs:** the process beside each copy ends it. The files go with the next `kit preview` or `kit walk`, also after a restart of the machine.

## The state as data

`--json` with any of the commands, for a window or a program:

| Key | What |
|---|---|
| `state` | `off`, `starting`, `waiting` (the project says "not now"), `on`, `ending`, `failed` |
| `url`, `commit` | with `on`: the address, and the commit it was built from |
| `job` | the one job, or `null` for all |
| `in` | `[{"id", "commit"}]` |
| `left_out` | `[{"id", "commit", "why", "files", "met"}]`; `met`: the job it clashed with, or `main` |
| `notes`, `why` | in words |
| `newer` | with `on`: the jobs, or `main`, that moved since |
| `still` | while a new one starts: the address of the one from before |
| `since`, `until` | seconds since 1970: when it was asked for, when it ends by itself |
| `log` | what the project's commands printed |
| `left` | what did not go |

## Files

| File | What |
|---|---|
| `cli.py` | where this kit keeps things; the only file that knows the kit |
| `preview.py` | all of it: the merge, the commands, the keeper |
| `.work/preview/` | `state.json`, `want.json` (the last press), two locks, `logs/` (the last 5 starts, and `keeper.log`) |

**The keeper** is the one program behind an open preview. It clones the project into the folder of the copies, with shared objects, so nothing is written into the project's own repository: no branch, no worktree, no commit. The folders named by `links` in `.kit/kit.json` are linked into it, as into a lane. The copy itself is started by `core/walk/walk_copy.py`, which also picks the port.

**The tests** take about 5 minutes on Windows, 1.5 on macOS: a real small app, real branches, a real kill.
