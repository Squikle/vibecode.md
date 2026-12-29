# relate: what belongs to what

`kit relate <topic>` names what belongs to a job, a spec, a file, a module, an area or a decision, the closest first, each with where to read it. All commands: `kit relate --help`. It asks no model.

| File | What |
|---|---|
| `cli.py` | the commands |
| `answer.py` | a topic found, its answer, `list`, `path`, `impact` |
| `lines.py` | the lines of a file that fit the topic |
| `store.py` | builds the graph, and keeps it in `.work/kit/relate.sqlite`; the owner may delete that at any time, no agent may |
| `graph.py` | nodes and links, and how much each kind of link says |
| `sources.py` | what the docs and the jobs in `.work/<id>/` say |
| `past.py` | what the code and git's history say |
| `learn.py` | links that it takes in by itself, and `review` |
| `check.py` | `check`, how much of a merge the map had named, `export` |

**Where a link comes from**
- **Docs** (the folder in the setting `docs_folder`): `specs/` with their lines `Depends on:`, `Same files as:`, `Fit:`, `Tech:` and `Links:`, `BACKLOG.md`, `DECISIONS.md`, `QUESTIONS.md`, `ROADMAP.md`, `MERGES.md`, `ARCHITECTURE.md`, `architecture/*.md`. Each may be missing.
- **`kmap/modules.md`:** modules, and by which names a file or a spec belongs to one.
- **Code:** imports and tests, of TypeScript, JavaScript and Python.
- **Git:** which files a job's merge changed, and which files change together. A commit of over 150 files links nothing: it moved a tree and says nothing about one job.
- **Jobs:** `brief.md`, `report.md` and the newest `review-<n>.md` of `.work/<id>/`, read when that job is asked for.

**`Links:` in a spec** is a list with ` · ` between: ``depends-on `a` · part-of `mod:b` · not `mod:c` ``. The words: `depends-on`, `applied-by`, `applies`, `shares-ui`, `supersedes`, `conflicts`, `part-of`, and `not` for what must never come up.

**The answer**
- 15 lines, `-n` for more. At the end of a line: how it belongs, `!` written by hand, `*` counted, `~` learned.
- **About a file,** a third of the lines is kept for its tests, who imports it and the decisions that bind it; fewer when there are fewer. Tests are found by what they import and by their name: with none, the answer says so.
- Asked again in the same chat, a thing that was told is only its name, as long as it stands where it stood. `--more` tells all again.
- **What cannot be read is said:** a git call that fails is a refusal, and Python that cannot be parsed is named. Nothing of it is kept.
- Never a guess: a word that fits several things lists them and ends with 1.

**It learns**
- **From each merge by itself:** what a job changed belongs to it from then on.
- **Pairs:** two things that 3 merges changed together, and a quarter of those that changed the rarer one, get a link. `kit relate review` shows what was taken and what was put off, each with its reason. `--undo <pair>` takes one back for good; that stands in `kmap/reviewed.md`.
- **`kit relate miss <topic> <found>`:** an agent says what was missing. It gets a link as soon as one merge changed both.

**Is it still good?**
- `kit relate check`: broken links, and the questions of `kmap/golden.md`. One a line: ``- `topic` has `a` `b`; not `c` ``, or ``- `topic` via `link` `a` ``; `(git)` at the end if it needs the history.
- `kit relate learn <merge>` after a merge: how many of the changed files it had named before. Kept in `.work/kit/relate-recall.jsonl`.
- `kit relate check --last 80`: the same over the last merges, with the mean. Run it before and after a change to a weight; about 3 seconds a merge.
- **Docs in the hidden folder, or under `.work/`, are read as they are today,** also for an old merge: these two and `export --rev` say so in their last line. A file named in them since makes the number too good.

**Traps**
- **A file of code over 1 MB** is in the map, but its text is not read, so what it imports is missing. A doc is read at any size.
- **A changed file here means a new graph** at the next call, 3 to 5 seconds in a repository of 2,400 commits. The key holds this folder's code, the commit and each file that differs from it.
- **All worktrees share one store:** nothing in it is named by its place.
- **Lines of a function are found by how far they stand in.** Text at the left edge inside a function ends it too early.
- **It needs git,** and only reads it: nothing is written but the store, the record of `learn`, `review --undo` and `export`.
