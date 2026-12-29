# gate: the project's tests on an exact commit

`kit gate <word> ...` is the one command. `REFERENCE.md` has every word, every key of `ci.json` and the reasons.

| Word | Does |
|---|---|
| `run [sha] [--queue]` | tests the commit in a checkout of its own; one line and `.work/ci/<sha8>.json` |
| `plan [sha]` | what would run, and why |
| `wait`, `status`, `cancel` | the result when it is there; the last line again; stop a live gate |
| `ship <sha>` | publishes `main` at that commit after a passed gate of everything `origin/main` lacks (`run <sha> --base origin/main`); again is safe |
| `hosts`, `flow`, `hold` | other machines; numbers of the last days; the ship gate running now |
| `take-over` | shows this computer's older settings file; `--yes`, which no agent runs but the owner's `build` chat, when they ask there, moves it to its new place, once |
| `lock <name> <who> -- <command>` | runs a command while holding a machine lock |

- **Exit:** 0 passed, 1 red or refused, 2 cannot run, 3 not now (held, stopped, or `main` moved on before a deploy), 4 this gate already runs, 6 its precheck refused.
- **Its data** is in `.kit/`: `ci.json` (its parts from the gated commit, the limits from `main`), `known-reds.json` and `blind-ok.json` (from `main`: no branch excuses its own red).
- **This computer's own settings** (`hosts`, its name, its slots) are in `.git/vibecode/machine.json`: git's own folder, where no
  pull, merge or checkout writes. Only that file says to which other computers the code goes. An older one,
  `.work/ci/machine.json`, is named and not read; `kit gate take-over` shows it whole and
  moves it with `--yes`, which no agent runs but the owner's `build` chat, when they ask there; not one that came with the project's files.
- **GREEN means that a test ran,** here, on another machine or in the run it reuses, or that the diff needs none: documents
  alone (`docs_only`, by the commit's list and by `main`'s), or files of parts that all say `no_tests`; the line of the gate says that then.
- **What a merged branch still decides:** the commands that run on this computer (`parts`, `setup`, `precheck`, `gate` in
  `.kit/kit.json`, the kit's own files). They can send files too. Read a stranger's branch before you merge it, and after a merge
  that broke off look at `git status` before the next `kit` command: its files lie there.
- **A project with a gate of its own** names it in `.kit/kit.json` `"gate"`; every word goes there.
- **It imports `../common.py`** and nothing else of the core; it calls `kit status` and `kit follow` as commands. `lock.py` works copied alone.
- **Not in the core:** the nightly run; `tools/ci/` has it. `kit app` follows `main`, `kit follow` pushes `lts`.
- **Not caught:** a red that was mended and shipped, when a later commit takes the mending back in a file that the part's
  `paths` do not name: the part does not run. What ends it: name that file in the part's `paths`, by `kit own`. Nor a red test that
  moved into another part that was there already.
- **Tests:** `kit selftest gate`, 2 to 3 min: they run real gates in scratch repositories.
