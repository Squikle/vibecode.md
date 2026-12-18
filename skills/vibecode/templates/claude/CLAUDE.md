# {{PROJECT}}: Claude Code's pointer to AGENTS.md

@AGENTS.md

- **The rules are `AGENTS.md`** (imported above) and the briefs it names; this file adds none, so OpenCode and Claude Code sessions work by one text.
- **Roles:** `.claude/agents/<role>.md` and `.claude/commands/<name>.md` are generated from `tools/work/roles.json` by `python3 -I -X utf8 tools/work/roles.py gen`; edit the registry, never them.
- **Start:** `claude --agent <!-- if:team -->coordinator<!-- endif --><!-- if:solo -->product<!-- endif -->`, then type `/<!-- if:team -->coordinator<!-- endif --><!-- if:solo -->product<!-- endif -->`.
- **Seat handover:** if `.work/seat-handover.md` exists and is newer than the checkpoint (`.work/coordinator-now.md`), read it first: `vibecode switch claude` wrote it when the seat moved here from another env (its lanes, state, open pins).
- **Hooks** (`.claude/settings.json`; `tools/work/claude_hook.sh` runs `tools/work/claude_hook.py` with `SPAWN_GATE_PYTHON`, else `python` on Windows, else `python3`): after a compaction or a resume the coordinator gets its core, checkpoint and state again; every subagent call passes `roles.py gate` first.
- **Lanes outlive the chat:** Claude Code runs no service, so closing this chat ends its subagents and background shells. Start a lane that must run on with `python3 -I -X utf8 tools/work/claude_lane.py start <id> <worktree> <brief file>` (the gate, then a headless `claude -p --agent builder` out of this chat's process tree; events in `.work/lanes/<id>.jsonl`); `claude_lane.py list` shows each lane, running or done, and its `claude --resume <session>` line.
- **A closed chat resumes** with `claude --agent <!-- if:team -->coordinator<!-- endif --><!-- if:solo -->product<!-- endif --> --continue` in this folder (its newest session); its lanes ran on meanwhile.
