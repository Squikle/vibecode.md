---
kind: part
kit: core
order: 13
answers: What does app do, and what do I see when it goes wrong?
does: Restarts your app after a merge
trouble: Your app shows the old version, or does not start
---
# app

**After a merge your app restarts by itself, once the project says how it starts. You reload the page and see the new version.**

## What it does for you

- **It restarts in the background.** The merge does not wait for it.
- **One restart at a time.** Merges that come in while it works give one more restart, and that one has everything.
- **It leaves your app alone** when only texts or tests changed.
- **It starts your app again** at the next merge if it was down, for example after a reboot.
- **It says which version runs,** and whether `main` is newer: `kit app status`. When it cannot know, it says "not sure" and why. An app that does not tell its version gets one more sentence: "the app does not tell its version, so this is what was started, not what was seen".

It is off until your project says how its app starts, in `.kit/app.json`. Ask the coordinator: "restart my app after each merge".

**Your app can tell its own version, and then nobody has to guess:** it answers the commit from `APP_COMMIT`, which it gets at its start, at a path of its own, and `"version"` in `.kit/app.json` names that path. Ask the coordinator: "let my app tell its version".

**For the agent that sets it up:** where `up` ends and swaps the app in under a second, give `version`, or let `up` wait 1 second between the old app and the new one. Else each merge ends in "not sure".

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| The new version does not start | the coordinator is told within minutes, and again every two hours while it stands. `kit app status` says why, and which version ran before. The next merge tries again. Until then your app may be closed: one that is started by a command that stays, like `npm run dev`, has to end before the new one begins. `kit app run` tries the same version again |
| You started the app by hand, and the address is taken | `kit app status` says why; that can take 20 minutes. Close your own one, then `kit app run`. An agent ends only one that it started, else it tells you |
| The page is still the old one | reload it. Still old: `kit app run` restarts it in any case |
| `kit app status` says "not sure which version runs", or a publish says `NOT-SURE` | it says why. `kit app run` restarts it; after a publish, publish again then. If it says so after every merge, let your app tell its version, see above |
| You do not want it on this computer | write `{"follows": false}` into `.work/app/here.json` |

**Works with:** [branch](branch.md) brings the change into `main`, [gate](gate.md) publishes it and waits for the same restart.

**All details:** [README of app](../../app/README.md)
