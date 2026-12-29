# app: the owner's app follows `main`

After a merge the app that the owner has open restarts by itself, once `.kit/app.json` says `"follows": true` and how it starts, so they try the new state and not the old one.

<!-- format: begin -->
## `.kit/app.json`: how this project's app runs

The project writes it, all of the kit reads it. `kit app` starts the owner's app by it, `kit walk` and `kit pictures` a second copy. No file: the kit starts no app.

```json
{
 "follows": true,
 "up": "docker compose up -d --build --wait",
 "url": "http://127.0.0.1:3000",
 "answers": "/",
 "version": "/version",
 "idle": ["docs/", "*.md", "tests/"],
 "second": {"up": "docker compose -p shop-{port} up -d --build --wait", "down": "docker compose -p shop-{port} down -v", "port": 3100},
 "walk": "npx --no playwright test {spec} --output {out} --reporter=line,json",
 "walks": "tests/try",
 "walk_holds": false
}
```

| Key | Needed | What it says |
|---|---|---|
| `follows` | no, `false` | `true`: the app restarts after each merge to `main`. `false`: only `kit app run` restarts it |
| `up` | for the owner's app | the command that starts the app, or replaces the one that runs. Without it the kit leaves the owner's app alone, and the file only describes the second copy |
| `down` | no | the command that stops the app. With it, the app is stopped before each `up`. Leave it out when `up` replaces a running app itself, as `docker compose up` does: then the app stays open while the new one is built. It may fail when there is nothing to stop: that is only logged, and `up` starts once nothing answers at `url` |
| `url` | for `kit walk`; else no | where the owner's app is, without a path: `http://127.0.0.1:3000`. Without it nobody asks whether the app answers: an `up` that ends with 0, or that still stays after 10 seconds, counts as up |
| `answers` | no, `"/"` | the path that answers 200 once the app is up. It is asked at `url`, and at the second copy's address |
| `version` | no | a path at `url` whose answer holds the commit that the app was started from, in full or its first 7 signs or more, alone or in any text: `{"commit": "4f9c2e1"}`. With it, `kit app` believes only what the app says there. Without it nobody sees which version answers, only which one was started, and `kit app status` says so: "the app does not tell its version, so this is what was started, not what was seen". The form `v1.0-3-g4f9c2e1` of `git describe` is read too. How an app gives it: "The app tells its version" below |
| `idle` | no | files that never change the app. When a merge changed nothing else, there is no restart. Each is a path with `*` for any text, also across `/`; one that ends with `/` is a folder with all in it. Without the key: `["docs/", "*.md", "tests/", "test/", ".kit/", "tools/kit/", ".opencode/"]`. A list of the project's own replaces this one. A change of `.kit/app.json` always counts |
| `after` | no | a command that runs after each time that did not fail, also when there was nothing to restart: for a side program that a reboot ends. It has to end by itself within 5 minutes. When it fails the log says so, and the app still counts as up |
| `second` | for `kit walk`, `kit pictures` | a copy of the app beside the owner's: `up`, `port`, and `down` if it needs one. The rules for its `down`: "What is filled in" below |
| `walk` | for `kit walk` | the command that runs one file of browser steps. With Playwright it needs `--reporter=line,json` |
| `walks` | for `kit walk` | the folder of these files, from the project's top. Which of them count: "The Try steps" below |
| `walk_holds` | no, `false` | `true`: a merge waits until the job's Try steps were walked on this very version and passed. `false`: the walk only informs. `kit merge` obeys it; it counts without `up` too |

**A key nobody knows is ignored.** A key of the wrong type is refused with its name.

### This machine's own word
`.work/app/here.json` is not in git. Its top-level keys replace the ones of `.kit/app.json` on this machine, whole: `{"follows": false}` ends the restarts after a merge here, `{"up": ""}` keeps the kit away from this machine's app, `{"up": "py serve.py"}` starts it in another way. A `second` there replaces all of `second`. Only `walk_holds` is not read there: it is a rule for merges, so it is the project's alone.

### How a command runs
1. **By the system's shell** (`cmd` on Windows, `sh` elsewhere), as the commands in `.kit/ci.json`. No window opens, and there is no input.
2. **In the top folder of a checkout:** the owner's app in the one that has `main`; the second copy in the one that is looked at, for example a job's.
3. **With the caller's environment,** but without `GIT_*`, `KIT_*` and `VIBECODE_*`.
4. **An `up` may end or stay:**
   - It ends with 0, and the app runs on without it (`docker compose up -d`).
   - It stays, and is the app itself (`npm run dev`). Who started it ends it, with all that it started, so no `down` is needed.
   - It ends with another code: the start failed.
