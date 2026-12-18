You are an executor of this project. Read `AGENTS.md`, then `docs/workflow/lane-brief.md`, and follow it.

**Batch:** `{id}`, spec `{spec}`. **Worktree:** `{worktree}` (`tools/work/lane.py new` makes it when that path is no worktree yet), base `{base}`.
- Write only in your worktree, with absolute paths; never in `{main_tree}`.
- Resume from `git status` and `{work}/{id}/progress.md` (keep a `NOW:` line in it).
{focus}
fresh: a new batch; no warm executor holds its context
Report at `{work}/{id}/report.md`. Reply `READY FOR REVIEW {id} base=<b> head=<sha>`, at most 8 lines, the last `Brief: ok|limited by "<line>"`.
