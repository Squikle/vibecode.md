# pictures: a look is measured

`kit pictures` opens the app in a browser, takes its pictures and measures what an eye misses. It asks no model.

| Command | Finds |
|---|---|
| `kit pictures overlap` | parts that lie on each other or stick together; text that is cut off; a faded last line; a lone button |
| `kit pictures jitter` | what jumps, goes there and back, blinks, or moves at rest |
| `kit pictures motion hover` | animations beside the project's own times and curves; linear, overlong, bouncing ones |
| `kit pictures contrast` | text that is hard to read |
| `kit pictures shot rest search+dark` | nothing: a picture of each state, to look at |

**Needed:** Node, and a Playwright in the project (`npm install --save-dev playwright`, `npx --no playwright install chromium`).
**All options:** `kit pictures --help`.

**When:** after a change to the look `overlap`, then `overlap --paths press` on sample data: a menu shows only there. `jitter` when
something moves, `contrast` when a colour changed, `motion` when an animation did.

## What a run does
1. **It takes a copy of the app,** started by `second` in `.kit/app.json`, and ends it afterwards. `kit pictures up` keeps one
   between runs, `down` ends it. `up --sha <commit>` or `--wt <folder>` shows that state. It counts only in the folder that asked
   for it: a look from another job's folder takes a copy of its own, and `up` there says whose is up.
2. **Or a page that is there:** `--url http://127.0.0.1:3100`, also a file: `--url file:///C:/drafts/window.html`.
3. **It goes the ways:** `--paths rest,hover,press`. Each control is tried in turn, at most 80 (`--most`), 2 of a kind (`--each`).
   `hover` points at every row that reacts to the mouse, too, and at a button that shows only then; `overlap` at up to 300 things, 40 of a kind.
4. **It leaves a folder** in `.work/pictures/`: `sheet.png` (look at this one first), `look.json` (all findings), the pictures.

- **Never at the owner's app:** the port of `url` in `.kit/app.json`, the one this machine names instead (`here.json`), and those under
  `never` in `.kit/looks.json`. They are refused, and the browser finds no way there: not by a redirect, a frame or a script.
- **The page of a copy asks nobody else on this machine:** only the copy's own ports. Another server that it wants is named in
  `not_looked_at`. Not seen is what the copy's own server asks; and with `--url`, name other servers under `never`.
- **`press` really presses every control,** also "Delete" and "Send". Only on sample data.
- **It measures and does not judge.** `S1` is worst; a person decides what counts. Findings do not change how a run ends.
- **It ends in time:** after 15 min (`--limit <seconds>`), or 30 s after the page stopped answering. Nothing of it stays, also when
  it is killed.

| A run ends with | It means |
|---|---|
| 0 | all that is shown was looked at. `note` counts what is shut or covered, and says when nothing was pressed |
| 3 | not all of it: `not_looked_at` says how much, why, and the first three by name. "0 findings" is then no "all is well" |
| 2 | it could not look: no such page, an empty one, an answer of 400 and more, no time left |

**This is counted, not claimed:** each text, control, way and scrolling part that is there stays "not looked at" until it was. All of
this is named: out of view, past `--most` or `--each`, more than 6 half views long, not scrolled or only sideways, there only after
a press, written by a style (`::before`), asked by the browser (`confirm`), in a window that opened, in a frame, a shadow root or
a canvas without a `scene`.

## What `overlap` measures between parts
Parts are texts, signs (`svg`, `img`), key caps, buttons and fields.

| Finding | When | Left alone |
|---|---|---|
| `sign on text`, `button on text` and the like | they cross by 2x3 px or more inside one row (at most 4 lines high) | a menu over a list, a badge on the sign it belongs to, a sign inside a field, one thing shown fully in place of another |
| `stuck together` | two neighbours in a line, under 4 px apart | two buttons in one bar, a button's own sign beside its word, a badge that sits on its sign |
| `last line faded`, `last line cut` | a scrolling part in which 32 px or less are missing | a list that is really long |
| `button alone in its line` | under a row of like buttons, with no text beside it | a column of equally wide buttons; a row inside a tile of its own |

**It does not see, so look yourself:** two rows or tiles that touch, one above the other; an edge some px out of line with its
neighbours; a plain block over words (counted as "covered" if it lies on their middle, else not at all); words that move inside
a box that stands still; a row that reacts only by a script; a corner that is cut or square, an edge that fades out, a shade
that looks wrong, an empty hole; in a field the grey hint, and words too long for it. Zero findings do not mean that it looks fine.

## Two traps
1. **Frame times count only on a real graphics card.** Without `--gpu` the page is drawn by software, which drops frames of its
   own. Such a run says so (`frame_times: not judged`) and gives no verdict on them. So does `--gpu` on a machine without a card.
2. **Text drawn on a canvas has no colour one could ask for.** Its contrast is measured in a crop of the picture: the ink against
   its ground. An automatic check that reads only styles passes such text unseen.

