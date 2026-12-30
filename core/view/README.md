# view: what the owner sees, and where to answer

`Now.md` answers four questions without a model: where are we, what waits on me, what can I try, why is nothing running?

| File | Holds |
|---|---|
| `cli.py` | the commands `kit view`, `kit menu`, `kit ask`, `kit words` |
| `words.py` | `kit words`: what the owner said in 7 days in every chat, the newest first, whole and as typed, and where it stands, found by 6 words in a row in briefs, `asks.md`, backlog, specs and docs; no model is asked. A place holds a message only if it was written after it, and a finished file with words they said before too leaves it open: "and they said it before too". A numbered wish that is open or not done stands there however old it is; a shortened chat gets it until it is done. `kit words --after <chat>`: what a shortened chat is told, the goal of all the work and the core values first (`roles/goal.py`), in each chat of the project, also one that another chat started; that one then gets its order again, word for word. `kit words --first <agent>`: the goal and the core values alone, for a chat that no order began. `kit words <job>`: all that is on one job, merged or not. What they quote of an agent has that agent and the time before it (`../engine/README.md`). A sentence under 4 words proves no place and is shown as "too short to look up". What a shortened chat of the coordinator gets back, and how a message leaves that, stands below, "What comes back after a cut" |
| `show.py` | `kit view`: reads records, git and the engine once, writes the notes, then the page. With `--print` it also says in the terminal what waits on the owner, what they can try, who works and which jobs wait: what `/whatsup` shows, but for the chats' links. The only file here that knows where things are |
| `facts.py` | `collect(...)`: what the records say. A bad one costs its own rows and is named under Stuck |
| `data.py` | `now.json`: what the page knows, for a program. Its fields are at the end of this file |
| `now.py` | `page(...)`: the text. `save(...)`: writes only what is new. `stamp`: the one reader of times. `clean`: what Markdown must not read as its own |
| `others.py` | asks the other parts (cost, estimates, walked steps, night, watch, upkeep, planning, backlog); one that is not there gives `None`, one that fails its error |
| `pins.py` | the owner's pins, through the news plug-in's own `pins.js`: written, closed and opened again by code |
| `notice.py` | the system's notice when something new waits |
| `try_it.py` | what the owner can try, out of a report (`branch/to_try.py` reads it) |
| `chat.py` | what the kit prints under a command of the owner's chat: what is merged, what is not, which question waits; and once in each coordinator's chat that `.work/goal.md` is missing (told: `.work/kit/no-goal.json`) |
| `files.py` | `Shelf`: every write into the vault. Keeps what the owner wrote, and has git ignore the kit's files |
| `session_note.py` | one note per batch and one for the coordinator's chat |
| `menu.py` | the settings on one screen. `press` and `lines` need no terminal; each change runs `kit owner set` |
| `ask.py` | `asks.json`: a question, what each answer does, what waits for it and how long the asker waits; and the way an answer goes back |
| `mark/sign.tsx` | the sign `◆ vibecode` before the folder's path under OpenCode's input box, in chats whose folder is a project on the kit; under 100 columns `◆` alone |
| `mark/on_core.js` | is this folder such a project? |
| `mark/tui.js` | the same sign as the `vibecode` command hands it to OpenCode |
| `tests/shop.py` | a scratch project with the fake engine, for the tests |
| `tests/test_others.py` | each shape the other parts agreed on, missing, broken and whole |
| `tests/busy_day.py` | a busy day as an example; run it to print its page |

