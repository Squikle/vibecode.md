# roles: who may do what

`roles.json` holds one entry per role; an agent file, a started session and the guards all follow it. A project's `.kit/kit.json` adds to it, and `kit roles gen` makes the coding tool's agent files from both.

| Command | Does |
|---|---|
| `kit roles gen` | writes the agent files; `ROLES 14 written`. The same input makes the same bytes. A text it did not write and nobody committed goes to `.work/kit/kept/` first: `KEPT ...`. The file of a role that is gone goes too, if it has the kit's mark: `GONE ...` |
| `kit roles check` | `ROLES ok`, or a refusal: a wrong entry, an agent file edited by hand or left over, a model or an effort the coding tool does not have, or another input limit: that takes 10 to 30 s, for its list may still fill up. `ROLES ok, but ... not checked`: it could not be asked. `kit roles gen` says the same and goes on |
| `kit roles depth` | lets a child start a child three levels deep (coordinator, `product`, `pregroomer`, `helper`): writes `experimental.subagent_depth` into the project's own settings of OpenCode and commits it. `kit roles gen` and `check` say when it is not in force. OpenCode takes only the last settings file with an `experimental`, so it refuses where that would hide the owner's own |
| `kit roles start` | the guard's own: may this call of `subagent` begin? No agent types it |
| `kit spawn <role> <batch> [--note "<text>" [--replaces <number>]] [--key <key>]` | `SPAWNED <role> <batch> <session>`. A role has one session for each batch: the first call makes it, a later one speaks to it. One key is one message; without `--key` the text is the key, so say what is new with `--note` |
| `kit owner set <key> <value> --words "<quote>"` | `builders`, `top_model`, `vault`, `ship`, `stop_at` (percent of the usage limit from which on nothing new starts), `pace` (`on`: also when the limit goes too fast), `context` (tokens of the longest chat) or `warm`, over `.kit/kit.json`; `send` (`yes` or `no`: the coordinator's `kit send`), which no file of the project can set, nor `ship auto` or a `vault` on the network (`common.only_his`). `kit menu` is the same for the owner, without words |
| `kit owner model <model> <provider>/<model>` | which model of this machine that name of the kit is: writes `.kit/kit.json` and the agent files and commits both. At the owner's keyboard only |
| `kit owner role <role> [<model>] [--effort <effort>] [--kind <word>] --words "<quote>"` | the owner's word on what a role runs on, up or down; `--drop` in place of a model: back to what the kit has. Writes `.kit/kit.json` with `"his": "<day>"` and the agent files and commits both. It holds from the next start: a session at work keeps what it has |
| `kit owner yes <key> --words "<quote>"` | the owner's yes on record |
| `kit owner open <project>` | what `vibecode` calls before it starts anything there: 0 when `kit deploy` made the hidden folder on this computer (a word in its git folder, and the line `made <word>` in `~/.vibecode-yes`). Any other one asks the owner once, at their keyboard only; one that the project's git holds is refused |

| File | Holds |
|---|---|
| `roles.json` | the roles. An entry without `model` (`build`, the owner's own chat) is an agent of the coding tool: the guards read it, it gets no file |
| `models.json` | a model's name in the kit: its `id`, `rank` (the strongest highest), `input` limit, `price` for a million tokens: one, or a list whose later rows hold for a request `over` so many tokens. `older`: the prices of models that no role runs on, so that last month's costs can be told. `makers`: the `input` limit of a project's own model that names none, by how its id starts: under the step where its maker's price rises. A chat is shortened at 70 % of `input` |
| `briefs/<role>.md`, `briefs/shared.md`, `briefs/helper-use.md` | what the role is told; the shared part stands under each (under `helper` only the parts that `"shared"` in its entry names), how to use `helper` under each that may start it |
| `start.py` | which start of a child is let through, and the record of it |
| `goal.py` | the goal of all the work, `.work/goal.md`, on top of every order: `kit spawn`, `kit pulls look`, the tool `subagent`, first or later; and of what a chat is told after it was shortened (`kit words --after`), read anew each time. Over 4,000 characters it still comes whole, and a warning is printed. Cut at 30,000, and shorter where the order goes through a command line; the cut names the file. Under it the core values, never cut, with the same warning for the owner's own (too long for a command line, these are named with their file instead): the kit's (`values.md`), then the owner's own, out of `## Core values` in the same `.work/goal.md`, which no update touches. No goal: the coordinator is told once in its chat (`view/chat.py`) |
| `values.md` | the core values of every project on the kit, word for word as each chat gets them; the one copy |

**What a project may set**, in `.kit/kit.json`:

| Key | Does |
|---|---|
| `roles.<role of the kit>` | `deny` and `may_spawn` on top of the kit's; another `color` (`#rrggbb`, the role's name in the chat) or `effort`, or a `model` no stronger than the kit's; a stronger one, and `kinds`, by `kit owner role`. Colour, model and effort stand in the agent files, so that a chat opened by hand has them too: `kit roles gen` after a change. Each child runs on the model of its own file, not on that of whoever started it. `top_model` holds for `kit spawn` and for each child, and never reaches a file |
| `roles.<new role>` | `model`, `effort`, `color`, `deny`, `may_spawn`, `when` and `gives` (its row in the coordinator's table), and `edit`: `.work/**`, `docs/**` (the project's folder of docs, wherever it stands), both or `[]`. Its brief is `.kit/briefs/<role>.md`. The strictest rules of the guards hold for it |
| `default_agent` | the agent a new chat opens on: `coordinator` without it, `null` as OpenCode's own settings say. Restart OpenCode after a change. A `default_agent` in the project's `opencode.json` stays |
| `models.<name>` | laid over `models.json`: the `id` on this machine's provider, or a new model with its `rank` |

Any other key of these is refused by name: a project adds, it opens nothing. `deny` takes a tool (`roles.py`, `TOOLS`: those whose ban works) or `{"shell": "npm ci", "why": "<reason>"}`, where `*` stands for any letters of a word, or alone for any words (`chat * --confirm`). `may_spawn` takes roles that edit `.work/**`, `docs/**`, both or nothing: no child writes code. The kit's own table goes through the same check.

**The line under the input** shows the model and the effort a chat really has: what the owner picked by hand for a model stays, and wins over the agent file.

`.kit/briefs/<role of the kit>.md` stands under the kit's own brief. Over 1,500 tokens `kit roles check` says so; the kit's own part has its size in `brief_tokens`. Neither is refused.

## Starting a child
Each call of `subagent` is judged by `start.py`, whoever makes it. A second message to a session is a start like the first: one that names another `Result:` needs its own ask, and that file is owed too; one without that line is a word on the job it has. What it refuses, always with the way out:

| Refused | Way out |
|---|---|
| a role that the caller may not start; `general` | who it may start; `hand` for a side job |
| a second message (`sessionID`) that names another role than the session runs as | that role, or a new session. `kit spawn` refuses the same |
| a role that hands in a file, and no line says which | `Result: .work/<the file>` |
| `product`, `architect`, `pregroomer`, `plan-review`, `designer` or `researcher` (`"starts": "asked"`) by the coordinator, without the owner's ask | `Asked: "<their message>"` with `Row: <id>`, `Round: <kind>` that is due, or `Ask: <number>` whose time ran out with a pick that begins with "start". Or need alone: `Waiting: <row>, <row>, <row>` (three open rows or more that cannot start by themselves) or `Blocked: <job or row>: <why>`, never for a role on the dearest model; `Now.md` shows that start with the middle of what the role's last chats here cost. One yes holds for its planning pass: what these roles start themselves, and the `plan-review` of that pass, need no line |
| a role with kinds, and it is not said which this is | the kind, `designer-visuals`, or `Kind: other`. `kit spawn` asks the same in `--note` |
| a model above `top_model` | both of the owner's words, side by side |
| a new agent, or a word that wakes a resting one, with less than 5 GB of memory free. `kit spawn` refuses the same. Where the number cannot be read, the start goes on and says so. `kit spawn` ends with 3, "not now": the tick asks again and stops no job | wait until an agent ends |
| an agent file that is not there or not what `kit roles gen` makes | `kit roles gen`; in a lane `git merge main` first |
| a third `plan-review` of one pass | the `architect` decides, or `kit plan pass <pass> --more "<why>"` opens one more |

**`Asked:`** opens nothing without `Row: <id>`. `plan.yes.heard(quote, row)` is the one place that says whether it is the owner's word on that row; without the part `plan` the line opens nothing. The quote is their whole message, the newest that was kept for the row by `kit plan add --words` or `kit plan word`. So a wish that has no row, one for an architect or a designer too, gets its row first. One rule stands here beside that: a message that is nothing but the text of a `/command` counts not, for OpenCode keeps it as the owner's.

**What it rests on is shown, not judged.** Of a start that may begin the guard writes the whole message, what it answers and what they wrote after it under the text of the child and into the answer that its starter gets; the record keeps the message and what it answers. A no counts as their word too, so does one they took back in the chat since, a yes to another step of the same row, and an agent's text that they pasted: whoever reads it judges. For the `plan-review` of a pass it is shown as well, or why it counts no more; the pass itself goes on.

**`edit` shuts the tools that edit, not the shell:** `echo x > src/a.py` by `designer` goes through. Only a role with no `edit` at all and a list of `kit` commands, `helper`, has a shell that runs readers alone (`READERS` in `guard/outside.mjs`). What holds there are the walls of [`guard/`](../guard/README.md) and the review.

**A kind** is a role of its own, `<role>-<kind>`: the same text and rights on another model. A session that began as one stays one.

**What was started stands in `.work/kit/started/`** for 30 days: role, title, its file, who started it, what opened it, `Kind: other` where that was said. The rule `planning` of the tick tells whoever started a role that ended without its file, once. A file that `product`, `architect` or `designer` wrote in a chat the owner opened is told to the coordinator, once.

**A note to a builder** without `--key` is written to `.work/<batch>/asks.md` before it is sent, without keys and passwords, also for a job that still waits for its lane, and `kit ready` wants a line of the report for it. A job that was ready is at work again until then, so nothing merges it away. The owner's message behind the note is looked up in the chats and stands there as they typed it; a note in other words stands above it as the coordinator's. Said again, it is a new number: only the same message sent twice in a row keeps its own. Where two go against each other the higher number wins; the builder and whoever ran `kit spawn` are told which are not done beside it, and `--replaces <number>` takes the old one out. Nothing compares the words. What the owner types into the builder's own chat gets its number by itself, at the next look at the job. A nudge ("Go on") goes with `--key <name>`: it gets no number.

**What `kit spawn` refuses:** a role that is not in the table, the owner's own session, a role that only runs as a child; a batch that is merged, closed or cannot be read; a reviewer for a commit nobody handed over with `kit ready`; a model the coding tool does not have, or one stronger than `top_model`. It never takes another one instead. A role the state table names no command for needs `--note`.

**The owner's words** are looked up by the engine in the owner's own chats of this project, 7 days back. Words older than the setting they replace are refused. That finds invented consent; it does not prove that they meant this, so the whole message is printed and kept. Without words only a real console counts, and none with an agent's session id in its environment.

**`vibecode-expert`** answers how and why vibecode works and writes a plan to change it as `.work/<id>/brief.md`. Its brief holds no knowledge, only where to look: [`guide/`](../guide/start-here.md), the parts' READMEs, the code. `"chat": true`, which only the kit's own table may say, makes a role both: the owner picks it for a chat of its own (`/agents`), and another role starts it as its child. Every role that another one may start has the word, and it changes nothing else: `helper` still edits nothing. The coordinator asks the expert, and the answer wakes it (seen with an idle coordinator; after a compaction: not tried). `"kit": [...]`, the kit's alone too, lists the `kit` commands it may run; the guard shuts every other one, a new one as well. Like the coordinator, it keeps the model of the table whatever `top_model` says; a weaker one goes into `.kit/kit.json`.

**A new role of the kit** is an entry and a brief, nothing else. `on` names the batch state that starts it, `null` means by hand. `when` and `gives` make its row in the coordinator's prompt, `with` names files of the kit that its prompt takes in, `shared`, `starts` and `kit` are above. The guards read the same two files (`guard/git_guard.mjs`); a test holds both readings equal.

After a change of any of these files: `kit roles gen`, then commit the agent files with it. Tests: `kit selftest roles`.
