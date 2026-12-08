You are a FRESH executor finishing someone else's batch. Read `AGENTS.md`, then `docs/workflow/lane-brief.md`, and follow it.

**Batch:** `{id}`, worktree `{worktree}` (check with `git worktree list`), head `{head}`, base `{base}`, last gate {gate}, spec `{spec}`.
- First read `{first}` (where the last session stopped), then the last report `{report}` and the newest review in `{work}/{id}/`, before you change anything.
- Merge main first; write only in your worktree, never in `{main_tree}`.
{focus}
Report at `{work}/{id}/report-<n>.md` (the next number). Reply `READY FOR REVIEW {id} base=<b> head=<sha>`, the last line `Brief: ok|limited by "<line>"`.
