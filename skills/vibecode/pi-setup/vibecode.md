---
description: Set up this folder for an agent-built project (the vibecode kit's setup, in pi)
---

Read the skill `{{SKILL}}/SKILL.md` and follow it exactly in this folder; its base directory is `{{SKILL}}`.

This chat runs in pi; these lines change the skill for it:
- With no idea below, ask first, one line: "A new idea (say it in a sentence), or is this folder an existing project?" Then go on at the skill's section 1 with the answer.
- `.pi/` holds the setup's own files (`.pi/prompts/vibecode.md`, `.pi/extensions/vibecode-setup/`): they are not the folder's content.
- pi has no question tool: ask each question in your reply and stop for the answer.
- Every `deploy.py` call takes `--env pi`.
- Models (section 5): the owner's Claude subscription is pi's provider `claude-agent` (the kit's claude-sub.ts on Claude Code's login, no API key): top `claude-agent/opus`, mid `claude-agent/sonnet`, small `claude-agent/haiku`. Never probe them: `pi --list-models` in a shell loads no project extension and lists none of them. Another provider only when the owner names it.
- The hand-off: this same chat goes on as the coordinator (`/coordinator`, solo too), by itself, once the deploy ends; a product pass runs from there through the coordinator's `hop` tool, which comes back to the coordinator when the pass ends. End with one line: "Setup done: this chat goes on as the coordinator." Never tell the owner to open a new session or type a role command.

The idea (may be empty): $ARGUMENTS
