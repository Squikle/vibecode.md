# habits: waste is named before anybody complains

`kit habits`, and `routines`, `refusals`, `doubt`, `reads`, `chat <id>`; `kit habits --help` has every switch. It counts and asks no model.

**The one rule:** it shows and proposes. No line here becomes a rule, a script or a changed text by itself: the coordinator proposes it, the owner says yes or no.

| File | What |
|---|---|
| `cli.py` | arguments, `refusals` as a table |
| `look.py` | `kit habits`: all findings, those told already left out |
| `waste.py` | what costs steps or context in one chat, each rule with the way that costs less |
| `errors.py` | errors that many chats meet, and the known traps with their way out |
| `owner.py` | texts to the owner that name a thing only by its number |
| `refusals.py` | guards that refuse wrongly, from `.work/kit/refused.jsonl` |
| `again.py` | what is done or asked again and again; `routines` |
| `doubt.py` | code that agents doubt |
| `chat.py` | `chat <id>` and `reads` |
| `calls.py`, `shell.py` | the calls and texts of a chat; what a shell line does |

**One door for every text of a chat:** `calls.py` reads it and hides each key and password in it, whole, before anything is cut, counted or printed
(`find/mask.py` says what looks like one). No other file here asks the database or the engine for a text; a test holds that. A new line of code gets
nothing else to print. A password with no telling word or form beside it is seen by nobody: so only short pieces are shown.

**For other parts**
- `from habits.again import again`: `again(who, days=7)` -> `[{"what", "times", "example"}]`, three times or more. `agents`: done by hand, the dearest first, also with `kind`, `chats`, `chars`, `who`, `do`. `owner`: asked by the owner in much the same words, the most asked first.
- `from habits.look import findings`: `findings(since, now, chores=True)` -> `[{"key", "who", "what", "times", "chats", "example", "chat", "do"}]`. It marks nothing as told. `since` in milliseconds, `now` in seconds.
- `.work/kit/habits.json`: `{"<key>": {"at", "times", "days"}}`, what `kit habits` told and when. A line comes again when it happens twice as often a day, or after 90 days. `routines` holds only when the chores were looked for.

**When it becomes a line**
- A habit stands in 3 chats of a role; of the coordinator, who has one long chat, in one. An error stands in 5 chats: then no single agent is its cause. The numbers of each rule: `waste.RULES`.
- **A rule that names a command of the kit is silent while the kit lacks that part.** Else it would name a way that is not there.
- A shell line that also does what no command of the kit does better is no waste.
- Faults of the kit come first, then what most chats do.
- What is done by hand again and again: the three dearest of `again`, looked for once a day, for that reads all calls once more. The rest: `kit habits routines`.
- An error counts from a command that failed, or when the shell itself complains. A test that fails is work, and an error in a file that somebody reads is the file's.
- What a guard refused is counted once, by `refusals`.

**`refusals`:** a rule is wrong, by this count, with 5 refusals or more of which half were passed within 15 minutes. That is a fault of the kit: its text names the wrong way out, or it shuts nothing. To be reported, not worked around. The log is cut in half at 1 MB, so the table says when it begins.

**`doubt`:** builders only, since to read code and its reasons is the others' work. Two signs: a line `doubt: <file:line> | <what>` in an agent's text, and code that was read and then, within 5 calls, looked up in a doc that says why or with `git blame`. A file the chat wrote or was told about is its job, not its doubt. Two builders make a place.

**`routines`:** the names of lanes, jobs, chats and commits and all numbers are taken out, so the same work looks the same. One command alone is no routine. The order is what it costs in characters times the chats that do it.

**`chat`:** an answer is sent again with each later request, until the context is cut to less than half. So "sent again" is an estimate, from 4 characters a token.

**Left to the coordinator**
- Which routine is worth a script and which is refused: a sentence in the lessons or in its plan. After a fix `--since <the day of the fix>` shows whether it helped.
- Whether a message to an agent holds the how, beyond a block of code in it; what an unknown error comes from.

**Measured** on a week of one project, 560 chats with 87,000 calls: `kit habits` 25 to 40 s, `routines` 50 s, which `kit habits` takes on top once a day, `doubt` 10 s, `chat` on the longest chat 10 s. For once or twice a day, not for a loop. Since every text is hidden first (2026-12-23): on one day of it, 160 chats, 14 s became 22 s and 17 s became 23 s.
