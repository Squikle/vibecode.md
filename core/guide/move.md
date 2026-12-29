---
kind: start
kit: both
order: 9
answers: How does a project go from the older kit into the hidden folder, and what is cleaned?
---
# Move a project from the older kit

For the project's own coordinator. You know this project: where a line does not fit it, do what fits and say so. There is no automatic way back. What changed from the older kit to the new one: [What changed](what-changed.md). `<kit>` is the clone of vibecode's repository; on macOS write `python3` for `python`.

**Steps marked [early] need nothing of the new kit.** Do them days before, while the older team still works; look at them once more on the day.

**Before you delete anything, three rules:**
- **Ours is only what the older kit's list names:** the paths under `files` in `tools/work/kit.json`. Everything else is the project's.
- **Never use force.** `git worktree remove` and `git branch -d` refuse when work would be lost. That refusal is right: look at what it names, then land it or ask.
- **What you leave or drop, you name** in the report, by path.

## 1. In the old coordinator's chat
**Do other people push to this project?** Tell the owner before anything moves, and go on only with their yes: a plain `git pull` can still change or delete `.vibecode`, with all plans, and a job or a command that came along can start. `kit pull` refuses such a commit, but it runs only with `ship` on `request`: where finished work goes out by merge requests. The plans come back from a copy, at most 30 minutes old ([Known faults](known-faults.md), number 1).

1. On the day: no job runs, no other chat of this project is at work. [early] Finish or stop open jobs, start no new one.
2. [early] `git status` in the project and in each folder of `git worktree list`: commit what is your own, and name every other open line to the owner.
3. [early] `git branch --no-merged main`: each branch named there holds work. Land it or ask.
4. [early] Finished job folders: `git worktree remove <folder>`. If a folder has a linked `node_modules`, take out the link first, never what it points to. You may be refused this command: name the folder in the report and leave it. The owner runs nothing: every step of this page is yours.
5. Look, changes nothing: `python -I -X utf8 <kit>/core/kit.py move <project> --dry-run`. Keep its text: it names the owner's own lines, models and bans, and which old files were changed. **Never run it without `--dry-run`:** it was made for the time when the kit lay in the project's own git.
6. On the day: delete the older kit's timers in OpenCode (the points below say which wait and which stay): their names begin with `prefix` in `tools/jobs/jobs.json` (`auto` there means: the folder's name and six letters).
   - **First each `your own timed job` that step 5 names under `WHAT YOU LOSE`,** such as a backup. Its old timer runs a file that the cleaning takes out, and nothing in the new kit runs it or says that it stopped. Ask the owner for each, unless the one question of the update did: a timer of its own, or does it end? A timer: make it with the times that stand there and the command of `tools/jobs/jobs.json`: Python with `-I -X utf8`, then the words under `run`, with `{root}` and `{work}` as step 5 says. A password or a key in it you never write into the chat. Make it in OpenCode or on the computer's own clock, under a name without the old `prefix`. In OpenCode it needs a chat that stays, for it rests when that chat is deleted. Let it run once and look at what it wrote; only then delete the old one.
   - **One that step 5 names under `STAYS AS IT IS` stays,** also with that `prefix`.
   - The owner's own timers stay, but for what step 5 names under `SWITCH OFF BY HAND, ON THE DAY OF THE MOVE`: the new kit does that itself, so it would run twice. On the owner's yes pause it by hand, never delete it.
7. On the day, last: `python -I -X utf8 tools/vault/hook.py remove` takes out the older git hooks `post-commit` and `post-merge`. The other two stay (section 4). Then open no old chat again.

## 2. Put the new one in
`python -I -X utf8 <kit>/core/kit.py deploy <project>`. It makes `.vibecode\` and one line in the project's `.git/info/exclude`, so that git passes over the folder, and touches nothing else. The same line, `/.vibecode/`, goes into `.gitignore` with the cleaning job. Is `main` locked on the server: that job leaves as a merge request, by `kit send` once `ship` is `request` and the owner lets you send, else by their own push. From here on work in the coordinator chat that opens in `.vibecode\`.

**A copy of the notes is made by itself,** every 30 minutes, into `~/.vibecode-notes/` in the owner's home: plans, lessons and records come back when `.vibecode` is lost. Tell the owner so in one line; `kit owner set backup no` turns it off. **It lies on the same disk.** For a broken disk, ask the owner once whether they want it in a private repository too: `kit owner set backup https://github.com/<name>/<private repository> --words "<their words>"`. Say with it what goes: every text of the notes, with the names of people, the owner's own words and the pieces of code that stand in them. Keys go blanked, and passwords too where the word `password` stands before them. **A password with no name before it, as in a column of a table, is not recognised and goes along.** What once went stays in the history there. For a company's project its owner must allow it. No answer means only the copy on this computer.