## The ways on any page
| Way | For | What happens |
|---|---|---|
| `rest` | overlap, jitter | nothing is touched |
| `load` | jitter | the page opens |
| `hover` | overlap, jitter, motion | the mouse goes over each control, from the page as nobody has touched it |
| `press` | overlap, jitter, motion | each control is pressed; then Escape, or a fresh page if something is left |
| `scroll` | overlap, jitter | each part that scrolls, from its top, half a view at a time. `jitter` looks only for what goes sideways |

**A fault that needs two steps,** such as a press and then the mouse elsewhere, is found only by a way of your own:
`"overlap": {"stuck": ["click:.door", "hover:.head", "wait:400", "snap:rest"]}`, then `--paths rest,hover,stuck`.

## `.kit/looks.json`: the project's own ways
Not needed for an ordinary page. All keys may be left out.

```json
{
 "start": "/board",
 "wait": "document.querySelector('.ready')",
 "view": "1440x900",
 "never": [3000],
 "states": {
  "search": ["key:/", "type:dis", "wait:600"],
  "dark": ["run:document.documentElement.dataset.theme = 'dark'", "wait:300"]
 },
 "jitter": {"fold": ["move", "click:.fold", "settle", "rest", "wait:600"]},
 "overlap": {"zoom": ["wheel:0,-100 x3 @40", "snap:move", "settle", "snap:rest"]},
 "surfaces": {"menu": {"open": "click:.menu", "close": "key:Escape"}},
 "usual": {"jitter": ["rest", "fold"]},
 "tokens": {"file": "src/theme.css", "times": ["t-"], "eases": ["ease-"]}
}
```

| Key | What it says |
|---|---|
| `start` | the path that is opened, `/` without it; `--at` adds to it |
| `wait` | JavaScript that is true once the page is ready |
| `view` | the size of the window; `--viewports` goes first |
| `never` | more ports nothing is asked at, as numbers |
| `browser` | the folder whose `node_modules` holds Playwright, if it is neither the top nor one below it |
| `states` | states by name, for `shot`, `--recipe` and other steps |
| `jitter`, `overlap` | the project's ways for these two, by name |
| `usual` | the ways a lens goes when `--paths` is not given |
| `surfaces` | what `motion` opens and closes, by name |
| `tokens` | the file with the motion times and curves, and how their names begin. Without it: those the page has in `:root` |
| `points` | a place by name, as JavaScript that gives `{x, y}`; `free` is where the mouse rests |
| `canvas` | a drawn scene, see below |

**The steps:** `key:/` `type:text` `down:Control` `up:Control` `click:<css>` `rclick:<css>` `hover:<css>` `to:<css>`
`drag:<css> <x>,<y>` `away` `wheel:<x>,<y> x<times> @<ms>` `wait:<ms>` `settle` `size:<w>x<h>` `run:<JavaScript>`, or the
name of a state. On the command line `+` joins states, so a step with a `+` in it (`key:Control+k`) needs a name in `states`. A point may stand where a `<css>` does, and as `{point}` in `run:`. For `jitter`, `move:<turns>` and `rest`
say what the page is doing from here on; `turns` is how often the zoom may turn. For `overlap`, `snap:rest` or `snap:move` takes a look.

**A drawn scene:** an app that draws on a canvas has to say what it drew. `"canvas": {"scene": "app.scene()", "camera":
"app.camera()"}`, both JavaScript, `ready` (a promise: all is drawn) and `extra` (kept with each frame) if there are.
- `scene` gives `{"viewport": {"w", "h"}, "nodes": [...]}`, in the order they are drawn. A node has `id`, `parent`, `depth`,
  `bounds {x, y, w, h}` in screen px, `childrenAlpha`, `dimAlpha`, and `label {text, bounds, alpha, px, crumbs}`.
- `camera` gives `{"cx", "cy", "zoom"}`. It is taken out before a move is judged.
- `jitter` then watches the scene; `--of page` the page around it.

## Files
| File | What |
|---|---|
| `cli.py` | where this kit keeps things; all else imports nothing of the kit |
| `run.py` | the commands, the sheet, the results. Alone: `python run.py contrast --url <address> --top . --settings .kit/app.json --looks .kit/looks.json --out .work/pictures` |
| `second.py` | which page: never the owner's, one that `up` keeps, a copy of a commit. The copy itself is made by `walk/walk_copy.py` |
| `drive.mjs`, `steps.mjs`, `in_page.mjs`, `parts.mjs` | the browser: commands, steps, what runs in the page, how its parts sit beside each other |
| `overlap.py`, `jitter.py` (a drawn scene), `boxes.py` (a page), `motion.py`, `contrast.py` | the lenses: raw data in, findings out. Their numbers stand at their top |

**Its tests** need no browser, but `test_browser.py` does: `PICTURES_PLAYWRIGHT=<folder whose node_modules has it>`, else it is skipped.
