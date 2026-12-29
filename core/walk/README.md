# walk: the Try steps are tried before the owner gets them

A second copy of the app starts, a real browser does the steps the owner would do, and the copy goes away again. What was broken is known by its name, with the reason and a picture.

| Command | Does |
|---|---|
| `kit walk <job> [<commit>]` | walks what stands in the job's folder, before its merge. With a commit: only when the folder is at that one |
| `kit walk <job> --only <file> ...` | only these files, for a proof. It never counts as the job's walk |
| `kit walk main` | walks what is merged. `kit app` starts it after each restart that went well |
| `kit walk show [<job> \| main \| <commit>]` | the last walks; one of them whole; the walk of `main` that holds a commit |

**Exit code:** 0 all went well, or nothing was walked; 1 no pass: a step is broken or was not walked, nobody could judge it, or a time limit was reached; 2 wrong arguments; 3 not now, run it again.

| File | What |
|---|---|
| `cli.py` | where this kit keeps things; the only file that knows the kit |
| `walk.py` | one walk and its records; runs alone too: `walk.py --help` |
| `walk_copy.py` | the second copy, for every part that needs one: start, stop, and what a killed program leaves |
| `walk_turn.py` | one walk at a time on the machine, in the order they came |
| `walk_report.py` | what one file of steps did, the reason in plain words |
| `walk_door.py`, `walk_door.cjs` | let the browser through to the copy and nowhere else on this machine, and see when it was there |
| `walk_steps.cjs` | a reporter for Playwright: what each step checked, and which ones skipped themselves |
| `tests/by_hand.py` | the proof with a real browser |

## What a pass is
**A pass needs proof that something was looked at and held.** The report belongs to this attempt. Every test in the file ran, and every step in it, without an error. **Each step has at least one `expect` that ran, and none in the whole file failed, also none that the file swallowed.** No test expects to fail, and the browser of each test was seen at the copy. Whatever else happened is no pass:

| What | Verdict |
|---|---|
| a step or an `expect` with an error, also one that the file catches; `test.fail`; a test that went well only when it was tried again; a browser or runner that went to another server of this machine | `FAIL` |
| a test or step that the file skips on purpose, or one that nobody came to | `PARTLY`: "walked, but for: ...". No pass, though all others are ok |
| a step without an `expect` ("step 3 checks nothing"), or one that did not wait for it; steps or tests from a list that was empty; no report; `test.only`, or a test of the file that the report does not know; no browser at the copy; tests of one file side by side; Firefox and WebKit | `UNJUDGED` |

- **A step that is repeated** and then went well counts as ok: a later one of the same name in the same test. An `expect` that failed in the first one does not: what may take a while goes into `expect.poll` or `toPass`, which count as one `expect`, by how they end.
- **Tests and steps are looked up in the file by their names** where these stand there as plain text. Where the program puts a name together, only a list that made nothing at all is noticed.
- **A test without steps** is one step. An `expect` in a hook, such as `beforeEach`, proves nothing for the test, but a failed one there breaks it. A `test.step` in a hook, and one inside another, needs its own `expect` like each other step.

## What a project gives
`second`, `walk`, `walks` and `url` in `.kit/app.json`; [app](../app/README.md) has the format. Without `walk` nothing is walked. `url` is a must here: else nobody knows what to keep away from.