- **The sign asks for the folder of the chat that is shown.** OpenCode loads a project's screen plugins when it starts in that project, then draws them in the tabs of every folder. Started elsewhere by the `vibecode` command it gets the sign for that run (`with_sign` in `vibecode_cli.py`); started there as plain `opencode` it shows none, in a tab of the project neither.
- **The sign never says that it failed:** without it nothing is missing.
- **Never an error for a record or a closed coding tool:** the page names it under Stuck. Only a vault that cannot be written, or that git would store, is refused.
- **The vault may be any folder,** no app needed. The kit answers for `live/Now.md` and all in `live/sessions/`, and git ignores both: `live/` gets a `.gitignore` for them, or the owner's own one needs the lines `kit view` names. Every other file is the owner's, also a copy of the page or a folder of notes under another name. One of theirs in `sessions/` stays as it is, but git ignores it too. `Shelf.check` asks on every run, with two calls of git however many notes there are.
- **The kit writes only over its own words.** The last line of each file holds a digest. A text that differs by one word first goes to `.work/kit/kept/`; `kit view` prints `KEPT` with the path, and the page says it until the owner took the text away. The page of the kit before this one (`files.OLD`) is no text of the owner's, unless a line was added to it. Other line ends, a BOM or a missing last line end are no words (`files.lines`).
- **What to try is something to run or open.** `kit ready` refuses a `## Try` that names the lane, a test run or a report, gives a command with a relative path and no folder in full, or is longer than the line here (one line of "nothing to see": 100 characters); the refusal names all faults at once and says what to write (`branch/to_try.fault`). Only an older report still ends in "The rest is in". The note of a job says "once it is merged" until then. A batch started with `--replaces <id>` takes the earlier one's line away once it is merged.
- **A question waits only while it can change something:** answered or its job dropped, it goes; its job merged, it goes to "Went on without your answer" for 7 days, then to "Decided without you" under The rest until somebody closes it, the newest 5 there and all in the notes of their jobs. With the choice `not done` nothing went on, so it waits as before. One asked when its job had ended waits like any other, for 7 days from the asking, and the page says how the job ended (`facts.question`). The note of a job stays in place until its questions are settled, as the answer is written there. `kit ask` tells the owner's chat at once, and again when the asker takes another choice. It refuses "the owner", commit ids and batch ids in a question.
- **A question can be answered where it stands.** `kit ask` refuses one without 2 to 4 answers, what each of them does and what waits for it (`--holds`), and shows a whole example. It checks the form, not the sense. A question that has no list: `--own "the name of another project = I build it there"` counts as one of them, so nobody invents answers; it is the last one and never `pick`. `--open`: a page for who wants more. "I don't understand" -> `kit ask --again <n>`: new words under the same number, what was taken still first, counted in `again`; the answer still goes to who asked. A question from before that shows as it did. `now.block` alone makes its lines, for `Now.md`, the pin, the note of its job, `kit ask open` and `kit view --print`; a pin has room for 180 signs, so a longer one names the answers alone and says where the rest stands.
- **"Done" is the kit's word:** each `kit start`, `drop`, `batch`, `ask` and `gate ship` of the owner's chat ends in what is in the project and what is NOT (`chat.text`).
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
- **What another part tells is extra:** it goes through the second `Trouble` in `facts.py` (`aside`). An error there is named on the page, but never takes "Nothing waits on you" away.
- **What waits has one source,** `now.waits`: the page, the pins and the notice say the same. Its key and its pin text must not change while the thing itself is the same, or it is told twice: no count, no age in them.
- **One pin a job,** tag `<project>.<job>`: a wait goes before a bug, a bug before news. The kit's own pins are those with a `messageID` of `kit-` and the project's folder. Others are never closed, only named under Noticed once their job is merged. What the owner ticked off stays so, and the page says that no answer came with it; what an AI or a walk through the list in some other chat ticked off comes back while it waits. While a record cannot be read, no wait and no bug is closed, but the pin of a question follows `asks.json` alone.
- **News goes after 24 hours,** or when another job took the place of the merged one.
- **The estimate is the first one,** kept in `.work/kit/estimates.json` from the start of a job, so that "took" is compared with what was said and not with what was learned since. Times on the page are to ten minutes.
- **What changes with every step** (context, money) stands last in its line, after `now.SPENDS`: it alone is no reason to write the page anew.
- **A question with `--wait`** has `until`. Until then its asker stands still on purpose: the tick neither reminds nor stops it (`ask.wait_of`), and the page says "waits for your answer until". After that the tick reminds it once. Without `taken_at` the page says only that no answer came in time.
- **An open question holds back only who really waits for it.** `ask.wait_ends` alone says when a wait ends: its time, the answer, the end of its job, or `taken_at`. `ask.went_on` writes that when the asker hands in (`kit ready`, `kit review`), is set to work again (`kit spawn`, or the tick tells it of a red gate, a review or a conflict) or its job is resumed. A chat that is closed or gone waits for nothing. If the last turn of who waits failed, the page says so beside the wait. What the owner types into the asker's own chat ends no wait: nobody can tell an answer from a question back. Only the coordinator closes it. An asker that is not the coordinator sends the coordinator the owner's words by `kit say coordinator`; `kit ask` prints the command.
- **Every way to answer ends in one message to the asker, or in a line that says why not:** `kit ask done <n>` alone sends the choice to who still waits for it, as the owner's answer, and nothing to who went on with it. Run it without `--words` only when the owner lets the choice stand, when the question is out of date and nobody waits for it, or when a role answered a builder's question and `kit spawn builder` has carried that answer.
- **Other words about a job hold its merge until it is handed in again** (`unheard` in the record), whoever asked and whoever has them. What would be `mergeable` is `building`; `kit merge` says `NOT NOW`.
  - `kit ready` ends it, also at the same commit, for each answer from before that command began that its builder has: it asked itself, or a message of `kit spawn builder` had the words (`shown`). Any other answer `kit ready` says there, and it holds until the next one.
  - Its builder stands still: reminded as in any `building`, after a minute, or after 15 when its chat is gone; that makes a new one. Each `kit spawn builder` has the words in its message. Still no hand-in: the tick stops the job and tells the coordinator the question and the answer.
  - Merged without it all the same (by hand, or in that very moment): the answer counts as one that reached nobody.
