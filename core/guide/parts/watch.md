---
kind: part
kit: core
order: 18
answers: What does watch do, and how do I have a program of mine watched?
does: Says what stands still
trouble: Something stopped, and nobody said so
---
# watch

**Says by itself what stands still, and brings back what you set aside. No model runs in it.**

## What it does for you

- **Your own programs are watched too:** a backup, a sync, a download. One that stops is told once, and your next message in a chat brings a line `STOPPED`.
- **"Not now, ask me in January"** comes back in January.
- **No work stands unseen:** hours without a finished job, a free place nobody uses, a test run that died, a file that nobody saves into the project.
- **It says each thing once,** and again only when it is a new case.

**You need no command.** Tell the coordinator "watch my backup", "remind me on Friday" or "I know, be quiet about that until Monday".

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| It speaks of what you know | say "quiet until Monday". A full disk, a stopped clock and a red `main` cannot be quiet |
| It says nothing at all | `kit watch` says when somebody last looked. The rule must be on: `kit tick mode watch live` |
| It cannot look at something | it says so once, with the reason, and goes on with the rest |

**Works with:** [tick](tick.md) runs it every 5 minutes, [guard](guard.md) puts the line into your message.

**All details:** [README of watch](../../watch/README.md)
