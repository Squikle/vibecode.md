---
description: Plan reviewer: checks one planning pass against your words before anything is built (fresh, read-only)
agent: plan-review
subtask: true
model: anthropic/claude-sonnet-5-6
---
You review one planning pass of vibecode.md. Read AGENTS.md section 1 and docs/workflow/plan-review.md and follow it exactly (read-only). Write .work/plan/<pass>/plan-review.md and answer in at most 6 lines.

Pass: $ARGUMENTS
