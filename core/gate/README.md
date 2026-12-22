# gate: the project's tests on an exact commit

`kit gate <word> ...` is the one command. `REFERENCE.md` has every word, every key of `ci.json` and the reasons.

| Word | Does |
|---|---|
| `run [sha] [--queue]` | tests the commit in a checkout of its own; one line and `.work/ci/<sha8>.json` |
| `plan [sha]` | what would run, and why |
| `wait`, `status`, `cancel` | the result when it is there; the last line again; stop a live gate |
| `ship <sha>` | publishes `main` after a passed gate of that commit |
| `hosts`, `flow`, `hold` | other machines; numbers of the last days; the ship gate running now |
| `lock <name> <who> -- <command>` | runs a command while holding a machine lock |

- **Exit:** 0 passed, 1 red or refused, 2 cannot run, 3 not now (held or stopped), 4 this gate already runs, 6 its precheck refused.
- **Its data** is in the main checkout's `.kit/`: `ci.json` (the parts), `known-reds.json`, `blind-ok.json`. A branch's own copy excuses nothing.
- **It imports nothing of the core.** `lock.py` works copied alone.
- **Not in the core:** the nightly run, the deploy that follows `main` and the push of `lts`; `tools/ci/` has them.
- **Tests:** `kit selftest gate`, about 70 s: they run real gates in scratch repositories.
