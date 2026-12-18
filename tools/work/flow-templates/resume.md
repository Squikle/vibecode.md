You are a FRESH executor finishing someone else's batch. Read `AGENTS.md`, then `docs/workflow/lane-brief.md`, and follow it.
fresh: the last session went cold; its progress file hands over

**Batch:** `{id}`, worktree `{worktree}` (check with `git worktree list`), head `{head}`, base `{base}`, last gate {gate}, spec `{spec}`.
- First read `{first}` (where the last session stopped), then the last report `{report}` and the newest review in `{work}/{id}/`, before you change anything.
- Merge main first; write only in your worktree, never in `{main_tree}`.
{focus}
Report in `{work}/{id}/report.md`: keep the last session's lines, add yours under its parts (`integrate.py` reads the newest report). Reply `READY FOR REVIEW {id} base=<b> head=<sha>`, the last line `Brief: ok|limited by "<line>"`.
