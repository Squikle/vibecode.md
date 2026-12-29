---
kind: part
kit: core
order: 6
answers: What does guard do, and what do I see when it goes wrong?
does: Refuses what could lose work or leak a password
trouble: An agent is refused something harmless
---
# guard

**Every command of an agent is read before it runs. What it knows to lose work, leak a password or send something out is refused.**

## What it does for you

- **Work is safe:** no wiping of edits, no forced push, a plain one only when your last message is `push it`, `push` or `push <branch>` and the work is tested and reviewed, no deleting outside the agent's own copy.
- **`main` is safe:** code gets in only through a tested and reviewed job.
- **Secrets are hidden:** a key that a command prints does not show when the kit knows it or it looks like one, and no known login file is opened. It knows the keys you typed into OpenCode's own sign-in and the logins it renewed too. A password without a telling name beside it can still show.
- **Nothing leaves your machine by the ways it knows:** no message, no upload, no comment. Not held: a file sent with `scp` or by a script ([Known faults](../known-faults.md), number 7).
- **Nothing starts by itself behind your back:** no agent writes a start-up entry, a scheduled task or a shell profile, and the usual ways to fetch a program and run it at once are closed (`npx <tool>`, `uvx`, `pnpm dlx`, `npm create`). A tool that the project has runs with `npx --no <tool>`. In OpenCode's `build` chat, which is yours, all of it is allowed.
- **It says what needs a review.** Every change of yours does, a text too, and so does an update of the kit.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| An agent is refused | a line `gate: <why>; fix: <what to do>` in its chat. It does what the `fix:` says |
| Something harmless is refused | it happens now and then. Tell the coordinator if it keeps coming |
| With `mails` on `noreply` a push from your fork is refused for commits of others | the fork is behind the project it came from. Bring it level on the server first ("Sync fork" on GitHub), then push again. Do not write their commits anew |
| `mails` is on `noreply`, and git's hooks lie among the project's files, as with husky | no push is held back; `Now.md` says so under **Stuck**. Before a push look yourself: `git log --format="%h %an %ae %cn %ce" HEAD --not --remotes` |
| `mails` is on `noreply`, and your git has a global `core.hooksPath` | no push is held back; `Now.md` says so under **Stuck**: that folder is for all your projects, so nothing goes in. For this project alone, typed by you: `git -C "<project>" config core.hooksPath "<project>/.git/hooks"`, then restart the coding tool. The hooks in your global folder no longer run in this project |
| `mails` is on `noreply`, and another tool wrote `.git/hooks/pre-push` anew | no push is held back; `Now.md` says so under **Stuck**. If `.git/hooks/pre-push.main-chained` is that tool's older hook, you delete it and say "restart OpenCode" in the chat: the check is back, and the tool's new hook runs first |
| Something wrote over the project's settings, `.kit/kit.json`: no chat is seen, and nothing starts | the coordinator brings back the last saved ones by itself and tells you; a change of yours that was not saved yet is kept, and it tells you where. If it does not answer, ask for it in OpenCode's own `build` chat; if that is refused, run `python -I -X utf8 tools/kit/kit.py settings back` in your own terminal, in your project's `.vibecode` folder (macOS: `python3`). If agents are still refused because the settings could not be read, type `opencode service restart` there: it cuts every agent on this computer (started by `opencode serve`: restart it where it runs) |
| A guard does not load | `Now.md` names it under **Stuck**, and no new work starts. Restart OpenCode |
| OpenCode or vibecode is new, and `Now.md` says "walls not checked yet" | type `/audit security`: first a free check of about 5 minutes, then it asks whether the security role looks closer, for about $1. Until then work goes on |
| You want to do it yourself | use your own terminal: [what is refused there](../daily-use.md#in-your-own-terminal). OpenCode's own `build` chat is freer too |

**What it is not:** a wall against someone who wants to get past it. It stops slips, not intent. A script can still delete files, and in rare cases an agent can still commit on `main` by accident: [Known faults](../known-faults.md), number 4.

**Works with:** [roles](roles.md) says who may do what, [branch](branch.md) is the way in that stays open.

**All details:** [README of guard](../../guard/README.md)