- **Files of steps:** those in the folder `walks` with `.try.`, `.spec.` or `.test.` in their name, so a helper can lie beside them. Where no name has one of these, every file counts. The ones in folders below it are not walked; a note names them.
- **The address of the copy:** `{url}` in `walk`, and `WALK_URL` in the environment. The copy's own server takes the address of its second one, such as an API, from `{port2}` in `up`. Also there: `WALK_OUT` (as `{out}`) and `WALK_WORK` (the copy's data).
- **Each step ends with what one sees then,** as an `expect`. "Press Save" alone proves nothing: `await expect(page.getByText('Saved')).toBeVisible()` does. `expect(await x.isVisible())` without a `toBe` checks nothing. A list that is read while the page still loads is empty: wait for its first entry before a loop.
- **Each test opens its page itself.** One page for all tests, opened in `beforeAll`, leaves the next test unjudged: nobody saw its browser at the copy.
- **An `expect` that may fail is no question.** `await expect(x).toBeVisible().catch(() => {})` breaks the step. Ask with `if (await x.isVisible())`.
- **A `toPass` needs an `expect` in it that can fail.** Around nothing, or around one whose error is swallowed, it proves nothing, and the walk cannot see that.
- **A check that the file never comes to goes unnoticed,** such as one behind an early `return` in a test without steps. Give it a step of its own: when nobody comes to that one, the walk says so.
- **Playwright:** it takes no address on its command line, so its settings file needs `baseURL: process.env.WALK_URL`. `walk` needs `--reporter=line,json`: then each test and each `test.step` is a step of its own. Tests of one file run one after the other: no `fullyParallel`, or `--workers=1`. A server that this settings file starts (`webServer`) is not the copy, so nobody gets there. **Without a report no file is ever ok,** for a good exit code alone proves nothing. `screenshot: "only-on-failure"` in that file gives the picture.
- **Any other program** writes a report of the same form to the path in `PLAYWRIGHT_JSON_OUTPUT_FILE`, and what it checked to the one in `WALK_CHECKS`; the head of `walk_steps.cjs` has the form. Without a report, a bad exit code is a broken file: the reason is its first line that begins with an error's name, else its last line. The picture is the newest one in `{out}`.
- **A browser that the kit can watch:** Chromium, started by Playwright or Puppeteer. Another runner starts its Chromium with `--host-resolver-rules=` and the text in `WALK_RULES`. Firefox and WebKit have no such rules, so their steps are never judged.
- **A watcher of the app in the steps** (a red answer of the server, an error in the page): begin its message with a word in capitals and `ERROR`, such as `APP ERROR: GET /api answered 400`. It then stands before the wait that broke because of it.
- **`up` ends only when the app is ready,** or it stays. While `up` runs, the first 200 at `answers` counts as ready. So an app that answers 200 before its data is there needs an `up` that waits for it and then ends, or an `answers` that tells.
- **`down` copes with nothing there:** it also runs after a start that failed or said "not now". When it ends with an error, the copy counts as not gone.
- **Exit code 75** of `up` or `walk` says "not now", for example while something else needs the graphics card. `up` is asked again every 30 seconds for an hour, a walk that began ends with 3.
- **What the steps leave in the app stays for the next file.** An app that needs a clean start for each does that in its `walk` command.

## A second copy, for other parts too
`walk_copy.py` is the one starter of a second copy. It knows nothing of walking, and imports nothing of the kit but what hides a password in a log (`find/mask.py`).

```python
from walk import walk_copy  # a program that also runs alone: put core/walk on its path, then `import walk_copy`

conf = walk_copy.settings(common.desk(top) / ".kit" / "app.json", common.work() / "app" / "here.json")  # the second one may be missing, or None
with walk_copy.up(top, conf, log) as copy:   # it answers 200 now; after the block it is gone, also when this program is killed
    look_at(copy.url)

copy = walk_copy.up(top, conf, log, stays=True)   # it stays when this program ends
for copy in walk_copy.running(top):               # later, in any program; without `top`: all on this machine
    left = copy.end()                             # "" when it is gone, else what stayed
```

| What | Holds |
|---|---|
| `top`, `log` | `Path`s: the checkout the copy runs from, and a file for all that `up` and `down` print |
| `never=[...]` | more ports the copy must not get. The port of `url` is never taken anyway |
| `tell=...` | is called with the words for it when an earlier copy is still there and does not go |
| `copy.url`, `copy.port`, `copy.port2` | `http://127.0.0.1:<port>`, or `http://[::1]:<port>` when it answers only there; `port2` is `None` when neither command has `{port2}` |
| `copy.work` | its data, an empty folder at the start, deleted at the end |
| `copy.id`, `copy.top`, `copy.log` | its name on this machine, and what `up` was given |
| `copy.answers()` | does it still answer 200? |
| `copy.run(command, log, seconds, **env)` | a command beside the copy, its exit code. It ends with the copy, also when this program is killed |
| `walk_copy.fill(command, words)` | puts words into a command, and refuses what a shell would read as more |
| `walk_copy.tidy()` | ends what killed programs left. `up` does it by itself |

