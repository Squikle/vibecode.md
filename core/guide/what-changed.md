---
kind: start
kit: both
order: 3
answers: What did the last update bring, what is different from the older kit, and what is still missing?
---
# What changed, and what to expect

**Agents build, review and decide; plain code does the waiting, the testing, the merging and the reminders. So work goes on without you, and less is forgotten.**

A long chat is still shortened by itself. The coordinator then gets back the messages of yours that are still open, word for word, as many as fit into 40,000 characters. All of them, however old (counted from a week before the kit first ran with this update), stand in one file that it is told of: `.work/kit/open-words.md` in `.vibecode`. A message leaves that file only when it was answered by a job's report or by your own yes, or when two agents looked and say why it is done; `kit words --closed` lists those.

## What is new in 3.1.0.2

The text that each agent works by was written anew. In 3.1.0.1 only one thing was new: what your agents hand in waits until the coordinator has ended its turn.

**What you will notice:**
- **Small faults are shown to you before they are mended.** An agent that sees one beside its job writes down what is wrong and how sure it is. You get them as one list and say yes to it, or strike what you do not want. What is broken right now is mended at once.
- **A plan or a look waits for your yes.** Until now it was built if you said nothing.
- **A wish on hold for your yes stays on hold** until you say so. The coordinator cannot lift it by itself.
- **What nobody has reviewed is sent to your server only after your clear yes** to a message that names it.
- **What is simple and not blocked comes before big new features,** and nearly finished work before both. A big wish is still planned whole.
- **What you praise is not made a rule by itself.** You are asked whether to keep it.
- **An icon or a drawing that the designer made goes into your app as it is,** not drawn a second time.
- **Security looks at the whole project first,** then at the change, and also when a job lets in text from a new source.

**Stricter:**
- **The reviewer mends nothing itself.** A small mistake can stay in until you have said yes to the list. Why: nobody read those mends.
- **The researcher keeps its notes in one folder** and may not edit the orders of other agents. Why: it reads foreign pages. Its command line is still open, so this is a rule there and no wall.
- **Your plans stay private:** no full plan and nothing of a coming one goes public, unless you allow that text.

**Dearer or slower:**
- **You are asked more often,** also about things that you would not notice but that can matter to you. Work can stand still until you answer.
- **The librarian runs on Opus,** at about twice the price.
- **Agents read more before they start,** the coordinator about a fifth more.

## What is better in 3.1.0

- **Your open messages come back whole** when a long chat was shortened, up to 40,000 characters; the rest stands in a file it is told of. In 3.0.0 only a part did: 8,000 characters in all, 400 of each message.
- **Your plans, lessons and records are copied every 30 minutes** into `~/.vibecode-notes/` in your home folder, with the keys it knows blanked. So they outlive a lost `.vibecode`. The copy lies on the same disk. You want none: tell the coordinator.
- **You may use it where others push too.** The timer starts none of vibecode's own files that a pull changed, and your plans come back from the copy. Only where your finished work goes out by merge requests does the coordinator pull for you and refuse a commit that touches `.vibecode`. What is not held: [Known faults](known-faults.md), number 1.
- **No new job goes in without a review unless you say so.** In 3.0.0 the coordinator could let a job in without a review for a reason of its own. Now only your own words can. One exception: it may take back one whole job right away when it does harm, one of the last 50, as long as nothing has changed its files since. Not one that brought a test, a rule for agents or a change of vibecode's core you said yes to, nor one that deleted, moved or emptied a file, or put one back to what it once was: nobody can tell that from a mend, so another agent looks at it first, or you say yes. What it does not notice: [Known faults](known-faults.md), number 26.
- **A pull request is open, from somebody or from another computer of yours?** Say "ask GitHub once an hour for pull requests", and your coordinator hears of a new one by itself, by your own `gh` if it is signed in. It is off until you say so. Nothing is taken without your yes.
- **`push it` is enough.** Type just that, and the coordinator pushes what is tested and reviewed.
- **A question comes as a message,** says what each answer does and what waits for it. No agent opens a window to click in any more: one that waits for a click held the whole chat.
- **A clear wish that one builder can do starts at once,** without the long planning before it.
- **An agent that hangs is told to your coordinator after 12 minutes,** not only shown on the page after 70. Say "restart OpenCode", and everybody goes on where they stood.
- **What still stands is told again.** Your coordinator hears every two hours, in one message, of each stopped job and all else that stands still, until it is over or marked as seen to. In 3.0.0 it heard of each once. So it is with a problem of the kit itself.
- **A password in what your app prints stays out of the chats.** The kit shows its last line when a start, a test or a publish fails, and hides there what looks like a password or a key.
- **Your app did not start after a merge?** Your coordinator is told why, within minutes. In 3.0.0 nobody was.
- **There is a role for security.** It reads each change of a guard. `/audit security` lets you start it.
- **More keys are hidden:** those you typed into OpenCode's own sign-in, those in your OpenCode settings, and logins that were renewed.
- **The usual ways to fetch a program and run it at once are closed to agents:** `npx <tool>`, `uvx`, `npm create` and the like. One you have installed still runs. They write nothing that starts by itself either.
- **`/todo`, `/pacer` and `/polish` work in a project's chats,** if you have these add-ons. New is `/whatsup`: what waits on you, who works, and the newest links. Get it with `vibecode addons install now`, then say "restart OpenCode" in the chat.
- **Git hooks stay out of a folder that all your projects share.** 3.0.0 wrote its own in there; they are taken out when a project with 3.1.0 is opened.
- **Vibecode's own files in a project can be changed, on your yes.** `kit status` lists what was changed. But a project with such a change cannot take an update until the change is taken back: [Known faults](known-faults.md), number 18.