- **Words that reach nobody are not lost:** the job was merged or dropped, or the chat is gone. Then the command says `NOT DELIVERED` and ends with 1, the record gets `reached: false` and `why`, and the page keeps the words under Stuck until `kit ask done <n> --job <the job that has them now>`, or `--job -` when nobody needs them. A job that is still open needs neither: `kit spawn builder <job>` brings the words and closes the question. The log and the note of the job say it too. Words equal to the choice ask for nothing.
- **The order of the questions** (`now.urgency`): somebody waits, the soonest on top; then what is not done; then where the work went on. One that somebody waits on is never folded away.
- **`kit ask log`** says of the newest 20 questions, `kit ask log all` of each one, what there was to choose, what holds, by whom and when. `asks.json` keeps them all, with `closed_at`.
- **No key gets out:** `now.clean` masks each text of the page and the notes, `now.unmarked` each of a pin or a notice, both before anything is cut. A new text goes through one of the two.
- **"Walked: ok" stands only for the verdict `PASS`,** or for a record without a verdict whose steps are ok. `PARTLY` reads "Walked, but for: ...". `CUT`, `YIELDED`, `SKIP` and a word this page does not know give no line.

## What comes back after a cut

`kit words --after <chat>` gives the coordinator the owner's open messages, whole, as many as have room; all of them stand in `.work/kit/open-words.md`, by kind, written anew each time. The first lines name that file, how many are here and how many there, and when to look. No model writes any of it.

- **The room:** a tenth of the chat's window (the smaller of the model's and `context`; 50,000 tokens when nobody knows it), at most 40,000 characters, about 15,000 tokens. `MOST`, `SHARE` and `_pick` at one place each in `words.py` are all there is to change.
- **Which ones first:** what is not answered and the newest, in half of the room; then what nobody placed (no kind, and its number in no page of the docs and no brief); then principles and complaints; then the rest. A message is there whole or not at all.
- **Nothing open leaves by age or for want of room.** It reads from a fixed day on, `since` in `.work/kit/kinds.json`: a week before the first tick.
- **What closes a message:** two chats named it `done`, each with its own `--why`; it was a bare yes, and answered; `kit ask` has it as its answer (one of the choices, or under 4 words); its number is answered in a job's report, unless it is a principle or a complaint. That answers only for the words the job was given, and "done" only when the job was merged. **A page that quotes it closes nothing, nor does the end of a job:** a brief quotes a rule that holds for good, too. How many closed since the last time is said once; `kit words --closed` has each with its why.
- **No program can tell the kind,** so whoever places a message names it: `kit words --kind <kind> <number>...`. The number stands with each message in `kit words`, `--open` and the file. A newer kind takes the place of the old one.
- **`kit words --open <word>...`** prints the ten that hold the most of these words, the newest of equals first; or the one with that number.
- **Another chat** gets in the same way what the owner typed there and is still open; its file is `open-words-<number>.md`.
- **The goal and the core values come in any case:** after 12 seconds, or when his words cannot be read, the text says `NOT READ` in their place.

| Kind | In a shortened chat | Closed when |
|---|---|---|
| none, `order`, `question` | as there is room | named `done`, or answered by its number in a report |
| `principle`, `complaint` | before orders and questions | named `done` |
| `wish` (for the product) | only counted, while one page of the docs or one brief has each of its sentences on lines with its number; else like the rest, and it says what is missing | the same as an order |
| `done`, `--why "<what you saw, when they were told>"` | until a second chat looked for itself | two chats said so. Also for what they only pasted. The owner's own terminal counts for no chat |

## `now.json`, for a program that shows what the page knows

`kit view` writes `.work/kit/now.json` beside the page: whole or not at all, at every look. No process is started for it.

