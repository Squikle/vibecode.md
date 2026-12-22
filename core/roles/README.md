# roles: who may do what

`roles.json` holds one entry per role. A project's `.kit/kit.json` adds to it, and `kit roles gen` makes the coding tool's agent files from both.

| Command | Does |
|---|---|
| `kit roles gen` | writes the agent files; `ROLES 3 written`. The same input makes the same bytes |
| `kit roles check` | `ROLES ok`, or a refusal: a wrong entry, a brief over its limit, an agent file edited by hand or left over, a model the coding tool does not have or with another input limit |

| File | Holds |
|---|---|
| `roles.json` | the roles. An entry without `model` (`build`, the owner's own chat) is an agent of the coding tool: the guards read it, it gets no file |
| `models.json` | a model's name in the kit: its `id`, `rank` (the strongest highest), `input` limit, `price` for a million tokens |
| `briefs/<role>.md`, `briefs/shared.md` | what the role is told; the shared part stands under each |

**What a project may set**, in `.kit/kit.json`:

| Key | Does |
|---|---|
| `roles.<role of the kit>` | `model`, `effort`, `brief_tokens` in place of the kit's; `deny`, `may_spawn` and `agent.git_argv`, `main_commit`, `outward_allow` on top of them; `edit` only narrower. Any other key is refused |
| `roles.<new role>` | a whole entry, with its brief in `.kit/briefs/<role>.md` |
| `models.<name>` | laid over `models.json`: the `id` on this machine's provider, or a new model |

`.kit/briefs/<role of the kit>.md` stands under the kit's own brief.

**A new role** is an entry and a brief, nothing else. `on` names the batch state that starts it, `null` means by hand. The guards read the same two files (`guard/git_guard.mjs`); a test holds both readings equal.

After a change of any of these files: `kit roles gen`, then commit the agent files with it. Tests: `kit selftest roles`.
