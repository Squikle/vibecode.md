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

- **Your own programs are watched too:** a backup, a sync, a download. One that stops is told, and your next message in a chat brings a line `STOPPED`.
- **"Not now, ask me in January"** comes back in January.
- **No work stands unseen:** hours without a finished job, a free place nobody uses, a stopped job, a test run that died, a file that nobody saves into the project, also one of its docs in `.vibecode`.
- **It does not let go:** what still stands is told to the coordinator again every two hours, all in one message, until it is over or marked as seen to. A job you stopped yourself is left alone.

**You need no command.** Tell the coordinator "watch my backup", "remind me on Friday" or "I know, be quiet about that until Monday".

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| It speaks of what you know | say "quiet until Monday". A full disk, a stopped clock and a red `main` cannot be quiet |
| It says nothing at all | `kit watch` says when somebody last looked. If its rule was switched off, tell the coordinator "switch the watch on" |
| It cannot look at something | it says so with the reason, and goes on with the rest |

**Works with:** [tick](tick.md) runs it every 5 minutes, [guard](guard.md) puts the line into your message.

**All details:** [README of watch](../../watch/README.md)
