# engine: the coding tool, and the ground every part stands on

| File | What |
|---|---|
| `../kit.py` | command to part: imports `<part>/cli.py`, calls `main(argv)`; `argv[0]` is the command. In a lane it hands over to the main checkout's copy |
| `../common.py` | paths, records, locks, processes. Its list is fixed |
| `../selftest.py` | `kit selftest [<part>]` |
| `fake.py` | every engine function over `.work/kit/fake.json`: set `"engine": "fake"` in `.kit/kit.json` |
| `said.py` | does a quote stand in the owner's texts |

**Using `common`**
- `engine = common.engine()`, then `engine.sessions()`. A part never imports `engine.<name>` itself.
- `common.refuse(why, fix)` raises; `kit.py` prints `gate: <why>; fix: <fix>` and exits 1 (`code=2`: cannot run).
- `with common.lock("merge"):` raises `Held` after 5 s when another process has it; uncaught, `kit.py` exits 3. `wait=0`: 0.3 s, so a look by `locked()` never costs a taker the lock.
- `read` of a `.json` gives objects whose missing key names file and key; no file gives `None`. Any other file: its text.
- `run` never raises on a red command: read `returncode` (124: stopped at the limit). `git` raises a refusal.
- `detach(kit_cmd() + ["tick", "once"])` starts a `kit` command that outlives its caller.

**Writing a test**
- `<part>/tests/test_*.py`, `unittest`. `import common`, `from branch import state`: `core/` is on the path, and so is the test's own folder. Each file runs in its own process.
- The home is a scratch one, with a git identity and `main` as first branch. A test makes its repository in a temp folder and changes into it.
