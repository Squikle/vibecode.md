# plan: wishes in order, specs, and decisions that hold

`kit plan list` shows every wish with what keeps it from its start, `kit plan word "<their words>" --rows <ids> --top` puts it where the owner wants it, `kit plan next` says what comes next. `kit decide "<decision>" --words "<their words>"` writes down what a later job must obey. The project's own docs hold all of it, in the form they have.

| File | What |
|---|---|
| `cli.py` | arguments and answers |
| `rows.py` | which row may start, a new row, a row that is done; most of what other parts call |
| `book.py` | the backlog as it stands in its file |
| `word.py` | a move of rows, by the owner's word or the coordinator's, and what stands against that word |
| `log.py` | the log of the moves, and the newest one of each row |
| `yes.py` | the owner's message: found in their chat, kept whole, and whether it is their word on a row |
| `decisions.py` | decisions, their numbers, which of them bind a job; open questions |
| `passes.py` | a planning pass: its rows wait for a review |
| `check.py` | what in the plan does not hold |
| `names.py` | a row's name and number, given once for all lanes |
| `table.py` | a table in a doc, read and changed without touching anything else |
| `docs.py` | the one place that knows the folder of the docs; how a change is written and committed |
| `forms/` | what a doc looks like at its first use |

## Commands

| Command | Does |
|---|---|
| `kit plan list [--ready] [--all]` | the rows in order, each `READY` or with the reason why not; the first 40 without `--all` |
| `kit plan add <id> "<title>" [--spec] [--words "<theirs>"] [--pass <pass>] [--status <s>] [--waits "<ids>"] [--same "<ids>"] [--top / --after / --before] [--set <column>=<text>]` | a new row, at the end unless you say where. `--spec` makes its file, with their words in it |
| `kit plan word "<words>" --rows <ids> --top / --after <id> / --before <id> / --hold / --drop` | moves, holds or drops rows by the owner's word and keeps their message. Also `--needs "<role>: <what>"` (held for somebody), `--status "<text>"` (`--status ready` lifts a hold), `--dry-run` |
| `kit plan word "<why>" --by coordinator ...` | the coordinator's own move. Refused when it would stand against the owner's word, and when it would open or drop a row whose status begins with `held` and names the owner: that takes their words |
| `kit plan next` | the first row that may start, and why each one before it may not |
| `kit plan done <id>` | the row leaves the table, its spec goes to `specs/done/`. A merge does the same by `rows.landed`. Refused for a row on hold for the owner, as a drop is |
| `kit plan check [--days <n>]` | `WRONG`: exit 1. `LOOK`: worth a look |
| `kit plan pass <pass> --rows <ids>` | puts rows that are there into a planning pass; in the status of one that still needs grooming these two words become `ready`, and the rest of it stays |
| `kit plan pass <pass> --more "<why>"` | one more review of it than the usual two; the reason stays in its `pass.md` |
| `kit plan checked <pass> --verdict <file> [--architect]` | counts a review of that pass; a yes opens its rows |
| `kit plan for <id> [--touch <paths>]` | the spec and each decision that binds the job, as `file:line: number: sentence` |
| `kit plan question "<text>" --choice "<what is taken until then>"` | an open question into `QUESTIONS.md` |
| `kit plan docs` | which docs are there, and what makes the others |
| `kit decide "<decision>" --words "<theirs>" / --why "<reason>" [--binds "<files, jobs>"] [--under "<heading>"]` | a dated decision |

## What it keeps to

