---
kind: look-up
kit: core
order: 90
answers: What can I set, and what does each setting do?
---
# Settings

**What you can set, and where. `kit docs settings` shows these lines with what each one is in your project; `kit docs settings ship` shows one.**

What holds without a setting is not written here: that command reads it from the code. A test holds that each setting has its line, and each line its setting. A new setting brings its row.

## For the project, in `.kit/kit.json`

The file lies in the project's hidden folder `.vibecode`, which has a git of its own: the project's git never sees it.

| Setting | What it does |
|---|---|
| `name` | what the project is called on your page and in messages; without it the name of its folder |
| `engine` | the coding tool that runs the agents |
| `builders` | how many jobs are built side by side, 1 to 20 |
| `ship` | how finished work leaves this machine: `hand`: you say so each time; `request`: the server alone changes `main`, by merge requests. `auto`, pushed by itself, counts only as your own word (below): a pull can bring this file |
| `stop_at` | from how many percent of your usage limit on nothing new starts, 1 to 100; what runs goes on to its end |
| `pace` | `on`: nothing new starts either while the pacer, a program beside the coding tool, says that the limit goes too fast; `off`: it is not asked |
| `context` | how many tokens the chat of a role may hold, 50,000 to 1,000,000, before it is told to write down what is open and to end |
| `warm` | `on`: the chat of a builder whose job is in review is kept ready while that costs less than to wake it later; `off`: never |
| `notice` | your system tells you when something new waits on you: `on` or `off` |
| `mails` | `noreply`: no push from this folder takes a commit or tag along in whose head a mail address other than a noreply one stands: the author's, committer's or tagger's, in a name too, from the next start of the coding tool on. Not read: a mail in a message or in a file. Not held back at all where git's hooks lie among the project's files, as with husky: [what to do then](guard.md#when-it-goes-wrong). `any`: git sends what is there |
| `vault` | the folder of your page `Now.md`: a path from the project, or a whole one; one on the network (`//host/...`) counts only as your own word |
| `docs_folder` | where the backlog, decisions and specs stand. If `docs/` is a website, name another folder; `.work/docs/` keeps them out of git |
| `docs` | which files count as text: a change of them gets a short review, `kit find` reads them, `kit docs` checks them |
| `links` | files and folders that git does not hold and each lane needs, such as installed packages: a lane gets a link to yours. Each is a path from the project |
| `fixed` | patterns of files where each change gets the full review, whatever else is said |
| `let_in` | what of your own OpenCode may work in this project's chats: a list of names, of a plug-in, a skill or a tool server, or `rules` for your own rule files. Without it none does but vibecode's own add-ons (`/todo`, `/pacer`, `/polish`), so that a project works the same on every machine; a rule file from a web address stays out too, also one that the project's own settings name, until `rules` stands here. A plug-in is named without its version, and one that your settings name by a web address cannot be let in: such an address may hold a key, and git keeps this file; `kit roles gen` says which entry is no name. After a change `kit roles gen`, then say "restart OpenCode" in the chat |
| `keep_out` | which of vibecode's own add-ons do not work in this project's chats: a list of `news`, `now`, `pacer`, `prompt-polish`. `["prompt-polish"]`: what you type here reaches the agents as you typed it, and `/polish` works everywhere else as before. Any other name is refused. After a change `kit roles gen`, then say "restart OpenCode" in the chat |
| `gate` | a test command of your own that runs instead of the kit's gate |
| `models` | the models the roles run on: another name of one, its price, or a new one with its `rank` |
| `roles` | roles of your own, and what you change in the kit's: the next table |

## For one role, under `roles` in `.kit/kit.json`

After a change run `kit roles gen`, for the agent files are made from it.

| Setting | What it does |
|---|---|
| `roles.<role>.model` | the model it runs on, by its name under `models`; for a role of the kit no stronger one than the kit's |
| `roles.<role>.effort` | how long it thinks before it acts: a word that its model knows, such as `low` or `high` |
| `roles.<role>.color` | the colour of its name in the chat, as `#rrggbb` |
| `roles.<role>.deny` | what it may not do, on top of the kit's: a tool, or a command with the reason |
| `roles.<role>.may_spawn` | which roles that only read it may ask, on top of the kit's |
| `roles.<role>.kinds` | another model or effort for one kind of its work; `kit owner role <role> --kind <word>` writes it, from your words |
| `roles.<role>.his` | the day you chose its model or effort; `kit owner role` writes it, and with it a model may be stronger than the kit's |

## Files in `.kit/`

| File | What it does |
|---|---|
| `.kit/kit.json` | the settings of the two tables above; without it each has what the kit brings |
| `.kit/ci.json` | your tests: which commands run, for which files, how long; without it nothing can be tested or merged |
| `.kit/known-reds.json` | tests that are red already, each with its reason, so that they stop no merge |
| `.kit/blind-ok.json` | tests that run on no machine, each with the reason why that is fine |
| `.kit/docs.json` | how big a doc may grow, and what a role may read at its start; without it `kit docs check` judges links, tables and the code map only |
| `.kit/app.json` | how your app starts, whether it restarts after a merge, and how a second copy of it starts for a walk or a preview; without it the kit leaves your app alone |
| `.kit/looks.json` | how `kit pictures` gets to the states of your pages; without it every page has the usual ones, such as rest and hover |
| `.kit/worth.json` | from when on a role is worth its cost, in place of the kit's own lines |

Beside them: `.kit/profile.py`, your own steps before and after a merge, and `.kit/briefs/`, the texts of your own roles.

## Yours alone

Set in `kit menu`, or by an agent that quotes your words. They stand on this machine only, and above the same setting of the project.

| Setting | What it does |
|---|---|
| `kit owner set builders` | how many jobs are built side by side, 1 to 20 |
| `kit owner set ship` | how finished work leaves this machine: `hand`, `auto` (pushed by itself) or `request`, as above |
| `kit owner set stop_at` | from how many percent of your usage limit on nothing new starts, 1 to 100 |
| `kit owner set pace` | `on` or `off`: whether the pacer may hold up what is new, as above |
| `kit owner set context` | how many tokens the chat of a role may hold, 50,000 to 1,000,000 |
| `kit owner set warm` | `on` or `off`: whether a builder in review is kept ready, as above |
| `kit owner set vault` | the folder of your page `Now.md` |
| `kit owner set top_model` | the strongest model that may be used: no chat is started with a stronger one; not set: no limit |
| `kit owner set send` | `yes`: the coordinator may push tested work to a branch of its own and open the merge request; not set: `no` |
| `kit owner set backup` | the copy of your plans, lessons and records. Not set or `yes`: only on this computer, in `~/.vibecode-notes/`, which helps when the project's folder is lost and not when the disk breaks. `https://github.com/<name>/<private repository>`, or a bare repository in a folder of another disk: there too; a password with no name before it is not recognised and goes along. `no`: no copy from then on; one that is there stays until you delete it |
| `kit owner set notice` | your system tells you when something new waits on you: `on` or `off`; not set: `on` |
