---
kind: part
kit: core
order: 22
answers: Somebody sent a change to my project. What now?
does: Reads what other people send, and asks you for a yes, a no or a later
trouble: GitHub gives no answer, or a request changed after your yes
---
# pulls

**Other people send changes to your project. You hear in one line who wants what and whether it fits. You say yes, no or later.**

## What it does for you

- **You want to hear of a new one by itself?** Say "ask GitHub once an hour for pull requests". Then your own `gh`, if it is signed in, is asked once an hour, and the coordinator is told. It is off until you say so. Nothing is taken by that.
- **Ask "any pull requests?"** in the chat: who, what, how big, how old, does it fit.
- **A fresh reviewer reads it** before you decide. Nothing of it runs on your computer.
- **Yes:** it becomes a job like every other, with tests and a review. The name of the one who made it stays on it. From here on its tests run on your computer.
- **No:** you read the friendly reason first, word for word. Exactly that is sent.
- **Later:** nothing happens, and it stays in the list.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| it changed after your yes | it is not taken. You are told what is new and asked again |
| no net, or `gh` is not signed in | one line that says so, and nothing is half done. `gh auth login` is yours |
| your project is on GitLab | this part knows only GitHub |
