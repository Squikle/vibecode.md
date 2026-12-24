# lookup: find code, read one part of a doc, run a test, with a short answer

One call for each question, and each answer is cut to size. What is left out is said (`+52 more hits in 26 file(s)`), and `--all` gives everything. No model is asked. How a command is used: `kit <command> --help`.

| Command | What you get |
|---|---|
| `kit map <file>` | its declarations with their line numbers, so you read only the lines you need; a `.md`: its headings |
| `kit map <folder>` | a line for each source file: how long, what it exports |
| `kit map --find <name>...` | where each name is declared, with its whole signature; a name that is nowhere: the close ones, and the files it could not read |
| `kit who <name or regex>` | where it is declared, then each use under the function it stands in. `--count`: hits per file; `--flat`: a line each |
| `kit grep <text> [<path>...]` | the lines that hold a plain text (`-E`: a regex) |
| `kit tail <file> [--grep <regex>]` | the last lines of a log, or the last that match |
| `kit section <doc> [<heading>]` | one section of a doc; without a heading its headings, with line and size. Several in one call: `--section <doc>#<heading>`, `--toc <doc>`, each as often as you like |
| `kit test [<paths>]` | the Python tests there, each red with its reason |
| `kit test --log <file>...` | the reds of a run somebody saved |

| File | What |
|---|---|
| `cli.py` | the commands, their arguments and help |
| `outline.py` | `kit map` |
| `who.py` | `kit who` |
| `grep.py` | `kit grep`, `kit tail` |
| `section.py` | `kit section` |
| `runs.py` | `kit test`: starts the runs, says what came out |
| `logs.py` | what else a saved log holds: vitest, node, a run without an end |
| `start.py` | runs in the project's Python around the tests, so that a run that broke off is known |
| `picks.py` | which tests a path means |
| `why.py` | what pytest and unittest print, read into rows |
| `reds.py` | `kit test --log` |
| `texts.py` | what they share: lines cut to size, the nearest name, git's lists |

**Exit codes:** 0 found or green, 1 nothing found or red, 2 wrong arguments. A missing path is refused with the nearest ones.

**What is searched**
- `kit who` and `kit grep` ask `git grep`: every text file as it is now, also one just made, and one that git keeps although an ignore rule names it. **Not searched:** what git ignores, binary files, and a repository inside this one (a submodule too). Such a path is refused, because "no hits" there would be false; read one such file with `kit tail <file> --grep <regex>`.
- `kit who` looks in the whole project. `kit grep` and `kit map --find` look from the folder you are in, and say so.
- `kit map` reads TypeScript, JavaScript and Python (`outline.py`, `SOURCES`). A map has the names at the top and the methods of a class. `--find` also finds a Python function inside another; what is inside a TypeScript function it does not know, and a miss says `not found among the declarations`. A file that does not parse says so and stops nothing else.
- `kit section` takes a path, or a short name of a doc in the project's docs folder: `planning`, the id of a spec. `--rev <commit>` reads an older state.

**`kit test`**
- **Green only when** each run came to its end, its summary holds nothing but passed and skipped (and what pytest and unittest count as expected), each path you gave has a test, and one at least ran. A path whose tests are all skipped is no red beside a green one. Any word it does not know is red, and shown.
- **So it is red also when none ran:** an empty file, a name that matches no test, a changed file that no test names, tests that were all skipped, a run that ended in the middle. The words say which of them it was.
- unittest passes over a folder without an `__init__.py` without a word. `kit test <folder>` names those files (`not run: ...`).
- unittest, a run for each path; `--pytest`: one pytest run that gets every argument. Tests of another language: their own runner, then `kit test --log <its report>`.
- A path counts from the project's folder, from the folder of `--in`, or as a bare file name. `test_a.py::test_x` runs one test.
- **A changed file that is no test** runs the tests that name it or import it. That is a search for its name, no proof: a test that reaches it another way is not found.
- `--why` shows the first red's error and `file:line` lines.
- Each run has a temp folder of its own in `.bt/`, gone when it is green; the one of a red run stays for you to look at. Git does not show it.

**`kit test --log`**
- It reads a JUnit `.xml`, a Playwright log (`list`, `line`), and what pytest, unittest, vitest or node's test runner printed. For the first two each red says `known` or `NEW`.
- **Known** is what the main checkout's `.kit/known-reds.json` lists, judged by the gate's own code, so both say the same. An entry can hold for one part of the gate only: the file name's first word is taken as the part (`e2e-1.xml`: `e2e`), else `--part`. `--machine` and `--renderer` likewise.
- **Exit 0 only when all in the file is green.** A log may hold several runs, also of several kinds: each run that began needs its own good end. Red is also: a known red, no test in it, a run that was stopped or has no summary, an error outside a test, a word it does not know. Each comes with a line that says why.
- **Another tool's log is red too: `cannot tell, look at <log>`,** also one with dots and no counts (`pytest -qq`, node's `dot`). Let that tool write JUnit.
- **What it cannot see** (a line under each green log says so): a run that broke off before it wrote anything a run is known by; and one of unittest without `-v`, when a whole one after it skips at least as many tests as the broken one ran.
- What a test itself printed counts too: a log cannot tell it from the run. A test that passed on a retry (`flaky`) is no red.
