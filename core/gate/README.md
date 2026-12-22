# gate: the project's tests on an exact commit

`kit gate <word> ...` is the one command. `REFERENCE.md` has every word, every key of `ci.json` and the reasons.

| Word | Does |
|---|---|
| `run [sha] [--queue]` | tests the commit in a checkout of its own; one line and `.work/ci/<sha8>.json` |
| `plan [sha]` | what would run, and why |
| `wait`, `status`, `cancel` | the result when it is there; the last line again; stop a live gate |
| `ship <sha>` | publishes `main` at that commit after a passed gate of everything `origin/main` lacks (`run <sha> --base origin/main`); again is safe |
| `hosts`, `flow`, `hold` | other machines; numbers of the last days; the ship gate running now |
| `lock <name> <who> -- <command>` | runs a command while holding a machine lock |

- **Exit:** 0 passed, 1 red or refused, 2 cannot run, 3 not now (held, stopped, or `main` moved on before a deploy), 4 this gate already runs, 6 its precheck refused.
- **Its data** is in `.kit/`: `ci.json` (its parts from the gated commit, the limits from `main`), `known-reds.json` and `blind-ok.json` (from `main`: no branch excuses its own red).
- **A project with a gate of its own** names it in `.kit/kit.json` `"gate"`; every word goes there.
- **It imports `../common.py`** and nothing else of the core. `lock.py` works copied alone.
- **Not in the core:** the nightly run, the deploy that follows `main` and the push of `lts`; `tools/ci/` has them.
- **Tests:** `kit selftest gate`, 2 to 3 min: they run real gates in scratch repositories.
