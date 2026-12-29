---
kind: start
kit: core
order: 7
answers: What is broken today, and how do I stay clear of it?
checked: 3.1.0
---
# Known faults

**Twenty-seven are known, most of them rare or small. The first nine can cost you something, and so can the last.**

Limits of a single part stand on that part's page. A fault that is fixed leaves this list.

## Can cost you something

| # | What happens | Stay clear, or the way out |
|---|---|---|
| 1 | **A pull from somebody else can change or delete what lies in `.vibecode`,** your plans, lessons and open jobs too, without a question. The timer starts none of vibecode's own files that were changed there, and your next message in a chat says which; a job, or a command for your tests or your app, that came along can still start, and so can what a chat or an agent at work runs. `kit merge` refuses such a commit, a plain `git pull` does not. `kit pull` refuses it too, but runs only where your finished work goes out by merge requests | does yours go out that way? Then pull through the coordinator. Else only the copy helps. Your plans, lessons and records come back from the copy in `~/.vibecode-notes/`, at most 30 minutes old: only some files changed: tell the coordinator, the copy's history has each earlier state. The whole folder gone: run the update command again, it prints the line that brings them. The unsaved code of open jobs does not come back |
| 2 | **An edit you save in the very moment of a merge can get lost,** without a word, if your editor saves by putting a new file in the old one's place (vim, the JetBrains editors) or the disk has no hard links (exFAT). One that writes into the file itself loses nothing: your text is kept in a second file, and the merge says where. Only if the job changed that same file and you save it while the merge writes, as a rule well under a second. What you saved before is safe: the merge waits | when a job is about to land, do not work on its files in the project's own folder. Your editor still has the text: save it again |
| 3 | **A file you typed into a tool's folder goes with the job's folder.** Only in folders such as `node_modules/`, `.venv/` or `dist/` that git ignores. Anything else of yours is kept | keep your own files out of those folders |
| 4 | **An agent can still commit straight on `main`,** by accident: a script that commits by itself, or a mistyped folder right after another program | look at `git log --first-parent main` now and then. Code there should come from a merge; small commits in `docs/` are normal |
| 5 | **A red test can be published** in two cases: it was moved into another group of tests that was there before, or its repair was published and later undone in a file outside the group's `paths` | tell the coordinator to leave `paths` out of `.kit/ci.json`, or to name there every folder the tests depend on. Give moved tests a group of their own |
| 6 | **Your own OpenCode setup does not reach the agents:** your rule files (`~/.config/opencode/AGENTS.md`, `instructions`), skills, plug-ins and tool servers stay out of a project's chats. What you told your agents only there does not hold here | tell the coordinator: it writes the rule into the project. Or let a thing back in: [`let_in`](parts/settings.md) |
| 7 | **An agent can send a file such as `.env` away** with `scp`, `rsync` or a script. Only the login files that the guard knows by name are held | no real passwords in a folder where agents work: give them ones for tests |
| 8 | **An agent can still get a program from the net and run it** in two steps, by installing it, from a download that goes straight into a shell, with `docker run`, or by a script. Closed are the usual short ways, such as `npx <tool>` | look at what a job adds to your project's packages |
| 9 | **An agent can tell another one that you said yes, and be believed.** Where a command wants your words, vibecode looks them up in your chats. What agents write to each other is not checked | look at what was done in your name, and say so in the chat when you never agreed to it |

## Makes you wait

| # | What happens | The way out |
|---|---|---|
| 10 | **The first job of a new project stops before it lands,** as long as nobody has said which command runs your tests | tell the coordinator the command, or that there are no tests yet. Best in your very first message |
| 11 | **A stop is not seen** when you press it in the split second between two steps. The agent goes on some minutes later | press again, or tell the coordinator to stop the job |
| 12 | **An agent hangs and nobody ends it.** After 12 minutes without a sign of life your coordinator is told, once; the page calls it `silent` after 70 | press stop in its chat, then write "go on" there |
| 13 | **Under 20 GB of free disk no new job starts.** Only the page says so | make room. It goes on by itself |
| 14 | **A new group of tests that cannot run on this machine holds up publishing** | tell the coordinator to take it out of `.kit/ci.json` until the rest is published |
| 15 | **A commit you left open holds up merges,** and so does what a killed git of your own left behind | finish the commit. Else the chat is told after 15 minutes, with the command. Before it runs: is a commit message still open somewhere, in a container too? Your next commit would undo that one |
| 16 | **No chat of vibecode starts in a project whose `opencode.json` sets more than a few harmless things,** a provider or a formatter for instance, until you have seen it once: such a setting can start a program or send your key elsewhere. An update that comes in at night waits until then | type `vibecode` in the project's folder. It shows the settings and asks |
| 17 | **A project that has a role of its own called `security` cannot take the update:** the name is vibecode's now. The update stops and says so | tell the coordinator to give your role another name first, in `.kit/kit.json` and as `.kit/briefs/<name>.md` |
| 18 | **A project whose files of vibecode were changed cannot take an update,** also when the change went in by a job and with your yes. It stops at `changed by hand` and names the files | tell the coordinator to take the change back first. Still needed after the update? Then it is made anew |

## Small things

| # | What happens | The way out |
|---|---|---|
| 19 | **Kept files pile up** in `.work/<job>/kept/`. `Now.md` does not list them | you decide what goes, no agent does. `kit batch` names them |
| 20 | **A browser is left running** that a builder opened for a look | close it by hand. An agent ends only one that it opened itself |
| 21 | **A chat runs on another effort than the kit asks for.** OpenCode remembers what you last picked by hand for that model, and that wins | pick again in that chat. The line under the input shows it |
| 22 | **An edit put aside with `git stash` before the way back** can end in a conflict when you bring it back | it is still in the stash: solve the conflict, nothing is lost |
| 23 | **You are offered a way that your project had ruled out,** a server for instance. The question does not always say that you ruled it out | take another answer |
| 24 | **A busy OpenCode is ended by OpenCode itself.** Opening its window, by `vibecode` too, `opencode api ...` and `opencode service start`, typed by you or by an agent, end a server that gives no answer for about 6 seconds and start another. Every chat and every command under way is cut. What vibecode asks in the background leaves a slow one alone | while OpenCode is slow, wait, and open no second window. `opencode service status` only looks and ends nothing |
| 25 | **In a job on vibecode itself, harm that is not the last merge waits for a review.** Its docs lie in the same repository, and each merge also writes `docs/MERGES.md` there: once another went in, the take-back is no longer its exact reverse. In your own project any of the last 50 can be taken back at once, while nothing has changed its files since | let another agent review the job that takes it back; that comes first. Or answer the coordinator with your yes when it names that job and says that nobody has reviewed it. If the harm brought a test, only the review helps |
| 26 | **What a job took out can come back unread,** a rule in your docs or a fault in the code, when that job is taken back at once as harm. vibecode notices it only where the file stood again exactly as before that line came: not when the line was there from the start, was moved in, or other lines had changed. A rule file for agents, and what you said yes to as a change of vibecode's core, always wait | the coordinator is told to tell you what was taken back and to have it looked at. Look whether something is in it again that you wanted gone |
| 27 | **On macOS or Linux with a space in the path of your home folder, an agent can copy a private key or a login file by its full path.** What it prints of a private key stays hidden. | give that home folder a path without a space |

How a part behaves when things go wrong: [The parts](the-parts.md).
