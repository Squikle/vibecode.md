# watch: what stands still says so by itself

At each tick it looks for what nobody would notice: work that does not move although nothing failed, a program of the owner's that stopped, a thing whose day has come. Each is told to the coordinator, all new ones in one message. What still stands two hours later is told again, all of it in one message, and so on every two hours until it is over or somebody marked it as seen to (`kit watch quiet`). After a sleep of the machine the two hours begin anew.

| Command | Does |
|---|---|
| `kit watch` | all that stands still now, the programs that run, and what is set aside |
| `kit watch add <name> --file <path> --every <min> [--how "<start it again>"]` | watches a program by a file that it writes at each round. It stopped after two more missed rounds (a slow one: an hour or a quarter of its time) |
| `kit watch later "<what>" --until <date>` | it comes back that day, told and on the page |
| `kit watch quiet <key> --until <date> --why "<reason>"` | seen to: not told until then, or until it is asked for anew (`add`, `later`); it stays on the page with the reason. Refused for a full disk, a stopped tick and a red `main`. Also for a problem of the kit itself, `kit-`, which the tick tells by itself ([tick](../tick/README.md)): there the mark ends with the problem, and one that comes back is told anew |
| `kit watch done <key>` | takes a thing set aside, a program or a quiet off the list |

A date is `YYYY-MM-DD`, also with ` HH:MM`; or `HH:MM`, `friday` (the next one, never today), `+90m`, `+2h`, `+3d`. The answer names the day, so say it back.

| Key | It stands there when | Told the first time |
|---|---|---|
| `program-` | the file of a watched program stands still | at once |
| `later-` | its day has come | at once |
| `disk` | under 20 GB are free; over again at 22 | at once |
| `python-` | the first `python` or `python3` on the PATH does not run, as a store's stub after a system update | at once |
| `walls` | `/audit security` did not look yet at the OpenCode that is installed, with the vibecode that lies here, or the verdict of its page in `.work/security/` is not `holds` | never, it stands on the page only |
| `host-`, `host-disk-` | another machine that runs tests has not answered for 3 hours, asked every 30 min; its disk has under 3 GB free | at once |
| `pull-` | a pull request is open on GitHub, also one of the owner's from another computer, and nobody looked at it as it stands now (`kit pulls look`, `take`); asked once an hour by the owner's `gh` (`outside.py`), only where they turned it on (`kit pulls hourly on`). Number and author only, never a stranger's words. No `gh`, no sign-in, no net, or an `origin` that is not on `github.com`: silent; but `pull-unheard` is said once when the answers stay away for a day after there were some. Nothing is taken or fetched by it | at once |
| `lock-`, `slot-` | a lock is held for 2 hours (30 min by whoever is no test run); a slot is held and its run wrote nothing for 45 min | at once |
| `wait-` | a test part waits for a lock | after an hour |
| `stuck-` | it waits although the lock is free | after 3 min |
| `gate-` | a test run started by hand died with no result. One of a job or of `main` the tick repeats (`regate`) | at the next look |
| `no-merge` | nothing merged for 2 hours with two or more jobs at work; it names the nearest to done, and why it waits | at once |
| `idle-slot` | a place for a builder is free, a job may start, and nothing started for 15 min | at once |
| `chat-` | an agent counts as at work and has given no sign of life for 12 min: no message, no output of the command it waits for, no line in a log of its job's test run. One that waits for its provider (`kit waits`) is given until 12 min after that wait | at once |
| `stopped-`, `main-red`, `held-` | a job or `main` was stopped, `main` is red, or an act waits for over 15 minutes: `breaker` tells it at once. Not what the owner stopped | two hours after `breaker` told it |
| `app-failed`, `notes-broken`, `notes-left` | the last start of the owner's app failed, or its settings cannot be read (only where it follows `main`); the last build of the notes broke off, or left something for somebody: `moved` tells it at once | two hours after `moved` told it |
| `changed-`, `vibecode-changed-` | a file in the main folder, or in `.vibecode` with the docs, was changed 10 min ago and nobody commits it; with who wrote it, if the coding tool knows | at once, and as a new case only after it changed: when another chat wrote it, else at most once in 6 hours for the same chat; an hour later if the writer is still at work. Five by name, the rest as a number: told again when one more came, at most once in 6 hours |
| `owed-nobody`, `owed-unsorted`, `owed-broken`, `owed-day` | something the owner approved has nobody; a message of theirs has no box and no kind for 30 min; the list cannot be read; the list of the day was not fetched after 12:00. Only where the project has such a list ([owed](../owed/README.md)) | never by the watch, whose message wakes the chat: `owed/look.py` sends a line that wakes nobody |
| `owed-check` | the check of the coordinator's long answers is due for an hour and did not start, with the reason. Only with the file `.kit/answers-check.md` | never, it stands on the page only |
| `blind-` | one of these checks failed twice, or could not tell for an hour, as while git left a lock behind | once an hour |

**After a sleep of the machine,** or when its clock was set back, the times start anew: else everything would look stopped, or nothing ever would.

**Where:** `look.py` runs the checks (`machine.py`, `locks.py`, `stands.py`, `tree.py`, and `owed/look.py`), each on its own: one that fails takes nothing from the others, and what it found before still stands. `tick/rules/watch.py` sends what is new, and what still stands. `guard/alarm.js` tells the owner's chat of a stopped program, in a message of its own before their next one, and says when the tick itself is dead, or when it runs and nobody looks at what was asked for.

**Files** in `.work/kit/`: `watched.json` is what somebody asked for, written by the commands only. `watch.json` is what stands now, `[{"key", "what", "since", "quiet_until", "why"}]`, for the page; it is written at each look, so its age says when somebody last looked. `watch-seen.json` is the memory of the looks.

**A new check** is a function that takes `eyes.Watch` and gives findings, and a line in `CHECKS` (`look.py`). Three rules: it must name what ends it; what it cannot see is `Unknown`, not an alarm; and no process longer than 20 seconds.

Tests: `kit selftest watch`, by a made clock.
