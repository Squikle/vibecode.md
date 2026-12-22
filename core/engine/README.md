# engine: the coding tool, and the ground every part stands on

| File | What |
|---|---|
| `../kit.py` | command to part: imports `<part>/cli.py`, calls `main(argv)`; `argv[0]` is the command. In a lane it hands over to the main checkout's copy |
| `../common.py` | paths, records, locks, processes. Its list is fixed |
| `../selftest.py` | `kit selftest [<part>]` |
| `opencode.py` | OpenCode: its database is only read; every change goes through `opencode api` |
| `fake.py` | every engine function over `.work/kit/fake.json`: set `"engine": "fake"` in `.kit/kit.json` |
| `said.py` | does a quote stand in the owner's texts |
| `tests/by_hand.py` | run it after each OpenCode update: a second OpenCode with a made-up model, 3 minutes, no cost |

**Using `common`**
- `engine = common.engine()`, then `engine.sessions()`. A part never imports `engine.<name>` itself.
- `common.refuse(why, fix)` raises; `kit.py` prints `gate: <why>; fix: <fix>` and exits 1 (`code=2`: cannot run).
- `with common.lock("merge"):` raises `Held` after 5 s when another process has it; uncaught, `kit.py` exits 3. `wait=0`: 0.3 s, so a look by `locked()` never costs a taker the lock.
- `read` of a `.json` gives objects whose missing key names file and key; no file gives `None`. Any other file: its text.
- `run` never raises on a red command: read `returncode` (124: stopped at the limit). `git` raises a refusal.
- `detach(kit_cmd() + ["tick", "once"])` starts a `kit` command that outlives its caller.

**Calling the engine**
- A model is named `<provider>/<id>`, as `models()` lists it with its `input` limit and its `efforts` (OpenCode: variants; `default` is none of them and always runs). An `efforts` of `None`: not known. Just after a folder was opened the list is half full: ask again before you call a model missing.
- `write_agents` takes the entries of `roles.json`, each with `"text"`, its brief. `"starts_on"`, `[<model>, <effort>]`, goes into the file as the model of a new chat; `start` overrules it. The entry's own `model` does not go in. A name in `may_spawn` needs an entry too.
- `timer_off(dry=False)` takes away what `timer()` made, its session too, and says whether there was one; `dry` only looks.
- Only `opencode.py` has these, for `kit find`: `with engine.database() as db:` (read-only), `engine.chats(db)` (every chat of this project, children and removed lanes too), `engine.ms(iso)` (a time as the database holds it), `engine.OURS`.
- `owner_said(words, days=7)` gives `{"sid","at","text"}` of the newest message of the owner that holds the whole quote, or `None`. `...` and ` / ` stand for words left out: the pieces stand in one message, in their order, each longer than two words, or the quote is the whole message.
- `owner_said`, `messages` and `spend` work while OpenCode is closed. All else refuses, and `models()` gives `None`.

**Traps in OpenCode (2.6.6)**
- An action that no line of an agent file names falls to the owner's own `ask`, and the turn hangs. So each file opens with "allow all".
- Its tool `opencode_worktree_remove` asks for `edit`; denying the tool's name does nothing. The agent files deny `edit` on `<repo>-wt/<id>` itself.
- A denied `execute` turns every MCP tool into a direct one. `*_*` denies them, whichever servers a machine has.
- A turn cut off by a restart looks at work in the database for ever. Only `/api/session/active` knows better.
- A plugin that throws in `setup` is listed as failed and its hooks are gone; its `id` was read before.
- GPT models get the tool `patch` in place of `write` and `edit`.
- `opencode.cmd` breaks the quotes of a JSON body, and an error may come with exit code 0.

**Writing a test:** `<part>/tests/test_*.py`, `unittest`, each file in its own process. `core/` and the test's folder are on the path. A test makes its repository in a temp folder and changes into it. The home is a scratch one, with a git identity and `main` as first branch.
