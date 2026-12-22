# find: what was already said, decided or reported here

`kit find "<words>" [--in chats,docs,reports] [--since <days>] [-n <count>]`, then `kit find --show <hit id>` for a hit with what stands around it. Nothing of it gets into a prompt by itself, and no model is asked.

| File | What |
|---|---|
| `cli.py` | arguments, the answer (about 1,500 tokens at most) |
| `rank.py` | which pieces fit best; change it freely, the index stays |
| `index.py` | the index `.work/kit/find.sqlite`; delete it at any time |
| `chats.py` | this project's chats, and who said what |
| `files.py` | docs and reports, in paragraphs |
| `mask.py` | keys and tokens become `<masked>`, before anything is stored |

**Read**
- **Chats:** the texts of messages, and the owner's answers in the question tool. Not read: what tools printed, and what a model thought.
- **Whose chat:** the folder is in this repository, one of its worktrees, or a removed one under `<repository>-wt/`. A child chat in a folder of no repository belongs to its parent. One in another repository never comes in.
- **Docs:** `.md`, `.txt`, `.rst` that git tracks in the main checkout, under the setting `docs`. **Reports:** `.md` in `.work/`, four folders deep, without the vault, clones and review packs (`pack*.md`).
- Left out and named in the answer: files over 1 MB, and files whose name says secret, password, credential or `.env`.

**Order:** the words a piece holds (rare ones weigh more), how close they stand, then who and when. The owner counts 1.4, code 0.6; age takes at most a quarter. So at equal match the owner's oldest word stands above an agent's newest.

**Who said it**
- `engine.messages` decides. A typed message that is only `<system-reminder>`, a background result or a `[watch]` line counts as `code`.
- `code` is also a brief from one agent to another: the engine cannot tell them apart.
- Text that the owner pasted counts as the owner's, and so does a prompt that a script posted to the coding tool.

**Age** of a doc is its last commit, or the newest day that the paragraph names.

**Traps**
- A session row's own `time_updated` lags behind its messages. The mark of a chat is its last message and that one's last part.
- `bm25` with a list of rows took 15 s for four common words; so `rank.py` counts by itself.
- `NOT READ` in an answer means that something may be missing. Only `NOTHING FOUND` means that all was searched.
- An engine without a database of its own is read through `sessions()` and `messages()`.