- **These fields are a promise.** `form` goes up when one of them goes or means something else; a new field does not change it. A reader that meets a higher `form` than it knows shows nothing from this file.
- A time is local, without a zone. A field that has nothing to say, or that nobody knows, is `null`; an empty list is known, and none (`jobs`, `questions` and `waits` only while `whole` is true). Every text went through the mask for keys (`find/mask.py`).
- **How old all of this is:** `at`. `last_ok` in `.work/kit/state.json` says only that the tick runs: this file may still be an old one.

| Field | Example | What it says |
|---|---|---|
| `form` | `1` | the form of this file |
| `at` | `"2026-12-21T14:20:00"` | when the kit looked last: how old all of this is |
| `whole` | `true` | false: a record cannot be read, so something that waits may be missing |
| `chat` | `"ses_0a1b2c"` | the coordinator chat where the owner talked last: `vibecode` opens it again |
| `folder` | `"C:/code/shop/.vibecode"` | where the kit lies: in a copied or a moved project `chat` is another folder's until the kit looks there |
| `trouble` | `["the backlog cannot be read: no such file"]` | what the kit itself could not do |
| `jobs.id` | `"dark-cards"` | each open job, and each that merged today |
| `jobs.title` | `"Dark cards"` | |
| `jobs.goal` | `"reading"` | the word of `kit start --goal`, the same for every job of that goal |
| `jobs.state` | `"building"` | the word of `branch/state.py`, such as `queued`, `building`, `checking`, `red`, `changes`, `conflict`, `gate-lost`, `mergeable`, `merged`, `stopped`, `closed` |
| `jobs.since` | `"2026-12-21T13:40:00"` | in this state since |
| `jobs.who` | `"builder"` | the role that owes the next step; `null`: code does it |
| `jobs.life.kind` | `"works"` | of that role: `works`, `silent`, `asks` (it waits for the owner), `failed`, `stopped`, `wanted` (nobody took it up yet), `unseen`. `life` is `null` when no role owes a step |
| `jobs.life.at` | `"2026-12-21T14:18:00"` | the last sign of life; of `asks` the end of the wait; of `wanted` since when |
| `jobs.life.why` | `"no credit"` | how its last turn failed |
| `jobs.why` | `"the owner stopped its builder"` | why a `stopped` job stands still |
| `jobs.wait` | `"starts when a builder is free"` | why a `queued` or `mergeable` job does not move, as on the page |
| `jobs.held` | `"2026-12-21T14:05:00"` | since when its merge was put off |
| `jobs.testing` | `true` | `checking`: the tests are not through |
| `jobs.reviewing` | `false` | `checking`: the review is not through |
| `jobs.expected` | `["2026-12-21T15:40:00", "2026-12-21T17:40:00"]` | between when and when it should be in |
| `jobs.merged_at` | `"2026-12-21T12:00:00"` | |
| `jobs.after_error` | `"the build failed"` | what failed in a step after the merge |
| `jobs.unreviewed` | `"no reviewer came"` | why it went in without a review |
| `jobs.untested` | `["test_old: the button is gone"]` | old tests that went with it, and why |
| `jobs.try` | `"Move a card. Press Ctrl+Z: it jumps back"` | what the owner can try; `null`: nothing to see |
| `jobs.walked` | `"Walked: ok"` | what a robot saw that did those steps |
| `questions.n` | `3` | the number for `kit ask done` |
| `questions.batch` | `"dark-cards"` | the job it is about |
| `questions.title` | `"Dark cards"` | the title of that job |
| `questions.ask` | `"How far can you zoom out?"` | |
| `questions.pick` | `"25%"` | what holds without an answer |
| `questions.others` | `["10%"]` | the other choices; of `lost`: null |
| `questions.stands` | `"open"` | `open`; `went on`: merged with `pick`; `lost`: the answer reached nobody |
| `questions.at` | `"2026-12-21T12:00:00"` | of `went on`: when its job merged with `pick`; of `lost`: when the owner answered; of `open`: null, or when it was asked if its job had ended by then |
| `questions.until` | `"2026-12-21T15:10:00"` | until then the asker waits |
| `questions.answer` | `"10%"` | of `lost`: the owner's words |
| `questions.why` | `"its job was already merged"` | of `lost`: why nobody has them |
| `questions.by` | `"ses_abc"` | the chat that asked; of `lost`: null, as in each field below |
| `questions.asked` | `"2026-12-21T11:40:00"` | when it was asked |
| `questions.answers` | `[{"answer": "25%", "does": "small cards, no names"}, {"answer": "10%", "does": "dots only"}]` | each answer and what it does, `pick` first; null in a question from before 3.1 |
| `questions.holds` | `"the look of the board"` | what waits for the answer; `"none"`: nothing; null in a question from before 3.1 |
| `questions.open` | `"file:///home/x/looks/zoom.html"` | where there is more to read |
| `questions.again` | `1` | how often it was said anew because it was not understood |
| `questions.say` | `["3 ok", "3 10%", "3 and your words"]` | what the owner can type to answer it, always with words of their own at the end |
| `waits.key` | `"question:3"` | what waits on the owner, the most urgent first; the same thing keeps its key |
| `waits.text` | `"Question 3: Delete the old logs?"` | the words of the pin and the notice |
| `main.red` | `"142544d8a3e2"` | the commit whose test of everything together failed |
| `main.running` | `false` | that test runs now |
| `main.lost` | `false` | that test broke off with no result |
| `main.ship_error` | `"the server refused it"` | sending it to the server failed |
| `main.stop` | `"main-gate.json is damaged"` | why code stopped there. By a record that cannot be read: then `red`, `lost`, `ship_error` and `ready` are null, as nobody knows. All of `main` null: `trouble` says why |
| `main.behind` | `false` | the server's `main` has what this one lacks |
| `main.ready` | `2` | jobs that are tested together and not on the server |
| `main.unshipped` | `3` | all jobs that are not on the server |
| `at_work.role` | `"builder"` | each chat that is at work; `at_work` is null when that is not known, or not of each of them |
| `at_work.topic` | `"dark-cards"` | |
| `at_work.since` | `"2026-12-21T13:40:00"` | |

