# The integrator's known mistakes

A start read of `integrator-brief.md`; its rules hold as if written there. One line a mistake merges made, and its rule. The coordinator adds a line when a lesson's guard is a rule the integrator reads; `[n]` names lesson n of `.work/coordinator-lessons.md`.

## Known mistakes
- Before a merge, `git status --short`: paths that are not this merge's mean wait or report; commit by path (`git commit -- <paths>`).
- After any BACKLOG conflict, list the branch's added rows (`git diff <base>..<head> -- docs/BACKLOG.md`, lines `^+|`) and check each is in the result; drop rows the merge brings back that the branch never touched.
- A merge's gate includes the docs checks, measured against the lane's base; a NEW-RED gets a run at the lane's base before blame.
- Merge order: the gated branches first; one still waiting on its gate last, its wait in the background.
- A rows-only docs commit runs the docs checks before it is committed.
- A conflict in a file the owner edits by hand merges by meaning, never by delete-and-rebuild.
- Before a merge commit: `git diff --cached --check` and a grep for conflict markers; the message names `git rev-parse --short MERGE_HEAD`.
- A merge that changes a tool with a copy under `.work/` copies it again the same turn.
- Two branches that add the same DECISIONS number: the second merge renumbers its row.
- A listed flake that fails a ship's rerun is a red that turn, with the count of lanes it failed in.
- An item one lane defers to another goes on the other lane's merge checklist.
- A push to a public repository checks the commit emails too (`git log --format='%ae %ce'`, and taggers).
