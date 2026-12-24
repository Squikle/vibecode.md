# prove: is a new test red without the change?

`kit prove <id>` looks at the commit at the tip of the batch's branch and writes `.work/<id>/prove.json`, which `kit pack` shows. It judges nothing and stops nothing.

1. **Each new or changed test** runs on the old code and on the new. **A test is a proof only if** it stands under its own name in both runs, a check in its own body failed on the old code (`AssertionError`, pytest's `assert` and `DID NOT RAISE`, vitest's `AssertionError`), and it passed on the new. Each is listed with what its check said. Red by anything else is counted and named apart as "no proof", with the reason: another error, a set-up that failed, an end that never came. That is no fault: the test of a mended crash stands there too, as `KeyError: 'total'`, for you to look at. Green on both is named: it does not show the change, and may still be fine as a guard for later. A new ability has few proofs: most of its tests are red only because it was not there.
2. **Each check that the change took out** is quoted with its line: `raise`, `except`, `assert`, `check=`, `returncode`, a one-line `if ... return`; in JavaScript `throw`, `catch`, `assert`. A check that only moved or was edited is none.
3. **The same text elsewhere:** other places in the code that still hold a text which the change took out. A line `Sweep: <regex>` in `brief.md` adds a search of its own.

| File | What |
|---|---|
| `cli.py` | the command, `prove.json`, what it prints |
| `found.py` | which tests are new, which checks went, where the same text stands |
| `copies.py` | the two copies, and how they go away again |
| `ends.py` | ends a run with all that it started |
| `runs.py` | runs a file's tests in a copy: unittest, pytest, vitest |
| `case.py` | started by the project's own Python: runs a file's tests by unittest or pytest and writes down what became of each, one by one |

**`prove.json`:** `{"head", "at", "tests": [{"test", "before", "after"}], "removed": [{"file", "line", "text"}], "same": [{"file", "line"}]}`. `before` and `after` are `green`, `red: <why>` or `not run: <why>`; `outside its body: ` in a `why` is a set-up, a hook, a fixture or a clean-up. Beside them: `base`; in `same` also `text` and `was`, where it stood; `more`, how many rows were too many; `unread`, what was not looked at: a change beside the tests of a file (a row of a table, an import), in a helper, a fixture or a snapshot, in `pyproject.toml`, `setup.cfg` or `vite.config.*` (the old code runs with its old one), a test file that is gone or that nobody here can read.

**Your folder is not touched,** but for a test that writes into a package (Limits). The tests run in two copies in the system's temp folder, clones without a server: the old code with the tests of now, and the new code. Their names are in `.work/<id>/prove-run.json` before they are made. If a run is cut off, the test at work ends with it on Windows; else the next `kit prove <id>` ends it. That one deletes the folder too, and nothing else. `prove.json` is written before the copies go. A copy that cannot be deleted is named, and the next one tries it again. Git may renew the time of an object in the project's store; no file changes.

**How a test is run**
- **Python:** in the `.venv` or `venv` of the project (looked for in the lane, then in the main checkout), else in the kit's own Python. pytest where the project uses it, else unittest. It starts in the nearest folder with a `pyproject.toml` or the like, and `src` there can be imported.
- **vitest:** from the `node_modules` of the lane or the main checkout. Each package is linked, one of a scope (`@x/y`) too, so what is written beside them stays in the copy, and deleting one there deletes the link. A package of the project itself (a workspace) is the copy's own folder.
- **Not run, and said so:** browser tests, other languages, a test that is skipped or expected to fail, two JavaScript tests with one title in a file, what came after a test that ended the run.
- A file has 5 minutes on each side; after 20 minutes in all no further one begins.

**Limits**
- **A test runs as you:** a copy keeps the project clean, not your computer. A test that writes to a fixed folder elsewhere does so here too.
- **A write inside a package** of `node_modules`, in its `.bin` or `.pnpm`, or inside `.venv` reaches the real one: they are links, or used where they are.
- What a test left running is ended with it, by its process group or, on Windows, its job. On macOS and Linux a program that opened a session of its own lives on. So does, unnamed, what a test left behind there if `kit prove` was cut off and the test then ended by itself.
- An error that vitest reports outside of each test and file is not seen.
- A package that the change itself adds is missing where nobody installed it: the test is red on both sides.
- Old tests that use a changed helper, fixture or table are not run for that; the change is named.
- **What still counts as a proof and may be none** (look at the check too, the reason does not always say it)**:** a program or a call that the old code does not have, where the test checks only the exit code or status (`1 != 0`); a test that catches an error itself and then fails a check; an `assert` in the code under test that fires; a fixture asked for inside the body (`getfixturevalue`); a test with a time limit of its own that checks what came in time. The old code runs first and once, so a machine under load can make such a test red there.
- **What counts as none and may be one:** vitest's `.resolves` and `.rejects`, a snapshot, a matcher of your own: vitest calls these a plain `Error`. A check in a function that `it` is given by name.
- A Python package of the project that stands in `.venv` as a link to its source (`pip install -e`) is read from your folder, but for the one whose test runs.