5. **It is up when the address answers 200,** and with `version` also names the new commit: within 60 seconds after `up` has ended, within 20 minutes while it stays. If something else answered there before an `up` that stays, that is never taken for the app, unless `version` shows that it changed, or after the 20 minutes still names a state that will do.
   - **It answers 200, but `version` is wrong for 60 seconds:** the app is left running. An answer with no commit of this project gives "not sure"; another commit is a failed start (not when only `idle` files lie between), and the word names both commits, until an `up` that stays names the right one.
6. **The first 200 is not the last word:** an `up` that still works then and ends with another code within 20 minutes is a failed start. A publish looks on for 10 seconds; what comes later shows only in `kit app status`.

### The app tells its version
**The `up` of the owner's app finds the commit in `APP_COMMIT`; let the app keep it as it starts, or is built, and answer it at the path of `version`.** With compose: `args: {APP_COMMIT: "${APP_COMMIT:-}"}` under `build`, and `ARG APP_COMMIT` with `ENV APP_COMMIT=$APP_COMMIT` in the Dockerfile. Never read it from git at each question: then an old app names the new commit.

**An `up` that ends and swaps the app in under a second needs `version`,** or has to wait 1 second between the end of the old app and the start of the new one: else nobody sees the change, and each merge ends in "not sure".

### What is filled in
| In | Word | Becomes |
|---|---|---|
| `second.up`, `second.down` | `{port}` | the port of the copy: `second.port`, or the next one that is free, 20 at most. Never the port in `url`, if there is one |
| `second.up`, `second.down` | `{port2}` | a second port, for an app that needs two, such as a page and its server. The next free one after `{port}`; never `{port}` itself nor the port in `url`. A copy that needs one port leaves it out |
| `second.up`, `second.down` | `{work}` | an empty folder for the copy's data, by its full path. Who started the copy deletes it afterwards |
| `walk` | `{url}` | the address of the copy: `http://127.0.0.1:<port>` |
| `walk` | `{spec}` | one file of `walks`, from the project's top, with `/` |
| `walk` | `{out}` | a folder for what the steps leave behind, by its full path |

- **Write them bare:** `--data {work}`, not `--data "{work}"`. A value with a space gets its quotes when it is filled in.
- **A value may hold** letters, digits, spaces and `. _ - / \ : ~ ( ) + @ , =`. Any other sign in it, as in a file named `a&b.js`, is refused, because a shell would read it.
- **Every other `{...}`** stays as it is.
- **The copy must not touch the owner's app:** its `up` has to use `{port}` (and `{port2}` for a second one), and what it writes goes to `{work}`.
- **Copies run side by side,** each with its own ports. So what `second.up` starts (a container, a compose project) needs a name with `{port}` in it, such as `docker compose -p shop-{port}`: then two copies never share one. `second.down` names the same.
- **`second.down` needs `{port}` or `{work}`,** and `docker compose` in `second.up` and `second.down` needs `-p <a name with {port}>`: else it could stop the owner's app, so `kit walk` refuses it.
- **`second.down` copes with nothing there:** it also runs after a start that failed, or that said "not now". When it ends with an error, the copy counts as not gone, and the command runs again at each later try, maybe hours later. So let it name what is the copy's own (`shop-{port}`, a file in `{work}`), never "whoever listens at `{port}`": that may be another program by then.

### The Try steps
- **Files of steps:** those in the folder `walks` with `.try.`, `.spec.` or `.test.` in their name, so a helper can lie beside them. Where no name has one of these, every file counts. Not the ones in folders below it.
- **What `walk` finds in its environment:**

| Variable | Holds |
|---|---|
| `WALK_URL` | the address of the copy, as `{url}` |
| `WALK_OUT` | the folder for what the steps leave behind, as `{out}` |
| `WALK_WORK` | the copy's data, as `{work}` of `second.up` |

- **Playwright:** it takes no address on its command line, so its settings file needs `baseURL: process.env.WALK_URL`. `walk` needs `--reporter=line,json`: then each test and each `test.step` is a step of its own. Without that report no file is ever ok.
- **Any other program** writes a report too, else nothing it says counts as ok: [walk](../walk/README.md) has the form.
- **Exit code 75** of `second.up` or `walk` says "not now", neither passed nor broken, for example while something else needs the graphics card. `second.up` is asked again every 30 seconds for an hour; a walk that began ends with 3, which means: run it again. The `up` of the owner's app has no such code: there 75 is a failed start.
<!-- format: end -->

## Who restarts the app
**Only this part, by the one `up`, one restart at a time.** All that change `main` ask here:

