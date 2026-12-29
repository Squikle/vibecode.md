# engine: the coding tool, and the ground every part stands on

| File | What |
|---|---|
| `../kit.py` | command to part: imports `<part>/cli.py`, calls `main(argv)`; `argv[0]` is the command. In a lane it hands over to the main checkout's copy |
| `../common.py` | paths, records, locks, processes. Its list is fixed |
| `../selftest.py` | `kit selftest [<part>]`: the tests of the kit it belongs to. One file of the `core/` you stand in: `python3 -I -X utf8 core/selftest.py <file> [<test> ...]`. In a project both run a copy; a test started any other way is refused there, for it would write into the project. Each file is cut into slices of three tests that run side by side, also with those of other jobs: a new test takes its port from `selftest.free_port` and its folder from `tempfile`; one that asks which processes run, or needs one fixed port, is marked `@selftest.by_itself` |
| `opencode.py` | OpenCode: its database is only read; every change is asked of its server over HTTP, and `opencode api` only starts a closed one |
| `fake.py` | every engine function over `.work/kit/fake.json`: set `"engine": "fake"` in `.kit/kit.json` |
| `one-at-a-time/index.js` | a plug-in, no guard: while a turn of the coordinator runs, the results of its agents wait in OpenCode's own queue, then each gets a turn of its own. The user's messages never wait. Off while a file `.work/one-at-a-time.off` is there, from the next step on. When it cannot look, results go in at once, and the server's log says why (`[one-at-a-time]`). A step in which a guard refuses every call can still let one in |
| `said.py` | what of a message is the owner's own, and does a quote stand in their texts |
| `tests/update_check.py` | run it BEFORE each OpenCode update: `python -I -X utf8 core/engine/tests/update_check.py newest` (or a version) tries that one in a folder of its own, 7 minutes, no cost, and says whether to update |
| `tests/by_hand.py` | the checks it runs: a second OpenCode with a made-up model. The rows "the kit's own guards" are a bad call for each of them that must come back refused; `/audit security` begins with this |
| `tests/by_hand_one.py` | it runs this too: the scenes of `one-at-a-time/`, with results before, in and behind the last answer of a turn, a stop, a kill, a shortened chat, a proxy. `without`: the same with no plug-in. 3 minutes |
| `tests/by_hand_own.py` | the same for the owner's own setup: a real `kit deploy` on a machine full of an owner's rules, skills, plug-ins, tool servers and settings, and what of it the model is sent. `HEAD let-in`: does the one line bring it back? 1 minute each. Run both before an OpenCode update too |
| `tests/by_hand_waits.py` | the same for `guard/waits.js`: each fault of a provider, one chat and eight, a stop, a restart. 2 to 4 minutes |

**Using `common`**
- `engine = common.engine()`, then `engine.sessions()`. A part never imports `engine.<name>` itself.
- `common.refuse(why, fix)` raises; `kit.py` prints `gate: <why>; fix: <fix>` and exits 1 (`code=2`: cannot run).
- `with common.lock("merge"):` raises `Held` after 5 s when another process has it; uncaught, `kit.py` exits 3. `wait=0`: 0.3 s, so a look by `locked()` never costs a taker the lock.
- `read` of a `.json` gives objects whose missing key names file and key; no file gives `None`. Any other file: its text.
- `run` never raises on a red command: read `returncode` (124: stopped at the limit). `git` raises a refusal.
- `detach(kit_cmd() + ["tick", "once"])` starts a `kit` command that outlives its caller.