### Gone, stricter or dearer since 3.0.0

The whole list, for whoever updates and for the agent that asks them. It comes as one piece; what can be switched off says so.

**Gone:**
- **The window with answers to click,** for every role. A role asks in a message and ends its turn. Why: the window held the chat until somebody clicked, and work nobody watched stood still in it.
- **The order to save a lesson after each mistake,** and old lessons at an agent's start. What was noted stays and can be looked up. Why: agents wrote rules that you never saw.
- **vibecode's git hooks in a folder that several projects share.** Where your git uses one, no hook looks at a push or at a commit on `main` there; the guard in the chats does. A hook you changed by hand is kept, and you are told where. Why: they refused merges in all your projects.
- **The line that told a shortened chat not to ask whether to go on.** Why: it could be read as leave to go on where your yes was needed.
- **The tool `rtk`:** no text names it any more. Why: it shortens what a test prints and does not say so.

**Agents may no longer:**
- **Fetch a program and run it** by the usual short ways (`npx <tool>`, `uvx`, `npm create`). So none begins a project with `npm create` either. What the project has installed runs, and in OpenCode's `build` chat, which is yours, all of it is allowed. Why: a wrong name can bring a stranger's program.
- **Set up what starts by itself:** a start-up entry, a service, a scheduled task, a line in a shell profile. Only in OpenCode's `build` chat, which is yours, is it allowed. Why: it would run unseen, also when vibecode is gone.
- **Open OpenCode's own settings file** (`~/.config/opencode/opencode.jsonc`). You change it yourself. Why: keys can stand in it.
- **Let a job in unread for a reason of their own.** The coordinator needs your words for that job by its name. Why: no new job goes in that only one agent has seen, unless you say so.
- **Change an `AGENTS.md` or `CLAUDE.md` in `.vibecode` straight away, like a page of docs.** It goes in by a job. Why: it is a rule for every agent.
- **Take a yes for you** on what cannot be undone, costs money, touches keys, takes something away or makes a rule. Only that step waits, the rest goes on. Any other question still goes on with the choice it named.

**Different:**
- **The license is no longer MIT,** but PolyForm Shield 1.0.0 with one more permission. Free to use, also at work, to change for yourself, and to build your own software with and sell that. Nobody may offer a product that competes with vibecode, made out of it or with it, not even for free. Software that has vibecode's code in it, or needs it while running for its main functions, may not compete with the other products that vibecode's maker offers and makes with it. You do not want that? Stay on 3.0.0, which stays under MIT.
- **A change of vibecode's own files or rules in your project waits for your yes.** It counts for the jobs that were named when you gave it. Why: a changed rule changes every agent.
- **A core value of your own no longer beats one of vibecode's by itself.** In 3.0.0 what stood under `## Core values` in the project's goal page won. Now it adds to vibecode's own. What you say in the chat still wins. Why: agents can write to that page.
- **Where your finished work goes out by merge requests, the coordinator's pull refuses a commit that touches `.vibecode`,** also one of yours from another computer. Elsewhere a pull is a plain `git pull`, which refuses none. Why: it could change or delete your plans.
- **Publishing stops at a key in a line and at a file named like a secret,** also when it goes by itself. A new or changed `.env.example` stops it too: if its values are made up, you push it yourself; the coordinator tells you how. Why: git keeps it for good.
- **`vibecode` asks once** before it opens a project whose `opencode.json` sets more than a few harmless things. Why: such a setting can start programs.
- **A model that is gone:** the nearest older one of the same provider stands in, and you are told. In 3.0.0 the role did not start.
- **A copy of your notes is made every 30 minutes,** on the same disk. You want none: tell the coordinator.
- **`/polish`, if you have that add-on and it is on,** sends what you type in a project's chat to its small cloud model first. `/polish` turns it off.

**Dearer or slower:**
- **The role `security` is new and runs on Opus:** when a guard was changed, and when you call it. A role of your own with that name needs another one first.
- **A new test has to be seen failing first:** the builder breaks the line it is about. That takes time.
- **Agents read more before they start,** a builder about a quarter more. After a chat was shortened the coordinator gets back up to 40,000 characters of open messages.
- **A stand-in for a model that is gone** may count up to 25 % more, only on a subscription.