- **The table is the order, and `#` is a row's own number:** it never changes when rows move. Two forms are read: one with `Waits on` and one with `Waits for`, with any further columns.
- **A change writes the named rows and no other line,** byte for byte, with the file's own line ends. A row that stands there twice, or is named twice: nothing is written.
- **It commits what it wrote, and nothing else.** An open edit in the main checkout would hold up every merge of that file. Did somebody have open edits there before, it writes, does not commit, and prints the command. That command takes those edits along: who made them runs it, an agent that did not make them asks the owner first.
- **A run that was cut is ended by the same command.** The log and the spec are written first, the backlog last. `.work/kit/plan-cut.json` knows what a run was about to write, so the next one commits that too, unless somebody has changed the file since.
- **What somebody saves in the meantime is not lost:** right before a write the file is read again. Is it another one by then, the command refuses. Changed between the write and the commit: nothing is committed, and the answer says so.
- **From one table to another** a row's cells go under their own headings. A cell with text and no such column there: refused, nothing is written.
- **On `main` it takes the lock of `kit merge` as well:** a table read before a merge landed would bring the merged row back.
- **Each doc is made at its first use, and only that one.**
- **The log `log/order.md`:** `WORD` is the owner's, `ORDER` the coordinator's, `DONE` a row that left without a spec to show for it. A `WORD` has the first line of their message, its time (`at`) and its chat. The stamp `(owner <date>)` ends the row's status; a table that has another word there keeps its word.
- **A name is given once.** `.work/kit/row-numbers.md` knows it before the lane that took it has merged. A project with the older kit's `.work/watch/row-numbers.md` goes on with that one.
- **What the owner placed or dropped, only their words move again.** The coordinator cannot drop a row that has a word of theirs. A row they dropped comes back only with `--words`, and `stops` names it until then.
- **Their word counts only when all four hold.** One function asks for every command here, `yes.check` behind `yes.need`, and a refusal says which one fails:
  1. **They typed it, or chose it in the question window.** The quote is looked up in their own messages of the last 7 days. What a program posts into a chat is not theirs.
  2. **It is tied to what they answered:** to the question that the answer was given to, or to the agent's message before a typed one. Never to a text that came after it.
  3. **Nothing of theirs about the row is newer.** Older words are refused for every move, words of the same time are fine. After a drop or a hold only what they wrote later counts. "Newer" is what a command has taken in; what they wrote in the chat since is shown under `AFTER it they wrote`, and whoever reads it judges: always the next message, then the newest that name the row, three in all, with the number of those left out. `kit decide` has no row and shows the next message only.
  4. **It names the row, itself or by what it answers:** by the title, or by the id in backticks (one with a `-` in it also without). In their own message the row's number will do too: `P12` as a word of its own, or a line that is nothing but `12 go`. In what it answers no number counts, for an agent names many a row by its number in passing; nor does one that no row has, or that two have. A message of the agent that is nothing but `·` is passed over: they answer the one before it. Of a long title the part up to the first `:`, `;`, `.` or bracket is enough, when it is three words or more and no other row begins so. A title of one or two words names nothing: use the id. A new row by `plan add --words` is made from the message, so it needs no name in it; one that they dropped before does.
- **Refused as their word, a move that goes against no word of theirs is still open as the coordinator's:** the same command with `--by coordinator`, logged as `ORDER`. Words from another program, where nobody can look them up, go that way: say in the words where they wrote it. `plan add` goes without `--words`, `kit decide` with `--why`. A decision is about no row, so only 1 and 2 are asked.
- **Always the whole message.** No code can tell what somebody meant, so the answer shows all of it with what it answers, and whoever reads it judges. `.work/kit/words.json` keeps both, where no role may write. The log and the decision have its time and its first line, the log its chat too; the spec has all of it. So a text that they pasted into that message goes into git with it.

## When a row may start

All of these: each part of its status is known to say nothing against it; it waits for no open row; no pass holds it; the owner did not drop it; its spec is there when it names one; it has no job yet, and no row on the `Same files as` list is being built.

