---
kind: start
kit: both
order: 3
answers: What is different in the new core, and what is still missing?
---
# What changed, and what to expect

**The new core does less, on purpose. Agents only build, review and decide; plain code does the routing, the waiting and the merging.**

## Why there is a new core

- **The older kit had grown heavy.** In one measured session on a small app, most of the steps were the kit's own housekeeping and hardly any built the app.
- **Waiting cost money.** A chat that waits, checks and passes messages on uses tokens for work that code does for free.
- **Written rules get forgotten.** A rule in a brief is a wish. A rule in code holds.

## What is different

| | Older kit | New core |
|---|---|---|
| **Finished work** | the coordinator passes it on | code passes it on |
| **"What's going on?"** | you ask in the chat | you open `Now.md` |
| **Deleted tests** | it is enough that the report names them | code holds the job until you say yes |
| **Your message gets no reply** | it can go unseen | one reminder to the chat, then a line in `Now.md` |
| **Something fails twice** | the third bad review goes to the coordinator | code stops the job and tells the coordinator |
| **An update of the kit** | a script changes the files | it runs as a job: tested first, then merged |
| **Way back out** | no command for it | one command |

## What stays the same

- You talk to a coordinator in a chat.
- Every job is built in its own copy of the project, so jobs do not break each other.
- Your tests decide, on the exact version that goes in.
- Guards refuse commands that lose work or show passwords.

## What to expect

- **Small steps, fast.** One wish is one thing you can try.
- **Refusals in the chat.** A line that starts with `gate:` is a guard at work. The agent reads the `fix:` in it and goes another way.
- **Rough edges.** It is version 0.1.0. Read [Known faults](known-faults.md) once.

## What it cannot do yet

- **Claude Code and pi.** OpenCode only.
- **Plan something big in parts.** The place for it exists (`kit plan`), the part is not built. Cut a big wish into pieces with the coordinator.
- **More roles out of the box.** No planner, architect, librarian or designer. A project can add a role of its own by hand: [roles](parts/roles.md).
- **Move a project over from the older kit.** There is no command for it.
- **Restart your app after a merge, or run tests every night.** The older kit has both.
- **Turn your docs into a vault.** The core writes only `Now.md` and a note per job.
- **Tell you outside the chat.** No pop-up, no sound: look at `Now.md`.
- **Other models by itself.** Its roles run on Claude models until you name others.

**UNVERIFIED:** publishing to a real server. It is tested in made-up projects; I know of no trial with a real one.

Next: [The parts](the-parts.md), or straight to [Daily use](daily-use.md).
