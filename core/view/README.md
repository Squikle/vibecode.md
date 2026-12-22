# view: what the owner sees, and where to answer

`Now.md` answers four questions without a model: where are we, what waits on me, what can I try, why is nothing running?

| File | Holds |
|---|---|
| `cli.py` | the commands `kit view`, `kit menu`, `kit ask` |
| `show.py` | `kit view`: reads records, git and the engine once, writes the notes, then the page. The only file here that knows where things are |
| `facts.py` | `collect(...)`: what the records say. A bad one costs its own rows and is named under Stuck |
| `now.py` | `page(...)`: the text. `save(...)`: writes only what is new. `stamp`: the one reader of times. `clean`: what Markdown must not read as its own |
| `try_it.py` | what the owner can try, out of a report |
| `files.py` | `Shelf`: every write into the vault. Keeps what the owner wrote, and has git ignore the kit's files |
| `session_note.py` | one note per batch and one for the coordinator's chat |
| `menu.py` | the settings on one screen. `press` and `lines` need no terminal; each change runs `kit owner set` |
| `ask.py` | `asks.json`, and the way an answer goes back |
| `tests/shop.py` | a scratch project with the fake engine, for the tests |
| `tests/busy_day.py` | a busy day as an example; run it to print its page |

- **Never an error for a record or a closed coding tool:** the page names it under Stuck. Only a vault that cannot be written, or that git would store, is refused.
- **The vault may be any folder,** no app needed. The kit answers for `live/Now.md` and all in `live/sessions/`, and git ignores both: `live/` gets a `.gitignore` for them, or the owner's own one needs the lines `kit view` names. Every other file is the owner's, also a copy of the page or a folder of notes under another name. One of theirs in `sessions/` stays as it is, but git ignores it too. `Shelf.check` asks on every run, with two calls of git however many notes there are.
- **The kit writes only over its own words.** The last line of each file holds a digest. A text that differs by one word first goes to `.work/kit/kept/`; `kit view` prints `KEPT` with the path, and the page says it until the owner took the text away. The page of the kit before this one (`files.OLD`) is no text of the owner's, unless a line was added to it. Other line ends, a BOM or a missing last line end are no words (`files.lines`).
- **What to try is never cut.** A step that does not fit is left out whole, with all after it, and the line names the report. After the merge the lane's folder in it reads as the main checkout (`show._report`).
- **`Nothing waits on you` stands only when every record was read.** A new source goes through `Trouble` in `facts.py`, which sees to that.
- **A job moves only with a sign of life** of the session that owes the next step (`now.work`): under Stuck when it failed, stopped or never began, `silent` after 70 minutes, with the time each.
- **A clock time, never an age** (`now.clock`), and in a note with its date: nobody may write the file anew before it is read. Without sessions to read, a note still gets its first line.
- **See the page:** `python -I -X utf8 core/view/tests/busy_day.py`
- **A row that cannot be made costs only itself:** `facts.collect` makes a page of each job, question and message alone, and names under Stuck what fails.
- **A stop after the merge** is no lost work: the row says that the work is in the main version and what stands still (`now.left_undone`). `tests/test_pairs.py` holds every pair of a state with a stop, an end or a bad record.
- **A new state of a batch** gets its sentence in `MOVING`; one that depends on more gets it in `work` or `in_line`.
- **A row says what happens next and who does it.** No id, sha, branch or test name, only titles. An id that is a plain word (`undo`) turns into its title wherever code wrote it.
- **At most 5 rows a section.** The others go under "The rest", so nothing is lost and the top stays on one screen.
- **The date line** is why a dead tick shows: nobody renews it. With no other news it is renewed at most every 5 minutes.
- **"Today" starts at 06:00,** as work goes on past midnight.
