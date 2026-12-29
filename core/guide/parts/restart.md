---
kind: part
kit: core
order: 23
answers: What happens to everybody when OpenCode restarts?
does: Restarts OpenCode, and everybody goes on
trouble: OpenCode does not come back after a restart
---
# restart

**Tell the coordinator "restart OpenCode". Everybody goes on where they stood, and you start nobody again.**

## What it does for you

- **You see first what it cuts:** who is at work, in each project. One OpenCode serves all of them.
- **It waits 2 minutes** before it restarts. Until then "call the restart off" stops it.
- **Whoever would wait for ever is told** which command of theirs was cut, and goes on.
- **The chat you asked in hears** who was cut, and how each went on.

One yes of yours is one restart.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| OpenCode does not come back | a file opens on your screen. It says what to do and who was cut |
| The restart itself was cut off half-way | say "restart OpenCode" again. It finishes: nothing is cut twice, and nobody is told twice |
| A program goes on that a cut command had started | the agent is told to look for it, and to end it if it is its own |

**Works with:** [guard](guard.md) lets no agent restart OpenCode any other way.

**All details:** [README of restart](../../restart/README.md)
