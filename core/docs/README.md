# docs: docs do not rot

`kit docs check | sizes | settings`. It changes no file and asks no model. The form of `.kit/docs.json`: `kit docs --help`.

| File | What |
|---|---|
| `cli.py` | arguments, the help |
| `page.py` | one Markdown text: headings, links, tables, and what is no text (code, comments) |
| `check.py` | where links lead, limits, the code map, what was there before |
| `settings.py` | each setting with its words from [settings](../guide/parts/settings.md) and its value here |

**New or there before**
- Held against the commit where this lane left `main`; `--staged` against the last commit. While a merge is under way also against what comes in. On `main` itself without a change nothing can be new, and the answer says so.
- **One rule:** a fault was there before when `main` has as much of it. It is known by its words (a row by its first 80 characters), so the same words twice where they stood once is one new fault.
- **A size is no fault:** a doc, a line or start reads over a limit are told as `over`, by `kit ready` too, and stop nothing. Nobody cuts a doc to get below one.
- A dead link, a broken row and a file without a row may also come from another doc: what left one in this lane and stands in another is no new fault. A renamed doc keeps its old ones.
- A link that breaks because its goal went is new, also when its own doc was not touched. So is a doc that `.kit/docs.json` names in full and that is gone.
- The answer names old faults and limits only for docs that the lane touched, five of each; the rest is a number, `--all` shows them.

**Links**
- Judged against the files git shows, so also by capitals; an ignored file counts as gone, for nobody else has it.
- Headings by the rule of the big code hosts: `Größe & Maß` is `#größe--maß`, a second `Same` is `#same-1`; also `<a id="...">`.
- `file.py:12` and `file.py#L12`: the file must have that line.
- **Counted, not judged:** web addresses, `mailto:` and the like, whole paths of one machine, what leads out of the project or into `.work/`, places in files that are no Markdown, `[[wiki]]` links (`kit vault`), `[a][b]` with no `[b]:`.
- **Paths in backticks** are counted. One that `main` has and this lane has not is `told`, five at most, and stops nothing: a report may name an old file.
- A piece of code in backticks that wraps over two lines is not known as code: a link in it is judged like any other.

**Tables:** a row with too few cells counts too, though it is shown: mostly a `|` is missing. So does a row below an empty line: it is no row any more.

**The code map** is `docs/ARCHITECTURE.md` with `docs/architecture/`. Each source file needs its row there, a script in `tools/` in `docs/tools.md`, if there is one. Tests need none.
- **A name with its folder** (`ui/run.py`, or `ui/` and `run.py` in one row) stands for each file whose path ends so.
- **A bare name** stands for one file a row: two files `run.py` need two rows, or a folder.
- **A map of folders:** when more than half of the files that were there before this lane have no row, what lacks one is counted, no fault.
- A file that stands in the first cell of a row must be there, unless git ignores it or it stands in brackets: `(was ...)`. Elsewhere a path may be an example.

**One start read** may have 50 KB, or what `limits` says of it.

**Left out always:** `tools/kit/`, the kit's own copy, and symbolic links. Docs under `.work/` are counted, not read: git holds nothing to hold them against.