## What is better in 3.0.0

- **Everything of the kit lies in one hidden folder, `.vibecode`,** with a git of its own. Your project's files and history stay yours, and nothing of the kit goes to your project's GitHub; after a move from the older kit, one line in `.gitignore` does.
- **Finished work goes in by itself,** once your tests passed on the job's own commit and a reviewer read it. If another job landed in between, the two are tested together only after the merge, before the kit publishes anything. You read afterwards what went in, and which old tests went and why.
- **A job no longer stands still unseen.** An agent that ends its turn too early is reminded within minutes. If that does not help, the job stops and your chat is told, after about 10 minutes. It holds up only jobs on the same files.
- **Your stop counts.** Press stop in an agent's chat and its job stays stopped, until you write in that chat or tell the coordinator to go on.
- **A question does not hold a finished job up.** It goes on with the choice it named. For 7 days the page shows it under "Went on without your answer", and you can still say otherwise. Only a choice that says `not done` waits for you.
- **One page shows how things stand:** `Now.md`. You need not ask.
- **A key that a command prints is hidden from the chat,** when the kit knows it or it looks like one, and the known files that hold a login are not opened. What that does not cover stands below.
- **A hidden folder that came with somebody else's project** opens only after your yes.
- **Your files in a job's folder are kept.** You typed a `.env` in there? After the merge it lies in `.work/<job>/kept/`, and the chat tells you the path.
- **A killed git or a computer that went out stops nothing for good.** A merge that was cut off is finished or taken back by itself.
- **Mistakes are remembered in code, not only in text.** A rule in a brief is a wish; the kit refuses what must not happen, and says the way that is right.

**Your server takes no push to `main`?** Pick "goes out by my merge requests" under **Finished work** in `kit menu`. Once your merge request is in, tell the coordinator: the kit takes the server's `main` in and keeps what was finished meanwhile.

## What is missing for now

- **A copy of your plans on a server by itself.** They lie in `.vibecode` and in the copy in your home folder, both on this computer. Against a broken disk, name a private repository to the coordinator: the copy goes there too. How: [Settings](parts/settings.md).
- **`/ask`, `/digest` and `/catchup`.** Ask the coordinator instead: it answers in its chat. What the work took shows `kit tally`, what went in shows `Now.md`.
- **Every key hidden.** A password without a telling name beside it can still show in a chat, and what you paste into a chat goes to the model as you wrote it. So paste none.
- **All tests at night.** The older kit can, once a timer is set up for them; here each job runs them before it lands.
- **Your own rules, skills and tools of OpenCode.** They stay out, so that a project works the same on every machine. How to bring one in: [Known faults](known-faults.md), number 6.
- **A brake on macOS when memory runs out.** On Windows no new agent starts then; on macOS you see to it yourself.
- **Other coding tools.** OpenCode only.
- **Other models by itself.** Its roles run on Claude models until you name others.
- **UNVERIFIED:** publishing to a real server. It is tested in made-up projects; nobody has tried it with a real one.

## The older kit and the new one

| | Older kit | New vibecode |
|---|---|---|
| **Where it lies** | in your project, in your project's git | in `.vibecode`, which your git passes over |
| **Finished work** | the coordinator passes it on | code passes it on |
| **"What's going on?"** | you ask in the chat | you open `Now.md` |
| **Deleted tests** | it is enough that the report names them | code checks that the report names each one, and the chat tells you which went and why |
| **Your message gets no reply** | it can go unseen | one reminder to the chat, then a line in `Now.md` |
| **Something fails twice** | the third bad review goes to the coordinator | code stops the job and tells the coordinator |
| **An update of the kit** | a script changes the files | it runs as a job: tested and reviewed first, then merged |

## What stays the same

- You talk to a coordinator in a chat.
- Every job is built in its own copy of the project, so jobs do not break each other.
- Your tests decide: on each job's own commit, and after the merge on `main` as a whole.
- Guards refuse the commands they know to lose work or show passwords. They stop slips, not somebody who wants to get past them.

## When your project moves

- **The project's own coordinator does it,** by a page: [move a project](move.md). You answer one question.
- **There is no command back.** The older kit's files leave in one commit, which `git revert` brings back; they all stay in git. The old `.work/` stays until you say it may go.
- **Your own scripts stay.** What of your own lines goes, the question names.

## What to expect

- **Small steps, fast.** One wish is one thing you can try.
- **Refusals in the chat.** A line that starts with `gate:` is a guard at work. The agent does what the `fix:` in it says.
- **Rough edges.** It is new. Read [Known faults](known-faults.md) once.

Next: [The parts](the-parts.md), or straight to [Daily use](daily-use.md).
