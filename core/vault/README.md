# vault: the docs as linked notes

`kit vault build` makes an Obsidian vault of `main`'s docs: a note for each batch, feature, decision, question and merge, each
doc itself, and tables over them. Code does it all, no model. `kit merge` starts a build that nobody waits for.

| File | What it does |
|---|---|
| `cli.py` | the commands |
| `build.py` | one build, its record `.work/kit/vault.json`, and `check` before a merge |
| `source.py` | the docs of a commit, and from git when each came and what a merge touched |
| `parse.py`, `props.py`, `logs.py`, `text.py` | read the tables, a batch's cause and files, the logs |
| `notes.py`, `views.py` | make the notes; the tables, the hub and Obsidian's few settings |
| `keep.py`, `bases.py` | the only code that writes a note; tables merged by meaning |
| `history.py`, `app.py` | the vault's own git history; Obsidian itself |

## What the owner writes stays

- A note that nobody changed gets the new docs. A changed one gets both, line by line; a table by its views and columns.
- Did both change the same line, the owner's note stays as it is. The new version waits in `.vaultify/conflicts/`, and the hub,
  `kit vault status` and the build name it. Once the owner, or an agent on their word, has merged it by hand: `kit vault resolve <note>`.
- A note whose doc is gone goes too, unless the owner wrote in it. A note
  the owner moved or renamed is theirs from then on, and the doc's own note comes again at its place.
- Before a build writes, the vault's own git keeps `edits <time>`, afterwards `build <commit>`. It is never sent anywhere.
- Each note is swapped whole. A build may be killed at any moment, and Obsidian may save at any moment. A save that cannot go back
  into its note becomes a note in `saved/`; the hub and `kit vault status` name it until the owner moves or deletes it.
- An older tool's notes in `mesh/` are taken over when they stand as its last `build` left them; one with an edit stays and is named.
- **A build never writes `live/`:** `kit view` does. `mesh/` comes from `kit relate export`, when that part is there.

## What a project sets, and where a failure stands

- **Whose questions:** `"owner_names": ["Sam"]` in `.kit/kit.json`, the names that the docs call the owner by. A question with one of
  them, or with the words `for the owner`, gets `for_owner` and stands in the table "For the owner". Without the list only the words count.
- **A build that broke off** stands under `error` in `.work/kit/vault.json`, and `kit vault status` says it. A build after a merge runs
  by itself, so whoever watches the project looks there.
- **A path that is too long for the system** stands under `long` in that file. Its note does not get the docs, all others do.

## Logs

A `.md` file in `docs/log/`, or in `.work/log/` for one that git never sees. Each line that starts with a date is a note:

```
- 2026-11-26 18:49 GATE verdict=red sha=c389b513 seconds=241 #ci
- 2026-11-26 18:50 SPAWN `alpha` builder minutes=12.5
  an indented line right under an event is its body
```

`key=value` becomes a property, `#word` a tag, a batch's name in backticks a link.
