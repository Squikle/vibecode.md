# view: what the owner sees, and where to answer

`Now.md` answers four questions without a model: where are we, what waits on me, what can I try, why is nothing running?

| File | Holds |
|---|---|
| `cli.py` | the commands `kit view`, `kit menu`, `kit ask` |
| `show.py` | `kit view`: reads records, git and the engine once, writes the notes, then the page. The only file here that knows where things are |
| `facts.py` | `collect(...)`: what the records say. A bad one costs its own rows and is named under Stuck |
| `now.py` | `page(...)`: the text. `save(...)`: writes only what is new. `stamp`: the one reader of times. `clean`: what Markdown must not read as its own |
| `files.py` | `Shelf`: every write into the vault. Keeps what the owner wrote, and keeps the kit's files out of git |
| `session_note.py` | one note per batch and one for the coordinator's chat |
| `menu.py` | the settings on one screen. `press` and `lines` need no terminal; each change runs `kit owner set` |
| `ask.py` | `asks.json`, and the way an answer goes back |
| `tests/busy_day.py` | a busy day as an example; run it to print its page |

- **Never an error for a record or a closed coding tool:** the page names it under Stuck. Only a vault that cannot be written, or that git would store, is refused.
- **The vault may be any folder,** no app needed. In a repository, each file of the kit's that git would store gets its own line in `live/.gitignore`; a file of the owner's never does. `Shelf.guard` looks at all of them on every run, with one call of git: what was hidden once may be seen after a `git init`.
- **The kit writes only over its own words.** The last line of each file holds a digest. A file that differs by one byte is first kept beside, as `Now (your copy).md`, and `kit view` prints `KEPT` with its path.
- **`Nothing waits on you` stands only when every record was read.** A new source goes through `Trouble` in `facts.py`, which sees to that.
- **A job moves only with a sign of life** of the session that owes the next step (`now.work`): under Stuck when it failed, stopped or never began, `silent` after 70 minutes, with the time each.
- **A clock time, never an age** (`now.clock`), and in a note with its date: nobody may write the file anew before it is read. Without sessions to read, a note still gets its first line.
- **See the page:** `python -I -X utf8 core/view/tests/busy_day.py`
- **A new state of a batch** gets its sentence in `MOVING`; one that depends on more gets it in `work` or `in_line`.
- **A row says what happens next and who does it.** No id, sha, branch or test name, only titles. An id that is a plain word (`undo`) turns into its title wherever code wrote it.
- **At most 5 rows a section.** The others go under "The rest", so nothing is lost and the top stays on one screen.
- **The date line** is why a dead tick shows: nobody renews it. With no other news it is renewed at most every 5 minutes.
- **"Today" starts at 06:00,** as work goes on past midnight.
