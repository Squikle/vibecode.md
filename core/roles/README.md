# roles: who may do what

`roles.json` holds one entry per role; an agent file, a started session and the guards all follow it. A project's `.kit/kit.json` adds to it, and `kit roles gen` makes the coding tool's agent files from both.

| Command | Does |
|---|---|
| `kit roles gen` | writes the agent files; `ROLES 3 written`. The same input makes the same bytes. A text it did not write and nobody committed goes to `.work/kit/kept/` first: `KEPT ...`. The file of a role that is gone goes too, if it has the kit's mark: `GONE ...` |
| `kit roles check` | `ROLES ok`, or a refusal: a wrong entry, a brief over its limit, an agent file edited by hand or left over, a model or an effort the coding tool does not have, or another input limit: that takes 10 to 30 s, for its list may still fill up. `ROLES ok, but ... not checked`: it could not be asked. `kit roles gen` says the same and goes on |
| `kit spawn <role> <batch> [--note "<text>"] [--key <key>]` | `SPAWNED <role> <batch> <session>`. A role has one session for each batch: the first call makes it, a later one speaks to it. One key is one message; without `--key` the text is the key, so say what is new with `--note` |
| `kit owner set <key> <value> --words "<quote>"` | `builders`, `top_model`, `vault` or `ship`, over `.kit/kit.json`. `kit menu` is the same for the owner, without words |
| `kit owner yes <key> --words "<quote>"` | the owner's yes on record. `tests-<batch>`: to the removed tests which that batch names now |

| File | Holds |
|---|---|
| `roles.json` | the roles. An entry without `model` (`build`, the owner's own chat) is an agent of the coding tool: the guards read it, it gets no file |
| `models.json` | a model's name in the kit: its `id`, `rank` (the strongest highest), `input` limit, `price` for a million tokens |
| `briefs/<role>.md`, `briefs/shared.md` | what the role is told; the shared part stands under each |

**What a project may set**, in `.kit/kit.json`:

| Key | Does |
|---|---|
| `roles.<role of the kit>` | `deny` and `may_spawn` on top of the kit's; another `effort`, or a `model` no stronger than the kit's. Only the agent file of `coordinator` names them, for nobody spawns it: `kit roles gen` after a change. `top_model` never reaches a file |
| `roles.<new role>` | `model`, `effort`, `deny`, `may_spawn`, and `edit`: `.work/**`, `docs/**`, both or `[]`. Its brief is `.kit/briefs/<role>.md`. The strictest rules of the guards hold for it |
| `default_agent` | the agent a new chat opens on: `coordinator` without it, `null` as OpenCode's own settings say. Restart OpenCode after a change. A `default_agent` in the project's `opencode.json` stays |
| `models.<name>` | laid over `models.json`: the `id` on this machine's provider, or a new model with its `rank` |

Any other key of these is refused by name: a project adds, it opens nothing. `deny` takes a tool (`roles.py`, `TOOLS`: those whose ban works) or `{"shell": "npm ci", "why": "<reason>"}`. `may_spawn` takes roles with `"edit": []`. The kit's own table goes through the same check.

**The line under the input** shows the model and the effort a chat really has: what the owner picked by hand for a model stays, and wins over the agent file.

`.kit/briefs/<role of the kit>.md` stands under the kit's own brief.

**What `kit spawn` refuses:** a role that is not in the table, the owner's own session, a role that only runs as a child; a batch that is merged, closed or cannot be read; a reviewer for a commit nobody handed over with `kit ready`; a model the coding tool does not have, or one stronger than `top_model`. It never takes another one instead. A role the state table names no command for needs `--note`.

**The owner's words** are looked up by the engine in the owner's own chats of this project, 7 days back. Words older than the removed tests they allow, or than the setting they replace, are refused. That finds invented consent; it does not prove that they meant this, so the whole message is printed and kept. Without words only a real console counts, and none with an agent's session id in its environment.

**A new role of the kit** is an entry and a brief, nothing else. `on` names the batch state that starts it, `null` means by hand. The guards read the same two files (`guard/git_guard.mjs`); a test holds both readings equal.

After a change of any of these files: `kit roles gen`, then commit the agent files with it. Tests: `kit selftest roles`.
