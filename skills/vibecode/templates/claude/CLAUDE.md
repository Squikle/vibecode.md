# {{PROJECT}}: Claude Code's pointer to AGENTS.md

@AGENTS.md

- **The rules are `AGENTS.md`** (imported above) and the briefs it names; this file adds none, so OpenCode and Claude Code sessions work by one text.
- **Roles:** `.claude/agents/<role>.md` and `.claude/commands/<name>.md` are generated from `tools/work/roles.json` by `python3 -I -X utf8 tools/work/roles.py gen`; edit the registry, never them.
- **Start:** `claude --agent <!-- if:team -->coordinator<!-- endif --><!-- if:solo -->product<!-- endif -->`, then type `/<!-- if:team -->coordinator<!-- endif --><!-- if:solo -->product<!-- endif -->`.
- **Hooks** (`.claude/settings.json`, `tools/work/claude_hook.py`): after a compaction or a resume the coordinator gets its core, checkpoint and state again; every subagent call passes `roles.py gate` first.