**Calling the engine**
- A model is named `<provider>/<id>`, as `models()` lists it with its `input` limit, its `efforts` (OpenCode: variants; `default` is none of them and always runs), `real` (the name of the model behind it), `price` (rows of `input` and `output`, or `None`) and `on` (may it be used). An `efforts` of `None`: not known. Just after a folder was opened the list is half full: ask again before you call a model missing.
- **A chat is shortened** at a model's `input` limit less 30 % (`BUFFER`), and at the model's own window less 30 % where that is smaller. `wall` writes both into the settings of the hidden folder, so the owner's own numbers do not count there. A settings file that names a model makes OpenCode list it, whether a provider has it or not: `models()` leaves such a one out.
- **What the owner has in their own OpenCode stays out** (`wall`, `../guard/home-out.js`): plug-ins, tool servers, skills, rule files, their limits of a long answer (an empty `tool_output`: OpenCode takes the nearest one whole and fills what it lacks with its own numbers). `left_out()` names it, `let_in` in `.kit/kit.json` brings a thing back. Vibecode's own add-ons (`ADDONS`: `/todo`, `/pacer`, `/polish`) work there without a line.
- **The guards load only from the project's own files.** The settings that `wall` writes name no guard and no package: `*` (all that is loaded), parts of OpenCode (`opencode.<name>`, which it never looks up), and the folder of `one-at-a-time/`. So a guard that a file around the hidden folder switches off by `-<name>` stands all the same. The `*` would switch on the rest too. So behind it stands what the owner's own settings say of the parts that OpenCode brings, in their order, and each add-on that they switch off (`_switches`). Only the two parts that our walls stand on are on again after that (`NEEDED`). What the settings of the project itself switch off that way does not stay off in the hidden folder, and `elsewhere()` names it, for `kit roles gen` and `kit roles check` to say: a project keeps an add-on off by `"keep_out": ["prompt-polish"]` in `.kit/kit.json` (`_kept_out`). It takes our add-ons alone; any other name is refused.
- `write_agents` takes the entries of `roles.json`, each with `"text"`, its brief. `"starts_on"`, `[<model>, <effort>]`, goes into the file as the model of a new chat; `start` overrules it. `"color"` is the colour of the agent's name in the chat. The entry's own `model` does not go in. A name in `may_spawn` needs an entry too.
- `who(sid)` gives `{"agent", "model": [<id>, <effort>], "title", "parent", "closed"}` of any session, however old, or `None`, from the database. `start(..., agent)`: the agent it runs as, when that is a kind of the role.
- `send(sid, text, key)`: one message into a chat; `wake=False`: it starts no turn, the chat reads it with its next one.
- `free_gb()`: the memory this machine can still promise to programs, `None` when it does not say (macOS has no such number).
- `depth()`: how deep children may start children, `None` when it is not known; `deepen(levels)` writes it into the project's settings and gives the file, or `None` when it holds already.
- `window(model)`: how many tokens this model takes, the smaller of its limits, `None` when nobody knows.
- `timer_off(dry=False)` takes away what `timer()` made, its session too, and says whether there was one; `dry` only looks. The timer lives in `~/.vibecode-empty`, one empty folder for all projects: OpenCode starts its command in the shell that the settings around its folder name, and a project's settings are a stranger's until the owner said yes (`unasked`). Its command (`LOOK`) asks the hidden folder's own git first and starts `kit.py` only where `tools/kit`, `.kit/ci.json` and `.kit/profile.py` are as they were committed: a pull can write into that folder, not into its `.git`. An edit there that nobody committed stops the timer too, and `guard/alarm.js` says so. `kit.py` keeps Python's compiled files in `~/.vibecode-cache`, and `LOOK` deletes those that lie beside our files: none that a pull brought is read.
- Only `opencode.py` has these, for `kit find`: `with engine.database() as db:` (read-only), `engine.chats(db)` (every chat of this project, children and removed lanes too), `engine.lanes()` (the folders that hold its lanes, of the older kit too), `engine.ms(iso)` (a time as the database holds it), `engine.OURS`.
- `owner_said(words, days=7)` gives `{"sid","at","text","question"}` of the newest message of the owner that holds the whole quote, or `None`. `...` and ` / ` stand for words left out: the pieces stand in one message, in their order, each longer than two words, or the quote is the whole message. `question` is what an answer in the question window was given to, `""` for a typed message. All that they picked for one question is one text; the same answer to several questions of one call comes with all of these.
- `owner_texts(days=7, kit=False, sid=None, live=None)` gives all of these texts, the oldest first. `kit=True`: also what the owner typed into a chat that the kit began, the `id` of each message, and `seen` where a plugin gave the agent other words than they typed. What was typed behind a `/command` has its name as `command`. `sid`: only of this chat. `live`: a time; a database in which no chat is newer is refused, as OpenCode writes to another one now.
- `waits(sid)`: was something sent into this chat that it was not given yet, as while a step runs, and that may be the owner's? `None`: this OpenCode does not say. `messages` and `owner_texts` have it only once the chat has. What goes in as `synthetic` is not seen as theirs: `/goal`, and a `/command` with `subtask`.
- **The owner's words are what they typed or chose.** `messages` gives what a program posted as `code`, and `owner_said` never finds it: a timer's message, one through the API or `opencode run`, a `[watch]` line, a `<system-reminder>` or a background result.
- **Nor the text of a `/command`:** OpenCode keeps it as the owner's message with no mark (tried with 2.6.6), and a project may bring one that says yes. `said.typed` alone takes it out, inside `owner_texts` of each engine, so
  every reader has it: `kit owner`, `kit decide`, `kit plan word`, `kit restart`, `kit words`, the numbers of `asks.md`. What stands in the place of `$ARGUMENTS` or `$1`, or behind the text, is theirs. Of a command that holds a
  program (`` !`..` ``) nothing counts, for where its output ends does not show. A file that changed since is known by its first 60 letters. Not seen: a shorter one that changed or went, a text that a plugin or an MCP server gives a command,
  and a command that is nothing but a program, or but a file on another computer (it is not asked). An answer in the question window is always theirs.
