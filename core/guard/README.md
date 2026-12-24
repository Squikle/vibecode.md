# guard: what no role may do, read from each call before it runs

| File | Job |
|---|---|
| `git-guard.js`, `relpath-guard.js`, `nested-rules.js` | the OpenCode plugins: read a call, ask a module, refuse |
| `git_guard.mjs` | the order of the rules for one shell call; the role table, closed when it cannot be read |
| `git_argv.mjs` | finds each git call and each delete in a shell text; the git sets |
| `main_rule.mjs` | what a role may do by hand to `main` |
| `main_hook.mjs` | the same at the ref: two git hooks, for any command or script |
| `lane.mjs` | whose tree a path lies in: a builder's own lane opens, the main checkout and other lanes stay closed |
| `relpath.mjs`, `nested_rules.mjs` | a relative .NET path; another worktree's `AGENTS.md` |
| `outside.js`, `outside.mjs` | what would leave this machine, a secret shown, a guard's file in the main checkout, the kit's records in `.work/kit/`, a file that says what an agent may do, another role's `kit` command |
| `alarm.js` | tells the owner's chat when the tick has stood still for 15 minutes |
| `first-agent.js` | no guard: a new chat opens on `coordinator`, also where the owner's home names another agent. It says so only once the agent files are in OpenCode's list: earlier, the home's settings win |
| `level.py`, `levels.json` | `kit level`: which review a batch needs, from its files |
| `root.mjs` | the checkout, the first tree, its branch, read without git |

- **Who gets which rule** stands in `../roles/roles.json`, field `agent`: `git_argv` (sets `discard`, `delete`, `hooks`,
  `history`, `push`, `lose`), `delete_guard`, `owner_chat`, `own_lane`, `main_commit`, `main_merge_ff_only`. A project's `.kit/kit.json` adds a
  `deny` to a role, or a role of its own, which gets every rule. Anything else there is refused as in `roles.py`.
- **The owner's own `build` chat** (his yes, 2026-12-22) is the entry `build`: set `lose` refuses only what can lose work (a
  forced or deleting push, `reset --hard`, `restore`, `checkout <path>`, `clean -f`, `stash drop`, a forced or recursive
  delete), `owner_chat` holds it to a chat with no parent. As a child, or with no readable table, `build` gets every rule.
  `main_hook.mjs` does not know who calls: a code merge into `main` needs `VIBECODE_MAIN=1`. In that chat, and nowhere
  else, it passes as the first word of a call that holds only `git merge` and `git commit`.
- **git's hook files:** a call that names their folder passes only when every program in it is a known reader (`READERS` in
  `git_argv.mjs`). No list of writers is whole, so keep it that way round. `main` in any letter case is `main`.
- **A role no table names** (OpenCode's `general`, `plan`, `explore`) gets every rule, and so does an entry
  with no `agent`. The way past: a role of the kit does it; in the kit itself the owner names it in `roles.json`.
- **`roles.json` or `.kit/kit.json` cannot be read, or is refused:** every role gets every rule, and each refusal says so.
- **`outside`** holds for every role; in the owner's own `build` chat only secrets, the guards' files and a worktree over a link stay
  refused. OpenCode reads a changed agent, setting, plugin or command within seconds: no agent writes the first two in any tree, nor the
  others in the main checkout (`RIGHTS`, `RUNS`), nor OpenCode's settings for the whole machine (`MACHINE`). A role's `"deny": [{"shell": "npm ci", "why": "..."}]` is matched on command words.
- **Logins:** the coding tool's own `grep` prints what it finds, so `searched` refuses a known login file or a `.env`, a folder known to hold a login unless
  `include` names files that are none, and an `include` that takes in a `.env` git ignores, spells a login by a pattern (`.cred*`), or has a `[` or a `\`. `places` judges the path as typed,
  as a tool reads it, and each one's real path. The text from `LOGIN_FILE` to `searched` is the same in the older kit's `git-guard.js`: change both.
  Not covered: in a search without `include`, a `.env` or an `auth.json` that git does not ignore, or ignores only with the folder `path` names; an ignored `auth.json` under `include` `*.json`;
  a hard link to a login, a share of the home folder under a name of its own, a private key outside `.ssh`.
- **A new file here** goes into `levels.json` `"fixed"` by name (a test asks for it). A project adds its guards in
  `.kit/kit.json` `"fixed"`. Test names are read in Python and JavaScript; a file in another language counts as a whole.
- **Not covered, accepted:** a script's or an interpreter's own deletes, `robocopy /MIR`, `Move-Item`, `.Delete()` on an
  object, pwsh `-EncodedCommand`, a program packing `.git` whole, `Start-Process` of a shell with a comma list, an alias in a git config file.
- **Trying it by hand:** never load `git-guard.js` in a real checkout on `main` you do not want hooked: it installs
  `main_hook.mjs` there. The tests use scratch repositories in the temp folder.
- **Tests:** `kit selftest guard`. `test_git_argv.py` is most of
  the time: it starts a few real git calls for each command on `main`.