## `events.jsonl`, the trace

`.work/kit/events.jsonl` has one line of JSON for each event that no other record keeps, written by code where it happens (`common.event`). No line is ever changed. The kit reads it only to see what has changed since the last line.

| Field | What it says |
|---|---|
| `id` | made of kind, first `about`, `to` and `time`: two lines with the same one are one event |
| `time` | when it happened, not when it was seen, with its zone |
| `device`, `project` | the computer; the project's folder |
| `kind` | `state`: a job went on, seen by comparing with its last line, after each command that wrote a record and at each look of the page (`branch/steps.py`). `wait`: the chat that owes a job's next step waits for its provider. `gap`: nobody looked for over 15 minutes, as while the computer slept. Both by the same comparing. `look`: a review |
| `about` | the thing itself first: `job:dark-cards`, `role:` it now waits for; `look:dark-cards#2`, its second review; of a `wait` the job, then the chat, `chat:ses_...`; of a `gap` `kit:look` |
| `by` | who did it, `chat:ses_...` |
| `from`, `to` | the state before and after, `to` null: it was dropped; of a `look` `to` is the verdict; of a `wait` `provider:<name>`, of a `gap` `nobody looked`, and `to` null: it is over |
| `commit` | the one it speaks of, in full |
| `why` | one sentence of who knew it then; of a `state` the red gate's line, the review's file, the files in conflict, what it waits for, why it was stopped or dropped; of a `wait` what is wrong there |
| `saw`, `unseen` | what a look covered, and what not, each with why. `[]`: nothing |

- `null`: nobody said, or nobody knows. A reader leaves alone a kind or a field that it does not know.
- **A half line** is of a process that was killed: a reader skips it. What cannot be written stops nothing: `trouble` names it, of a review the command does.
- A state that came and went between two looks is not in it.
- **A `wait`** is in it once it has lasted 5 minutes, with the time it began. Its end has the time of the look that saw it, up to 5 minutes late; where the chat's turn ended with it, the time at which the chat asked again. One that goes on for another reason, or at another provider, gets one line, which ends the one before. A provider that ended the chat (signed out, no credit, a cap, a model that is gone) is no `wait`: why it ended has the `stopped` line.
- **A `gap`** has two lines, written together: the last look before it, and the first look or command after it.

**The other way: `.work/kit/window.json`,** which the kit only reads (`common.window`): `{"form": 1, "picked": ["ses_..."], "quiet": "2026-12-21T13:12:00"}`.

- `picked`: chats whose model the owner chose. `kit spawn` leaves their model as it is, whatever it costs.
- `quiet`: until then the kit shows no notice of its own, as the window tells the owner. What still waits after it is told then, once. ISO text, or a number since 1970: seconds, or milliseconds as `Date.now()` gives them. More than a day ahead counts as a mistake.
- **Write it whole:** a file beside it, then rename it over this one.
- No such file: the kit does what it does without a window. One that cannot be read, half written or of another form: nobody knows what the owner chose, so each chat keeps the model it has, and `kit spawn` says so; notices are shown.