- `commands()` gives `{<name>: <text>}` of the `/commands` of the project, of the folders around it and of the owner, from their files and their settings. The nearest one has the name, and one that it hides stays under its path.
- `guards()` waits up to 20 s for plugins that are not there yet: just after a start of the server they load (12.6 s seen with the processor at 68 %), and a restart would begin that anew. So a guard that is really missing is named after 20 s.
- `owner_said`, `messages` and `spend` work while OpenCode is closed. All else refuses, and `models()` gives `None`.

**From the temp folder nothing reaches the owner's OpenCode** (`refuse_from_temp`)
- A test or a throwaway copy lies there and has the owner's home, so the server that `service.json` names is the one they work in. A call for a project in the temp folder is
  refused before it asks, starts or restarts one, by `_api`, `runs()`, `../restart/tool.py` and `../tick/limit.py`. A new way to a server asks `refuse_from_temp()` first.
- `models()` gives `None` there, as when OpenCode is closed: who tells people that there is no list asks `refuse_from_temp()` for the reason. `fake.py` refuses nothing.
- Open: when `service.json` lies in that temp folder too, for then the home is made up. On macOS and Linux the runner puts the temp folder inside the made-up home, so there it
  does not: a test that uses the real engine is refused, unless its `XDG_STATE_HOME` lies beside its project, or it puts another `refuse_from_temp` in place.
- "The temp folder" is each of `TMPDIR`, `TEMP` and `TMP`, and the system's own, compared by what the disk calls them: another case, a short Windows name, a link or
  `/private/tmp` is no way round. The project is the one that the call is for, not the folder of `kit.py`: a clone in the temp folder can `kit deploy` a real project, and a
  dry run says by `common.FOR` which project its stand-in is for.
- To try a copy there: `"engine": "fake"` in its `.kit/kit.json`.

**Traps in OpenCode (2.6.6)**
- `opencode api`, `opencode service start` and OpenCode's own window END a server that gives no answer three times in 2 s each, and start another one: every chat and every command on it is cut (seen three times on 2026-12-25, on a busy machine). So `_api` asks the server itself, by the address and the password in OpenCode's `service.json`, for up to 60 s, and leaves a slow one alone. `lives()` tells a slow one from a closed one by its process; only when none lives does `opencode api` start one. An `opencode serve` is no service and stands in no such file.
- No answer to a change is not "it was not done": the refusal says so. A message goes out under one key, so a second send of it is the same message.
- At the last level (`experimental.subagent_depth`, 2 by itself) a child is not offered the tool `subagent` at all. A change holds without a restart.
- An action that no line of an agent file names falls to the owner's own `ask`, and the turn hangs. So each file opens with "allow all".
- Its tool `opencode_worktree_remove` asks for `edit`; denying the tool's name does nothing. The agent files deny `edit` on `<repo>-wt/<id>` itself.
- A denied `execute` turns every MCP tool into a direct one. `*_*` denies them, whichever servers a machine has.
- Stop pressed: the turn ends as `interrupted` and its last message is cut off (`aborted`, `compaction.interrupted`): `stopped` in `sessions()`. A plugin that holds a turn back (`session.interrupt`) ends it as `interrupted` with nothing cut off: a turn that ended, like any other. So is a stop pressed before the answer began. A restart ends no turn: OpenCode takes it up again by itself. A usage limit or another error ends it as `failed`.
- A turn cut off by a restart looks at work in the database for ever. Only `/api/session/active` knows better.
- It takes such a turn up again by itself. An idle session that waits for a command in the background it does not wake: `restart/`.
- A message through the input box has the fields `files` and `agents`, also when they are empty; one that a program posts by `/prompt` with a text alone has neither, one of `opencode run` no `agents`. Only this tells them apart. What the owner types in `opencode mini` has neither too (2.4.1 and 2.6.6), and in an editor no `agents`: it is never a yes, and `unsure` in `messages` says that it may be a no. When an update drops one of them, `owner_said` finds nothing typed any more; `by_hand.py` shows that.
- A plugin that throws in `setup` is listed as failed and its hooks are gone; its `id` was read before.
- GPT models get the tool `patch` in place of `write` and `edit`.
- `opencode.cmd` breaks the quotes of a JSON body, and an error may come with exit code 0.

**Writing a test:** `<part>/tests/test_*.py`, `unittest`, each file in its own process. `core/` and the test's folder are on the path. A test makes its repository in a temp folder and changes into it. The home is a scratch one, with a git identity and `main` as first branch.