- **The status** begins with `ready` (also `ready to build`, `ready to start`, `optional, ready`) or `starts with a measurement` (spike, reproduction, reading, test, case, trace, probe). Behind it, between `;` or `,`: a weight (`light`, `heavy`, `small`, `low priority`), a size (`½ day`, `~2 h`), `research`, `one lane`, `beside any lane`, `no behaviour change`, or the stamp `(<who> <date>)`. ``once `a` is merged`` counts once `a` is done.
- **Any other text** makes it `look: <the text>`: `list` and `next` show it, and nothing starts. Somebody reads it. Nothing in the way: `kit plan word "<what they saw>" --by coordinator --rows <id> --status ready`; the log keeps the old text. Something in the way: into the `Waits on` cell, or `--needs`.
- **The waits:** rows by name or number, with a remark in brackets, or a bare `nothing`, `none`, `no` or `-`. Any other text holds the row.
- **Done** is a row with a spec in `specs/done/`, a merged job, a `DONE` line, its line in `reports/archive/backlog-merged.md`, or its name in a heading or a table of `MERGES.md`.
- **A new row needs planning first** (`needs grooming`), unless it comes with `--pass` or `--status ready`.

## A planning pass

`kit plan add ... --pass <pass>`, or `kit plan pass <pass> --rows <ids>` for rows that are there, writes them into `.work/plan/<pass>/pass.md` with the time, and holds them. A row in several passes: the one it came into last counts, whatever its name; by name only where no time stands, as in the older kit's files. The plan reviewer writes a file with a line that begins with `PLAN OK`, `PLAN OK WITH NOTES` or `PLAN CHANGES`, or with `Verdict:` and one of them; `kit plan checked` counts it. After two reviews that ask for changes the architect decides, with `--architect`, or one more is opened with its reason, `kit plan pass <pass> --more`. A yes counts as a review too, so new rows after two reviews go into a pass of their own; a row that had both reviews may not: that would be a third with no reason given.

## Numbers of decisions

On `main` a decision gets the next number. A lane writes `DNEW-<its branch>`, and the merge gives the number: two lanes would take the same one. `rows.by_hand(tree)` finds the numbers that nobody handed out. In a lane that is every number which `main` did not have where the lane last took it in, so ask before the merge gives the numbers. On `main` it is one that came by a commit which is neither a merge nor `Decide <n>: ...`, from the first such commit on.

A decision binds a job when its row names the job or a file the job touches, or when the job's spec cites its number. The one that changed it comes right behind it.

## For other parts

| Call | Gives |
|---|---|
| `plan.rows.order()` | every name, the first one first |
| `plan.rows.next_up()` | the first row that may start or None, and the ones before it with the reason |
| `plan.rows.stops(id)` | why nobody may start it: its plan is not checked, it is on hold, or the owner dropped it. Else `""`. `next_up` never offers such a row |
| `plan.rows.why_not(id)` | any reason, also one that passes by itself, such as a wait; `""` when it may start, None when it is no row |
| `plan.passes.full(pass)` | has it had all the reviews it may have, two and one for each `--more` |
| `plan.passes.rounds(pass)` | how many reviews a pass has had; what the architect decides is none |
| `plan.yes.heard(quote, row)` | the owner's message about this row, or None, and why it does not count. The quote is their whole message, as `kit plan word` showed it; `plan.yes.show(message)` is the text to print. Nothing once the row is done, dropped or on hold, once a command took in something newer of theirs about it, and never from a file that git tracks |
| `plan.yes.said(quote, row)` | the same as True or False |
| `plan.rows.about(id, touch)` | the lines of `kit plan for` |
| `plan.rows.landed(tree, id)` | takes the row out in that checkout: the changed files. Not committed; a second call changes nothing |
| `plan.rows.by_hand(tree)` | the lines about numbers written by hand |

**`said` means "they wrote this about the row": neither to which step, nor that it was a yes.** It is True for a "no" too. For a row made by `plan add --words` it means: the row was made from this message. A guard shows the message, the question before it and what they wrote after it (`yes.show`), and opens nothing on `said` alone.

**Not here:** cutting a big plan into parts (`split`, `in`, `answer`, `freeze`, `show`).
