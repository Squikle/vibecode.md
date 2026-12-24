---
kind: start
kit: both
order: 3
answers: What did the last update bring, what is different from the older kit, and what is still missing?
---
# What changed, and what to expect

**Agents build, review and decide; plain code does the waiting, the testing, the merging and the reminders. So work goes on without you, and less is forgotten.**

A long chat is still shortened by itself, and then its agent gets back only a part of what you wrote: at most 8,000 characters, 400 of each message, from the last 7 days. If it forgot something, tell it to run `kit words`: that shows all you wrote in those days.

## What is better in 3.0.0

- **Everything of the kit lies in one hidden folder, `.vibecode`,** with a git of its own. Your project's files and history stay yours, and of the kit only one line in `.gitignore` goes to your project's GitHub.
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

- **A copy of your plans on a server.** Plans, wishes and lessons lie in `.vibecode` on this one disk, no longer on your project's GitHub. A private copy comes with the first update. If they matter to you, copy the folder yourself until then.
- **`/ask`, `/digest` and `/catchup`.** Ask the coordinator instead: it answers in its chat. What the work took shows `kit tally`, what went in shows `Now.md`.
- **Every key hidden.** One you type in by hand, a login that was renewed, or a password without a telling name beside it can still show in a chat. The first two come with the first update. Do not paste any into a chat.
- **All tests at night.** The older kit runs them; here each job runs them before it lands.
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
| **An update of the kit** | a script changes the files | it runs as a job: tested first, then merged |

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
- **Refusals in the chat.** A line that starts with `gate:` is a guard at work. The agent reads the `fix:` in it and goes another way.
- **Rough edges.** It is new. Read [Known faults](known-faults.md) once.

Next: [The parts](the-parts.md), or straight to [Daily use](daily-use.md).
