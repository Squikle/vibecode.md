# Rules for `.opencode/`

Loaded with a file here (root `AGENTS.md` section 3, "Nested rules"); the root rules hold too.

- **`agents/` and the commands' `model:` lines are generated:** change `tools/work/roles.json`, then `python3 -I -X utf8 tools/work/roles.py gen`; a hand edit there is overwritten.
- **A placeholder (a name in double braces) left in an agent's head drops that agent without a word** (`opencode debug agents` no longer lists it): check the list after an edit.
- **A plugin that crashes or cannot judge lets the call through and says so on stderr,** never stops the work; it reads no file unless a call matches.
- **`plugins/nested-rules.js`** brings a worktree's nested `AGENTS.md` files to a session started in another worktree of this repository.