## 3. Carry over, in the new chat
| What | Where to |
|---|---|
| `docs/`: `BACKLOG`, `ROADMAP`, `QUESTIONS`, `DECISIONS`, `HANDOVER`, `MERGES`, `PREVIEWS`, `MACHINES`, `MEASUREMENTS`, `specs/`, `reports/`, `log/` | copy to `.vibecode\docs\` |
| Lessons, in `docs/` or elsewhere, and open notes in `.work\`. [early] Find them and write down where they are | notes: copy to `.vibecode\.work\`; lessons: `kit lesson take "<file>"` for each list, never a copy; one that it refuses stays where it is, and the owner is told |
| The owner's own lines, models, efforts, bans (from step 1.5) | `.vibecode\.kit\kit.json` or the role's text |
| What the owner wants back of their own OpenCode setup (the look's `STAYS OUT OF THE NEW CHATS`; their answer names it) | `"let_in": ["<name>", ...]` in `.vibecode\.kit\kit.json`, then `kit roles gen`, in the first job on vibecode |
| `README`, `VISION`, `ARCHITECTURE`, `research/`, pages for people | stay in the project |
| `AGENTS.md`. [early] Mark which line is which | lines about the code stay; lines about the team go to `.vibecode\AGENTS.md` |

Of vibecode's own files the coordinator writes only `docs\` and `.work\`. `.kit\` and `AGENTS.md` in `.vibecode\` change in a job on vibecode: `kit own <id>`. **The tests' commands, `.vibecode\.kit\ci.json`, are the first such job: before it no job of the project lands, the cleaning neither.**

**Commit the copied pages before the cleaning job starts:** in `.vibecode`, `git add docs`, then `git commit -m "<why>" -- docs`. A job sees only what is committed.

The old `.work\` stays where it is until the owner says it may go.

## 4. Clean the project: an ordinary job, one commit
**Their yes to the move holds here: ask the owner nothing twice.** What the look named and what they answered is settled. What is still open in the tests' commands you decide, and name it in your last message. A role, a ban or a line of the team is carried over as it is; it changes only on the owner's yes. One that cannot be carried over as it is: ask the owner, about all of them in one message. Write both into the brief, with this line: `Settled, so not under "## Left out": <each point>`. For each point there becomes a row `missing: ...`, and nothing goes to the server until the owner has said yes or no to it. Does one come up all the same: ask about all of them in one message and name each row by its id, else their answer opens none.

The older kit's git hooks `pre-push` and `reference-transaction` in `.git\hooks` stay: your guard refuses to remove them, and nobody needs to. They use none of the files you take out. What vibecode lands passes, and so does a commit or a `git pull --ff-only` by hand; a code merge typed on `main` is refused with a line that says how it goes.

**With `mails` on, `pre-push` there is the new kit's check.** Then never start the older kit in this project again, and never run its `main_hook.mjs remove`: either takes the check away, and a private mail address goes out with the next push. Did it happen? Tell the owner: OpenCode has to be restarted, which cuts every agent, and a chat of the new kit opened before the next push. That puts the check back.

1. Write `/.vibecode/` into `.gitignore`. Take out the files of the list. One that the owner changed (step 1.5 names it): first ask the owner whether that change is still needed, unless their answer to the move settled it.
2. **`.opencode\` never as a whole folder.** The project's own program may start agents from it. Agents, skills and commands that are not on the list stay.
   **An old script of the project stays only where something still needs it:** a command, a test, a timer or a person that runs it. Take out in this job those that the one question named. Name each other one in the report, by its path, and leave it there.
3. Take out the pages you copied in section 3, and in the project each lesson list that `kit lesson take` took over; one that it refused stays. First search the project's code and tests for `docs/` [early]: repair or leave each path the code reads.
4. The project's own tools must not run over `.vibecode\`: jest and vitest need a line, prettier perhaps, Docker needs `.vibecode` in `.dockerignore` when an image copies the whole folder. A line that the one question named is settled; for any other, ask before you write it. [early] Look which of these it has.
5. Tests, review, landing as with every job.

## 5. It works when
- `git status` in the project is clean, and `git ls-files` shows no file of the list.
- One small real job went from start to landing with tests and review.
- The page of open work shows the backlog; ask for one old decision and one old lesson, and both are found.
- The project's own program still runs, its own agents too.
- OpenCode shows the new timer and none of the old ones, but for what step 1.6 leaves. Each timed job that the owner wanted to keep has run by its own timer.

Something is wrong: stop, name it to the owner. The cleaning is one commit, so the old files are still in git.
