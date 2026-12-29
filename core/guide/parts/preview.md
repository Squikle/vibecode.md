---
kind: part
kit: core
order: 15
answers: How do I see work before it is merged?
does: Opens work that is not merged yet, beside your own app
trouble: A job is left out, or the preview does not start
---
# preview

**You look at open work in the browser before it is merged. Your own app stays as it is, and so does its data, unless the copy has the address of a server of yours written into it.**

`kit preview on` opens all open jobs together, but those on vibecode itself, `kit preview <job>` one alone, `kit preview status` tells the address, `kit preview off` ends it. It ends by itself after 4 hours. It needs `second` in `.kit/app.json`, how a second copy of your app starts: ask the coordinator to set it up.

- **A job is left out:** the line names the file and the job it clashes with. Open it alone with `kit preview <job>`.
- **"moved since":** newer commits are there. Open it again to take them in.
- **It did not start:** `kit preview status` says why and names the log.
