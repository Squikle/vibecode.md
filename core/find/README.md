# find: what was already said, decided or reported here

`kit find "<words>" [--in chats,docs,reports] [--since <days>] [-n <count>]`, then `kit find --show <hit id>` for a hit with what stands around it. Nothing of it gets into a prompt by itself, and no model is asked.

| File | What |
|---|---|
| `cli.py` | arguments, the answer (about 1,500 tokens at most) |
| `rank.py` | which pieces fit best; the index does not depend on it |
| `index.py` | the index `.work/kit/find.sqlite`; the owner may delete it at any time, no agent may |
| `chats.py` | this project's chats, and who said what |
| `files.py` | docs and reports, in paragraphs |
| `mask.py` | what is hidden, also in the last lines of a log that go into a chat (`log_end`) |

**Read**
- **Chats:** the texts of messages, and what was asked and answered in the question tool. Not read: what tools printed, and what a model thought.
- **Whose chat:** the folder is in this repository, one of its worktrees, or a removed one under `.vibecode/jobs/` or, from an older kit, `<repository>-wt/`, also when a rest of it still stands there. A child chat in a folder of no repository belongs to its parent. One in another repository never comes in.
- **Docs:** `.md`, `.txt`, `.rst` that git tracks in the main checkout and in the hidden folder, under the setting `docs`; the names of the hidden folder's begin with `.vibecode/`. **Reports:** `.md` in `.work/`, four folders deep, without the vault, clones and review packs (`pack*.md`).
- Left out and named in the answer: notes in `.work/` over 1 MB (a doc is read at any size, also where `docs_folder` stands in `.work/`), a link that ends outside this project, a link to nothing, and names that say secret, password, credential, login, API key or `.env`; for a link its real name counts too.

**Order:** the words a piece holds (rare ones weigh more), how close they stand, then who and when. The owner counts 1.4, code 0.6; age takes at most a quarter. So at equal match the owner's oldest word stands above an agent's newest. The age of a doc is its last commit, or the newest day that the paragraph names.

**Who said it**
- A question in the question tool is the agent's, the answer the owner's; a hit on one shows the other in brackets.
- `engine.messages` decides the rest. What a program posted into a chat counts as `code`, and so does a typed message that is only a `<system-reminder>`, a background result or a `[watch]` line.
- `code` is also a brief from one agent to another: the engine cannot tell them apart.
- Text that the owner pasted counts as the owner's. What they quote of an agent of that chat is shown with who wrote it and when (`../engine/README.md`), also where a hit begins in the middle of it. That stands in the index, so those words are found too: a search for `coordinator` also finds messages that quote it.

**A repeat** is left out only when the same speaker's text is equal but for case and blanks; the newest is shown, and the last line counts the others.

**Hidden as `<masked>`, before anything is stored** (rules and their limits: `mask.py`)
- The known forms of keys; a long random-looking word near key, token, secret, password or in `NAME=value`. A word that PowerShell broke over lines (`     | `) is judged as the one word it was, and what stands on
  the next such line behind a hidden end goes too.
- What stands on the same line behind `password`, `passwd`, `pwd`, `pw`, `pass`, `secret`, `token` or `key` and a `:`, `=`, `->` or `is`, up to 200 characters. Behind the first four also what stands on the next line. `Passwort`, `Kennwort` and the Russian word count as `password`, and four digits or more behind `pin`. The bare form `key: value`, and a sentence such as `the key is to ...` (`is` and a small word), stay.
- The whole answer to a question that names a password, pass, key, token, secret or PIN, in its text or its header; the question stays.
- **Hiding by pattern misses some.** A password written without its name stays. So does a short value on the line below `token:`, `key:`, `secret:` or `pass:`, and one that only stands near its name (`login admin / x`, a table cell, `keys: x`). It also hides harmless lines, such as `key: docs/look.md`.
- **Broken keys that can still show a part:** one broken by a plain line end or by `\n` in JSON; a password with blanks that PowerShell broke; up to 44 letters of a JWT's third part; a key with a cursor move in its middle and its name before a blank (`--password`, `Bearer`, `the key`), when other lines of the text hold a move too.

**Traps**
- A session row's own `time_updated` lags behind its messages. A chat is read again when its messages or parts grow in number, its last message changes, or one of the 30,000 newest rows does. Looking at all rows took 2 s a call. So an old message that is edited while nothing else in its chat changes can be missed, and a single part removed from an older message stays findable, also when the chat grows.
- `bm25` with a list of rows took 15 s for four common words; so `rank.py` counts by itself.
- `NOT READ` in an answer means that something may be missing. Only `NOTHING FOUND` means that all it reads was searched: no output of tools, no large or secret file.
- An engine without a database of its own is read through `sessions()` and `messages()`.
