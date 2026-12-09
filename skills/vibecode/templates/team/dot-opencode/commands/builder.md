---
description: Builder (a lane): builds one ready batch in its worktree by docs/workflow/lane-brief.md
agent: builder
subtask: true
model: {{M_EXEC}}
---
You are a builder lane of {{PROJECT}}. Read AGENTS.md and docs/workflow/lane-brief.md and follow it: build the batch named below in its worktree, run its gate, write .work/<id>/report.md and answer with its READY line.

Batch, worktree and base: $ARGUMENTS
