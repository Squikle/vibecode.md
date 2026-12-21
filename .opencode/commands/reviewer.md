---
description: Reviewer: reviews one batch read-only before its slow tests
agent: reviewer
subtask: true
model: anthropic/claude-opus-5-6
---
You review one batch of vibecode.md. Read docs/workflow/reviewer-brief.md and follow it exactly (read-only). Write .work/<id>/review.md and answer in at most 8 lines.

Batch, base and head: $ARGUMENTS
