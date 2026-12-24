# design: the collected rules of design

`kit design` lists the rule sets; `kit design <number>` or `<word>` prints the one that fits, or lists those that do;
`kit design how`, `kit design mistakes` and `kit design defaults` print the three pages. It asks no model.

| File | What |
|---|---|
| `how.md` | reading order, the look spec, the look review, the states, after a pick |
| `mistakes.md` | the known mistakes of a look, in any project |
| `defaults.md` | starts for what a product leaves open, and how each line of `mistakes.md` is proven |
| `rules/01` to `12` | the rule sets; `rules/README.md` says when to read which, with licences and credits |
| `shelf.py` | finds the sets; imports nothing of the kit, a caller gives it this folder |
| `cli.py` | the command of this kit |

- **In the project, not here:** the owner's picks (`docs/design/taste.md`), its colours, sizes and motion times.
- **A new rule set:** a file `rules/NN-name.md` and its row in the table of `rules/README.md`, whose first cell is the
  file's name; a copy keeps its source and licence line.