- **`up` raises** `Wrong` (`.why`, `.fix`: it did not start, or the settings are not right), `Late` (20 minutes are over), `NotNow` (exit code 75: ask again later). Then nothing is left; what could not be ended is in `.left` of the error.
- **Copies run side by side,** each with its own ports. So what `second.up` starts needs a name with `{port}` in it, such as `docker compose -p shop-{port}`; `settings` refuses a compose without one. Who wants one after the other takes a turn, as `walk.py` does with `walk_turn.py`.
- **Another program's copy** cannot be ended while that one runs: `end()` raises `Wrong`.

## What it promises
- **The owner's app is not touched,** but for what stands under "What it cannot stop".
  - The copy never gets the port of `url`. One that sits down there all the same is stopped.
  - The browser gets to the copy's own ports and to no other one of this machine: `localhost`, `127.0.0.1`, `[::1]`, this machine's name and its address in the network. Whatever it wants there lands in a trap of the walk, whoever named the address: a step, a helper, the runner's settings, or the copy when it sends the browser on. The step is broken then, and the line names the port. This goes by the spelling: a name of its own in the `hosts` file gets through to every port but the one of `url`.
  - Refused are a `down` without `{port}` or `{work}`, `docker compose` in `up` or `down` without `-p <name with {port}>`, and any other `docker` there that could stop or replace something and has none of these words. A script that calls it finds a name of the copy's own in `COMPOSE_PROJECT_NAME`.
  - **What it cannot stop:** the copy's own server. When that has the address of a second server of the owner's written into it, it asks there; let it take the address from `{port2}`. The same holds for a program that a step starts and that is no Node. What Node itself asks lands in the trap too, but code that goes around Node's own way to connect does not.
- **A pass belongs to its commit.** When a file changes while the walk runs, nobody judges it. In the folder with `main`, changes in no commit do the same, but not those in files of `idle`.
- **The copy is gone afterwards,** also when the walk is killed: a process beside it waits for its end and clears up. When that one dies too, the next walk does it. A copy that does not go makes the walk red and stays on record: each next start of a copy tries again, and says it.
- **Limits:** 20 minutes for the start, 5 minutes for each file, none for all together. A walk that reaches one is `CUT`: nobody knows whether the step is broken.
- **One walk at a time** for this account on this machine, whatever the project. A waiting one says who has the turn. It gives up when nothing moved for 75 minutes. A walk of `main` leaves at once when another one of it still waits, for that one takes its commit along.

## The record
`.work/<job>/walk.json`, for `main` `.work/app/walk.json`:

| Key | Holds |
|---|---|
| `job`, `head`, `at` | what was walked, and when |
| `verdict` | `PASS`, `PARTLY` (some steps were not walked, the others are ok), `FAIL`, `SKIP` (there is no file of steps); `CUT`, `YIELDED` and `UNJUDGED` say nothing about the commit |
| `why` | the first broken step and its reason, what was not walked, or why there is no result |
| `covers` | the commits this walk stands for, 8 signs each: for `main` all since the last walk |
| `steps` | for each: `file`, `step`, `ok` (`true`, `false`, `null` for not walked), `s` (seconds), `unsure` (`true` when nobody could judge it), and of one that is not ok `error`, `where`, `lines`, `picture` |
| `log` | the folder with all that the copy (`copy.log`) and the steps printed |
| `left` | what of the copy did not go |
| `notes` | what else somebody has to know: an earlier copy that is still there, an `up` without `{work}`, step files in folders below `walks` |
| `dirty`, `moved` | there were changes in no commit; what changed while it walked |

- **Beside it:** `walk-<n>.json` are earlier walks, 200 at most, so a second try never hides a red one. `walk-dirty.json` is a job's walk with changes in no commit, `walk-only.json` one of only some files. Neither counts for the commit.
- **`CUT`, `YIELDED` and `UNJUDGED` never take the place** of a result for the same commit.
- **The folders in `log`:** the newest 10, and the one that `walk.json` names.
- **Turns:** `kit-app` in the system's folder for temporary files; `queue.log` there says who waited how long, and `copies/` holds the copies that run.
