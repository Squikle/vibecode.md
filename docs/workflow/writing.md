# Writing: write it final the first time

Every session that writes a tracked doc, a spec, a brief, a report or a ledger line reads this first. The librarian fixes drift, not drafts.

- **Lose no fact:** numbers, paths, commands, names, dates, decisions and reasons stay; cut empty words.
- **Exact:** a number, not "some"; a `file:line`, not "the helper"; a date, not "recently"; a name, not "it".
- **No open deferral** ("port later", "for now", "eventually", "TBD"): every read takes "later" as "not now". A thing not done gets a row id, or a trigger and an owner.
- **One fact per line;** a table for three or more alike; paragraphs at most 3 lines; each fact once, elsewhere a pointer.
- **No filler** (a recap, "note that"); uncertainty once: `UNVERIFIED` or "my guess".
- **Before saving:** rewrite a line a newcomer could read two ways or not act on alone.
- **A rule with a trigger** lists its exceptions, and none covers the trigger case; a path or glob a rule names is checked against the tree first.
- **Over budget:** archive built or dated parts with a pointer; never squeeze facts out (`librarian.md`, "Over budget").
- **Paths, commands, flags and values in backticks.**

## Reply shapes

A session's last reply is read by a script or a busy owner, so its shape is fixed:

| Who | The reply |
|---|---|
| Any session to the owner | `AGENTS.md` section 1: the answer first, a failure or a skipped step in it |
| An executor done building | `READY FOR REVIEW <id> base=<sha> head=<sha>`, then `Brief: ok` or `Brief: limited by "<line>"` |
| A reviewer | `READY TO MERGE <id> head=<sha>` or the verdict, the count per severity, the top three findings |
| A spawned session of any role | its brief's last line, then `Brief: ok` or `Brief: limited by "<line>"`: the brief line that kept it from the right thing |
| A report | its brief's headings, in their order; a heading with nothing under it says `none` |
