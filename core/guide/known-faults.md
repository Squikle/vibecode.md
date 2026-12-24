---
kind: start
kit: core
order: 7
answers: What is broken today, and how do I stay clear of it?
checked: 3.0.0
---
# Known faults

**Seventeen are known in 3.0.0, most of them rare or small. The first seven can cost you something.**

Limits of a single part stand on that part's page. A fault that is fixed leaves this list.

## Can cost you something

| # | What happens | Stay clear, or the way out |
|---|---|---|
| 1 | **A pull from somebody else can change or delete what lies in `.vibecode`,** your plans, lessons and open jobs too, without a question. What it changed there can then run on your computer. The first update after 3.0.0 mends it | until that update, use 3.0.0 only in projects to which nobody else pushes. One that has moved already: do not pull there, and keep a copy of the whole `.vibecode` folder outside the project, nothing else brings it back |
| 2 | **An edit you save in the very moment of a merge can get lost,** without a word. Only if the job changed that same file and you save it while the merge writes, as a rule well under a second. What you saved before is safe: the merge waits | when a job is about to land, do not work on its files in the project's own folder. Your editor still has the text: save it again |
| 3 | **A file you typed into a tool's folder goes with the job's folder.** Only in folders such as `node_modules/`, `.venv/` or `dist/` that git ignores. Anything else of yours is kept | keep your own files out of those folders |
| 4 | **An agent can still commit straight on `main`,** by accident: a script that commits by itself, or a mistyped folder right after another program | look at `git log --first-parent main` now and then. Code there should come from a merge; small commits in `docs/` are normal |
| 5 | **A red test can be published** in two cases: it was moved into another group of tests that was there before, or its repair was published and later undone in a file outside the group's `paths` | leave `paths` out of `.kit/ci.json`, or name every folder the tests depend on. Give moved tests a group of their own |
| 6 | **Your own OpenCode setup does not reach the agents:** your rule files (`~/.config/opencode/AGENTS.md`, `instructions`), skills, plug-ins and tool servers stay out of a project's chats. What you told your agents only there does not hold here | tell the coordinator: it writes the rule into the project. Or let a thing back in: [`let_in`](parts/settings.md) |
| 7 | **A project from a zip that holds its own `.git` folder** can start programs named in there, whenever any git looks into it, vibecode's too, also before you said yes | delete that `.git` first, or `git clone` the project instead: a clone brings no such settings |

## Makes you wait

| # | What happens | The way out |
|---|---|---|
| 8 | **The first job of a new project stops before it lands,** as long as nobody has said which command runs your tests | tell the coordinator the command, or that there are no tests yet. Best in your very first message |
| 9 | **A stop is not seen** when you press it in the split second between two steps. The agent goes on some minutes later | press again, or tell the coordinator to stop the job |
| 10 | **An agent hangs and nobody ends it.** After 70 minutes the page calls it `silent`, the chat is not told | press stop in its chat, then write "go on" there |
| 11 | **Under 20 GB of free disk no new job starts.** Only the page says so | make room. It goes on by itself |
| 12 | **A new group of tests that cannot run on this machine holds up publishing** | tell the coordinator to take it out of `.kit/ci.json` until the rest is published |
| 13 | **A commit you left open holds up merges,** and so does what a killed git of your own left behind | finish the commit. Else the chat is told after 15 minutes, with the command. Before it runs: is a commit message still open somewhere, in a container too? Your next commit would undo that one |

## Small things

| # | What happens | The way out |
|---|---|---|
| 14 | **Kept files pile up** in `.work/<job>/kept/`. `Now.md` does not list them | delete what you do not need. `kit batch` names them |
| 15 | **A browser is left running** that a builder opened for a look | end it by hand |
| 16 | **A chat runs on another effort than the kit asks for.** OpenCode remembers what you last picked by hand for that model, and that wins | pick again in that chat. The line under the input shows it |
| 17 | **An edit put aside with `git stash` before the way back** can end in a conflict when you bring it back | it is still in the stash: solve the conflict, nothing is lost |

How a part behaves when things go wrong: [The parts](the-parts.md).
