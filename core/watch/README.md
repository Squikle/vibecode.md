# watch: what stands still says so by itself

At each tick it looks for what nobody would notice: work that does not move although nothing failed, a program of the owner's that stopped, a thing whose day has come. Each is told to the coordinator once, all new ones in one message, and again only as a new case.

| Command | Does |
|---|---|
| `kit watch` | all that stands still now, the programs that run, and what is set aside |
| `kit watch add <name> --file <path> --every <min> [--how "<start it again>"]` | watches a program by a file that it writes at each round. It stopped after two more missed rounds (a slow one: an hour or a quarter of its time) |
| `kit watch later "<what>" --until <date>` | it comes back that day, told and on the page |
| `kit watch quiet <key> --until <date> --why "<reason>"` | not told until then, or until it is asked for anew (`add`, `later`); it stays on the page with the reason. Refused for a full disk, a stopped tick and a red `main` |
| `kit watch done <key>` | takes a thing set aside, a program or a quiet off the list |

A date is `YYYY-MM-DD`, also with ` HH:MM`; or `HH:MM`, `friday` (the next one, never today), `+90m`, `+2h`, `+3d`. The answer names the day, so say it back.

| Key | It stands there when | Told |
|---|---|---|
| `program-` | the file of a watched program stands still | at once |
| `later-` | its day has come | at once |
| `disk` | under 20 GB are free; over again at 22 | at once |
| `python-` | the first `python` or `python3` on the PATH does not run, as a store's stub after a system update | at once |
| `host-`, `host-disk-` | another machine that runs tests has not answered for 3 hours, asked every 30 min; its disk has under 3 GB free | at once |
| `lock-`, `slot-` | a lock is held for 2 hours (30 min by whoever is no test run); a slot is held and its run wrote nothing for 45 min | at once |
| `wait-` | a test part waits for a lock | after an hour |
| `stuck-` | it waits although the lock is free | after 3 min |
| `gate-` | a test run started by hand died with no result. One of a job or of `main` the tick repeats (`regate`) | at the next look |
| `no-merge` | nothing merged for 2 hours with two or more jobs at work; it names the nearest to done, and why it waits | at once |
| `idle-slot` | a place for a builder is free, a job may start, and nothing started for 15 min | at once |
| `chat-` | an agent counts as at work and has said nothing for 70 min | at once |
| `changed-` | a file in the main folder was changed 10 min ago and nobody commits it; with who wrote it, if the coding tool knows | once, and again only after it changed: when another chat wrote it, else at most once in 6 hours for the same chat; an hour later if the writer is still at work. Five by name, the rest as a number: told again when one more came, at most once in 6 hours |
| `blind-` | one of these checks failed twice, or could not tell for an hour, as while git left a lock behind | once an hour |

**After a sleep of the machine,** or when its clock was set back, the times start anew: else everything would look stopped, or nothing ever would.

**Where:** `look.py` runs the checks (`machine.py`, `locks.py`, `stands.py`, `tree.py`), each on its own: one that fails takes nothing from the others, and what it found before still stands. `tick/rules/watch.py` sends what is new. `guard/alarm.js` puts a stopped program into the owner's next message, and says when the tick itself is dead, or when it runs and nobody looks at what was asked for.

**Files** in `.work/kit/`: `watched.json` is what somebody asked for, written by the commands only. `watch.json` is what stands now, `[{"key", "what", "since", "quiet_until", "why"}]`, for the page; it is written at each look, so its age says when somebody last looked. `watch-seen.json` is the memory of the looks.

**A new check** is a function that takes `eyes.Watch` and gives findings, and a line in `CHECKS` (`look.py`). Three rules: it must name what ends it; what it cannot see is `Unknown`, not an alarm; and no process longer than 20 seconds.

Tests: `kit selftest watch`, by a made clock.
