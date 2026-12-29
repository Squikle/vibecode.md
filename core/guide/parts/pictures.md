---
kind: part
kit: core
order: 16
answers: What does pictures do, and what do I see when it goes wrong?
does: Measures how your app looks
trouble: It cannot look, or reports something you like as it is
---
# pictures

**It opens your app like a visitor would, takes pictures, and measures what looks wrong.**

## What it does for you

- **Things on top of each other,** stuck together or cut off, and a button left alone in its line: `kit pictures overlap`.
- **Things that jump or flicker** when you point at them or press them: `kit pictures jitter`.
- **Text that is hard to read:** `kit pictures contrast`.
- **One picture of all of it:** each run ends with the path of its `sheet.png`. Open that one first.
- **Your own app stays as it is.** It looks at a second copy and closes that again.

## When to run what

- **After a change to the look:** `kit pictures overlap`, then, only with sample data, `kit pictures overlap --paths press`: a menu shows only when pressed.
- **When something moves:** `kit pictures jitter`. **After a change of colour:** `kit pictures contrast`.
- **Only if you tune animations, or your app draws on a canvas:** `kit pictures motion hover`, and "A drawn scene" in the README.
- **Careful with `press`:** it really presses every button. Use it only with sample data.

## When it goes wrong

| What happens | What you see, and what to do |
|---|---|
| `does not say how a copy of the app starts` | ask an agent to fill in `second` in `.kit/app.json`, or name a page with `--url` |
| `the project has no Playwright` | that is the program that steers the browser. The two commands to install it stand in the message |
| `not_looked_at` | the run did not see all of the page, and names what. Zero findings then do not mean that all is well |
| `nothing to look at` | the page was empty or not there. Open the address yourself first |
| `frame_times: not judged` | nothing is broken. Only a run with `--gpu` can say whether motion is smooth |
| It reports something you like | leave it. It measures, you decide |

**It does not see everything:** rows that touch, a thing that stands out of line with its neighbours, a plain block over words,
words that move inside a box that stands still, cut corners, odd shades and empty holes still need your eye.

**Works with:** [branch](branch.md): an agent looks at its job this way before it says it is done.

**All details:** [README of pictures](../../pictures/README.md)