| When | Who asks | How |
|---|---|---|
| a merge to `main` | the merge, and a git hook of the project if it has one | `kit app kick`: returns at once. The second caller for the same version is told that it runs or is on its way, and nothing more starts |
| a publish (`kit gate ship`), with `up` in `.kit/app.json` | the publish, also where `follows` is `false` | waits for the restart that runs, and starts one more only if `main` moved since. So a merge and a publish right after it give one restart. A version that did not start is tried again. It ends in one of three ways: `deploy=yes`; `FAIL deploy` and why; or `NOT-SURE` and why, when `kit app status` would say "not sure", too. After the last two the deploy stays owed. Where `follows` is `false`, only the state that `main` has now can be published |
| a publish, without that `up` | the publish itself | `ship.deploy` and `ship.health` of `.kit/ci.json`, as before |
| by hand | the owner or the coordinator | `kit app run` |

With an `up` there, `ship.deploy` and `ship.health` are not used.

## The commands
| Command | Does |
|---|---|
| `kit app kick` | asks for a restart and returns at once; a run in the background does it. It says why when it does nothing: this version runs already, is on its way up, or did not start; nobody can say which version runs; or `follows` is not `true` |
| `kit app run` | restarts it in any case, and waits for it: also when it runs this state already, did not start before, or `follows` is `false`. Exit 1: it failed; 3: not sure which version runs, or another restart still works |
| `kit app status` | one line: which version runs, by how many merges `main` is newer, a restart that works. Exit 1: the last start failed, or the app is down now (`app: DOWN`); 3: not sure which version runs |

- **"Not sure which version runs"** and why, never a guess: `up` failed after the page had answered; the app that the kit started is gone and something still answers; a restart was cut off; something answered all the time while `up` replaced the app, so it may be the old one; the answer at `version` holds no commit of this project. With a right `version` the app settles most of these itself; `kit app run` settles the rest. A merge that brings a new state restarts it too, whatever changed.
- **How it knows:** with `version` the app said it. Without it, and with an `up` that stays, the kit's own process runs. Without it, and with an `up` that ended, the word adds "the app does not tell its version, so this is what was started, not what was seen": an old one that went away for a moment and came back looks the same from outside.
- **A merge needs no restart** when the app answers and runs this state of `main` already, or when only `idle` files changed since. When it does not answer, as after a reboot, it is started in both cases. The exception: an app that ended with an error within 20 minutes of its start counts as one that did not start.
- **A merge during a restart** gives exactly one more after it, with the last state, however many merges there were.
- **A start that fails** keeps its reason and last lines, and `status` names the state that ran before and whether it still answers. **That version is not tried again** by `kick`, whoever calls it: only a newer `main`, a changed `.kit/app.json`, a publish or `kit app run` starts it. Where the app follows `main`, the coordinator is told, at once and every two hours until a start goes well or it is marked as seen to ([watch](../watch/README.md)). An app whose `up` stays is down after a failed start, for the old one had to make room; one that `up` replaces itself mostly goes on.
- **What the kit started, it ends:** an `up` that stays is known by its number and its start time. No other process is touched.
- **The first time, an app that was started by hand** and whose `up` stays has to be closed: the two would want the same address. `status` says so. An agent ends only one that it started, else it tells the owner.
- **After a restart that worked** `kit walk main` starts by itself, when that part is there and `walk` is given. Nobody else starts it for a merge.

## Files
| File | What |
|---|---|
| `commands.py` | starts a command that outlives its caller, and ends one with all that it started |
| `keeper.py` | a small program beside each `up`: gives `up.log` its limit, and writes down how `up` ended |
| `place.py` | the settings, and what the last restart left |
| `running.py` | which version runs now, or why nobody can say; and the one rule for whether a restart is due (`due`) |
| `follow.py` | the commands, one restart at a time. None of these imports anything of the kit; `python -I follow.py --help` has its arguments |
| `cli.py` | where this kit keeps the settings and the files |
| `.work/app/state.json` | the last restart: `word` (`ok`, `skip`, `fail`), `head` (the commit it was for), `runs` (the last commit the app came up with), `at`, `took` (seconds), `why`, `tail` (last lines of a failure), `running` (`head`, `at`, while one works), `failed` (the commit that did not start), `settings` (`.kit/app.json` as it was then, in 16 signs: a change of it restarts the app at the next merge or publish), `doubt` (why nobody can say what runs), `pid` and `born` of the keeper while `up` stays, `up` (the name of this start). **To know what runs, ask `kit app status`:** the file cannot know what happened since |
| `.work/app/app.log` | every restart, 256 KB at most |
| `.work/app/up.log` | what the last `up` printed, and an app that stays goes on printing: the newest part, 256 KB at most |
| `.work/app/up.end` | how that `up` ended |
| `.work/app/down.log`, `after.log` | what the last `down` and `after` printed |
| `.work/app/pending`, `run.lock` | somebody asked for a restart; one works. The system frees the lock when its holder dies |
| `.work/app/here.json` | this machine's own word, written by hand |

Tests: `kit selftest app`, with a small real web server on free ports.
