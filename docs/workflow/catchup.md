# Catch up (`/catchup`)

For the owner back after time away, or for a session handed a tangle of updates: four stages, in order. Dumping raw updates into the chat hides the real decisions; this reads the live state, writes it down in reading order, names the constraint behind the questions, then walks the decisions one at a time. Change no code.

## 1. Read the live state today

Never from a summary, a checkpoint or an earlier recap: each is a lead, not the state.

- **Each repository:** this one, and each outside code repository the work is in (a `git -C <dir>` entry of `outward_allow`, a lane's tree): `git status`, `git log --oneline -20 main`, `git worktree list`, the branches and which are pushed; this one's newest gate results (`.work/ci/<sha8>.json`, their `line`).
- **The plan:** `docs/BACKLOG.md` (open rows in order), `docs/HANDOVER.md` section 1 (what is built), `docs/QUESTIONS.md` (open questions, known reds), `docs/MERGES.md` and `docs/ROADMAP.md`, each by grep or section.
- **Work in flight:** each `.work/<id>/` with a report or a review: its last verdict line (`READY FOR REVIEW`, `READY TO MERGE`, `CHANGES NEEDED`).
- **Outside the repositories,** read verbs only, the owner's own newest messages included: each open PR or MR (its checks, unresolved threads, approvals, what it waits on), each tracker item the work names (status, assignee, newest comment), a chat thread.

Sort what you found before any recommendation:

| Bucket | What goes in | Each one carries |
|---|---|---|
| **Verified** | read from a live source today | its source: a path, a sha, an id, a thread and time |
| **Unknown** | missing, conflicting or not checked | `UNVERIFIED`, and the check or the person that settles it |
| **Waits on someone** | a person, a review, an access, a release window | who, the exact ask, since when |

Settle what a check can settle and draft what can be drafted. Bring the owner only real decisions (direction, a trade-off, a risk) and approvals (a merge, a message to a person, a step that cannot be undone).

## 2. Write it down in reading order

The state lives in a file; the chat points at it.

- **One overview on top:** a table `Item | Status | Owner / waits on | Links | Next action`, the evidence under it, so a skim takes seconds and no fact is lost.
- **Each fact in one place,** linked by path and section (`docs/QUESTIONS.md#<n>`), never copied: a copy drifts.
- **Top to bottom:** the overview, then a part per stream (its facts, its limits), then the action queue (decisions, drafts to approve, next steps).

Write it to `<main tree>/.work/catchup/<YYYY-MM-DD>.md`. A tracked doc changes only by the role whose brief owns it: name the edit in the action queue instead.

## 3. Name the root constraint

When the questions cluster or repeat, or a question is a symptom of a boundary nobody named (an architecture limit, an ownership line, a dependency order, a deadline), stop answering one by one. Lead with:

```markdown
**Core mental model**
- **Constraint:** <the hard boundary or shared root cause>
- **Mechanism:** <how the moving parts interact>
- **Implication:** <what it forces or rules out across the open questions>
- **Lever:** <the one decision or change that unlocks the rest>
```

Then ask whether it matches the owner's view, and where it does not, before you build a plan on it.

## 4. Walk the decisions

- **One decision a step,** the most leverage first: the pick and why in one or two sentences, a table `Option | Upside | Trade-off / risk | Reversibility`, then the exact next action (a command, a draft to approve, a session to start).
- **Asks to other people:** each with its recipient, a send-by hour in their time zone (early enough for a reply the same day) and a fallback if none comes. A draft only: it is sent on the owner's yes.
- **The rest in time-boxed blocks,** with gaps between them, inside the hours the owner works: judgment calls in their sharpest block, mechanical reviews in another; never over their focus time or buffer.

## Done when

- [ ] Every live source read today; verified, unknown and waiting items apart, each with its source or its check.
- [ ] Only real decisions and approvals reach the owner; the rest was checked or drafted.
- [ ] The state is in `.work/catchup/<date>.md`: an overview table on top, each fact once and linked, top-down order.
- [ ] Clustered questions got a `Core mental model` block, confirmed before more was built on it.
- [ ] Decisions walked in order (pick, why, table, next action); each outside ask has its hour and fallback.
