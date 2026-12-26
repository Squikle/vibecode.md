---
kind: part
kit: core
order: 14
answers: What does walk do, and what do I see when it goes wrong?
does: Tries the steps in a browser before you do
trouble: A step is marked as broken, or nothing was walked
---
# walk

**The steps you are asked to try are done in a real browser first, so you are not the one who finds out that they do not work.**

## What it does for you

- **A copy of your app starts** beside yours, with data of its own. Yours is never touched: a step that would go there, or to another server on your computer, is stopped and marked.
- **A browser does the steps,** one after the other, and the copy goes away again.
- **Each step has to prove something:** it ends with a look at what you would see then. A step that only presses a button is no pass.
- **A broken step has a name:** which one, why, and a picture of the page at that moment.
- **After a merge** the same steps are walked again, on all that is merged.

It is off until your project says how, in `.kit/app.json`: see `nothing is walked` below. Ask the coordinator: "let the steps be tried before I get them".

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `BROKEN` | the step, its reason and the path of the picture. The builder has to fix it. `kit walk show <job>` shows it again |
| `walked, but for: ...` | all that was walked is ok, and the steps named there were skipped. So it is no pass. Try these yourself, or ask the builder why |
| `nobody could judge it` | the steps proved nothing: one checks nothing (`step 3 checks nothing`), no report, no browser at the copy, or a file changed meanwhile. The line says which. The builder has to fix it |
| `did not get to its end` | the copy of the app did not start, or did not go away. The line says why |
| `not finished` | a step took over 5 minutes, or the copy did not start in 20. When the line asks whether `up` uses {port}, the builder has to look there. Else run it again: `kit walk <job>` |
| `not now` | another walk or your graphics card is busy. Run it again later |
| `nothing is walked` | the project does not say how. It needs `second`, `walk`, `walks` and `url` in `.kit/app.json` |

**It sees only what its steps look at.** Whether a page is pretty or feels right is still yours to say.

**One gap stays:** the browser cannot get past the copy, but what the code of a step file asks by itself, without the browser, cannot be stopped in every case.

**Works with:** [branch](branch.md) has the job whose steps are walked.

**All details:** [README of walk](../../walk/README.md)
