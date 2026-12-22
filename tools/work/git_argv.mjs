// git_argv: which git calls a guarded role may not run, read from the words git receives, not from the command's text.
// A glob deny (roles.json `git_deny`) misses `git.exe`, `git -c k=v`, `git  x` (two spaces), `-nm`, `--no-verif` and
// `checkout <path>` (kit-trial-fixes review, round 1). This finds every git call in a shell command: behind `;`, `&&`,
// `|` or `&`, in `( )` and `$( )`, in a quoted string an interpreter runs (`bash -c '...'`), spelled `git.exe`, a full
// path or `git-<command>`; it drops the escapes pwsh, cmd and bash take (`` ` ``, `^`, `\` + newline) and redirections.
// `refusal(command, sets)`: "" or why. Sets: `discard` (uncommitted work), `delete` (files), `hooks` (the pre-commit),
// `history` (commits, branches). Pure, no I/O: `.opencode/plugins/git-guard.js` calls it per role (roles.json
// `agent.git_argv`). Not read (no rule can): an alias from a config file, a script run from a file, `Start-Process`,
// pwsh `-EncodedCommand`, another program's own git call (`python -c "subprocess.run(['git', ...])"`).

const SEP = { sep: true }
const SPACE = " \t\r"
const BREAK = ";|&\n"

// git's own commands: any other name is an alias or a plugin, so what runs cannot be read
const KNOWN = new Set(("add am annotate apply archive bisect blame branch bundle cat-file check-attr check-ignore " +
  "check-ref-format checkout checkout-index cherry cherry-pick clean clone commit commit-graph commit-tree config " +
  "count-objects describe diff diff-files diff-index diff-tree difftool fetch filter-branch for-each-ref " +
  "format-patch fsck gc grep hash-object help init log ls-files ls-remote ls-tree maintenance merge merge-base " +
  "merge-file merge-tree mv name-rev notes pull push range-diff read-tree rebase reflog remote repack replace rerere " +
  "reset restore rev-list rev-parse revert rm shortlog show show-branch show-ref sparse-checkout stash status " +
  "submodule switch symbolic-ref tag update-index update-ref var verify-commit verify-tag version whatchanged " +
  "worktree write-tree").split(" "))
const GLOBAL_VALUE = new Set(["-C", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--attr-source"])
const GLOBAL_FLAG = new Set(["-p", "--paginate", "-P", "--no-pager", "--bare", "--no-replace-objects", "--no-lazy-fetch",
  "--no-optional-locks", "--no-advice", "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs",
  "--icase-pathspecs", "-v", "--version", "-h", "--help", "--html-path", "--man-path", "--info-path"])
// `-c <key>=`: these only; any other key can run a program (`core.pager`, `diff.external`) or skip a hook (`core.hooksPath`)
const CONFIG_OK = /^(color\..*|advice\..*|core\.quotepath|core\.autocrlf|core\.safecrlf|user\.name|user\.email|init\.defaultbranch|merge\.conflictstyle|log\.date)$/
// the subcommands whose values decide what they touch: a variable or a `( )` there cannot be read
const RISKY = new Set(["am", "apply", "branch", "checkout", "checkout-index", "cherry-pick", "clean", "commit", "config",
  "merge", "pull", "push", "read-tree", "rebase", "reflog", "reset", "restore", "revert", "rm", "stash", "submodule",
  "switch", "symbolic-ref", "update-ref", "worktree"])
// short options that take a value (the rest of the cluster or the next word), then those whose value is only attached
const SHORT = { commit: ["mFCct", "Su"], am: ["", "SCp"], checkout: ["bB", ""], switch: ["cC", ""], branch: ["u", ""],
  apply: ["", "pC"], merge: ["msX", "S"], pull: ["sX", "S"], tag: ["mFu", ""], revert: ["m", "S"], "cherry-pick": ["mX", "S"] }
// a hook path set on the call, or a config file git reads instead (GIT_CONFIG_GLOBAL, _SYSTEM, a moved HOME: its
// `.gitconfig`, XDG_CONFIG_HOME: its `git/config`; Git for Windows falls back to HOMEDRIVE+HOMEPATH, then USERPROFILE)
const HOME_ENV = "(XDG_CONFIG_HOME|HOME|USERPROFILE|HOMEDRIVE|HOMEPATH)"
// (`HOME=`, `HOME+=`, `$env:HOME =`, `Env:HOME`, `{'HOME': }`, `environ['HOME'] =`, `("HOME", `; a read such as `$env:HOME` passes)
const HOOK_TEXT = new RegExp("hookspath|core\\.hooks|GIT_CONFIG|\\.git[\\\\/]+hooks|" +
  "(precommit\\.py|main_hook\\.mjs)[\"']?\\s+remove|" +
  `\\b${HOME_ENV}(['"]\\]?\\s*[=,:]|}?\\s*\\+?[=,])|(^|[^\${\\w])env:${HOME_ENV}\\b`, "i")

// a program that only prints (before: `grep -rn hooksPath docs` and `echo .git/hooks` were refused); git's reads
const READERS = /^(grep|egrep|fgrep|rg|echo|printf|cat|head|tail|ls|dir|wc|type|select-string|sls|get-content|gc|write-output|write-host)$/
const GIT_READS = new Set(["log", "show", "diff", "status", "grep", "ls-files", "ls-tree", "blame", "rev-parse", "cat-file"])
const SINK = /^(\/dev\/null|\$null|nul|&\d)$/i  // a redirect that writes no file
// a flag that makes a read write a file or run a program: git's `--output`, `--ext-diff`, `--textconv`, grep's
// `--open-files-in-pager`, each by any prefix git takes (`--out`, `--open`), a short cluster holding `o` or `O`
// (`-nO<cmd>`); rg's `--pre`
const GIT_WRITES = ["output", "open-files-in-pager", "ext-diff", "textconv"]
const gitWrites = (w) => /^-[^-]*[oO]/.test(w) || (w.startsWith("--") && w.length > 3
  && GIT_WRITES.some((f) => f.startsWith(w.slice(2).split("=")[0])))
const READ_RUNS = /^--pre(=|$)/
// `HOME=/tmp/cat git ...`, `HOME+=...`, `$env:HOME=...`: a variable set, not the program the name ends in
const ASSIGN = /=|^\$env:/i

function readsOnly(text) {  // each call a reader of literal words: no `( )`, `$( )` or backtick, no redirect but to a sink
  if (text.includes("`")) return false
  for (const m of text.matchAll(/>+\s*(&\d|[^\s;&|]*)/g)) if (!SINK.test(m[1].replace(/^["']|["']$/g, ""))) return false
  let seg = []
  const reader = () => {
    if (!seg.length) return true
    if (ASSIGN.test(flat(seg[0].v))) return false
    if (READERS.test(base(flat(seg[0].v)))) return !seg.some((w) => READ_RUNS.test(flat(w.v)))
    if (gitName(seg[0].v) !== "") return false
    let k = 1
    for (; seg[k] && flat(seg[k].v).startsWith("-"); k++) {  // git's global options: no `-c`, no `--exec-path`
      const name = flat(seg[k].v).split("=")[0]
      if (!GLOBAL_FLAG.has(name) && !GLOBAL_VALUE.has(name)) return false
      if (GLOBAL_VALUE.has(name) && !seg[k].v.includes("=")) k++
    }
    return GIT_READS.has(flat(seg[k]?.v ?? "").toLowerCase()) && !seg.slice(k + 1).some((w) => gitWrites(flat(w.v)))
  }
  for (const w of words(text)[0]) {
    if (w === SEP) { if (!reader()) return false; seg = []; continue }
    if (w.inner || w.sub || w.here) return false
    seg.push(w)
  }
  return reader()
}

export function hooksOff(text) {  // "" unless `text` can turn git's hooks off (the pre-commit hook, main_hook.mjs's)
  return HOOK_TEXT.test(String(text ?? "")) && !readsOnly(String(text)) ? "git-guard: git's hooks stay on: no hooksPath, no GIT_CONFIG* " +
    "variable, no HOME, USERPROFILE, HOMEDRIVE, HOMEPATH or XDG_CONFIG_HOME set, no edit under .git/hooks, no " +
    "`precommit.py remove` or `main_hook.mjs remove`" : ""
}

export function words(text, at = 0, close = "") {
  // [words, end]: each word {v, q (quoted), vars (a `$x` or `( )` it holds), sub (a `$(` inside double quotes),
  // inner (the words of each `( )`), here (a heredoc's body)}; SEP between commands
  const out = []
  let cur = null, skip = false, i = at
  const word = () => (cur ??= { v: "", q: false, vars: false })
  const push = () => {  // a redirect's target is no word of git's, but a `( )` or `$( )` in it runs: it stays
    if (cur && (!skip || cur.inner || cur.sub)) out.push(cur)
    if (cur) skip = false
    cur = null
  }
  while (i < text.length) {
    const c = text[i], n = text[i + 1] ?? ""
    if ((c === "\\" || c === "`") && (n === "\n" || (n === "\r" && text[i + 2] === "\n"))) {  // a line continued
      i += n === "\r" ? 3 : 2
      continue
    }
    if (c === "#" && !cur) {  // a comment: to the end of the line
      while (i < text.length && text[i] !== "\n") i++
      continue
    }
    if (c === "<" && n === "#") {  // pwsh's block comment
      const j = text.indexOf("#>", i + 2)
      i = j < 0 ? text.length : j + 2
      continue
    }
    if (c === "@" && !cur && (n === "'" || n === '"')) {  // pwsh's here-string, literal or expanding
      const j = text.indexOf("\n" + n + "@", i + 2)
      const body = text.slice(i + 2, j < 0 ? text.length : j).replace(/^\r?\n/, "")
      out.push({ v: body, q: true, vars: false, sub: n === '"' && body.includes("$(") })
      i = j < 0 ? text.length : j + 3
      continue
    }
    if (c === "<" && n === "<" && text[i + 2] !== "<") {  // a heredoc: its body is one quoted word
      push()
      const m = /^<<-?\s*(['"]?)([\w.-]+)\1[^\n]*\n/.exec(text.slice(i))
      if (!m) { i += 2; continue }
      const start = i + m[0].length, end = new RegExp(`^\\s*${m[2]}\\s*$`, "m").exec(text.slice(start))
      const body = text.slice(start, end ? start + end.index : text.length)
      out.push({ v: body, q: true, vars: false, here: true, sub: !m[1] && body.includes("$(") })
      i = end ? start + end.index + end[0].length : text.length
      continue
    }
    if (c === ">" || c === "<" || (c === "&" && n === ">")) {  // a redirection and its target are not git's words
      if (cur && /^[\d*]*$/.test(cur.v) && !cur.q) cur = null
      push()
      while (/[<>&]/.test(text[i] ?? "")) i++
      if (/[\d-]/.test(text[i] ?? "") && /&$/.test(text.slice(0, i))) { while (/[\d-]/.test(text[i] ?? "")) i++; continue }
      skip = true
      while (SPACE.includes(text[i] ?? "x")) i++
      continue
    }
    if (c === "'") {
      const j = text.indexOf("'", i + 1)
      word().q = true
      cur.v += text.slice(i + 1, j < 0 ? text.length : j)
      i = j < 0 ? text.length : j + 1
      continue
    }
    if (c === '"') {
      word().q = true
      let j = i + 1
      for (; j < text.length && text[j] !== '"'; j++) {
        if ((text[j] === "\\" || text[j] === "`") && text[j + 1] === '"') j++
        else if (text[j] === "`") continue  // pwsh's escape inside double quotes
        if (text[j] === "$" && /[\w{(]/.test(text[j + 1] ?? "")) cur.vars = true
        if (text[j] === "$" && text[j + 1] === "(") cur.sub = true
        cur.v += text[j]
      }
      i = j + 1
      continue
    }
    if (c === "(") {  // `( )`, `$( )`, `@( )`: its own words; the word holding it cannot be read
      const [inner, end] = words(text, i + 1, ")")
      word().vars = true
      ;(cur.inner ??= []).push(inner)
      cur.v += "( )"
      i = end
      continue
    }
    if (c === ")" && close === ")") {
      push()
      return [out, i + 1]
    }
    if (SPACE.includes(c) || c === "{" || c === "}" || c === ")") { push(); i++; continue }
    if (BREAK.includes(c)) { push(); out.push(SEP); i++; continue }
    if (c === "`" || c === "^") { i++; continue }  // pwsh's and cmd's escape: `check`out` runs checkout
    if (c === "$" && n === "{") {  // `${d}`, `${env:X}`: one variable, its braces no word break
      const j = text.indexOf("}", i)
      word().vars = true
      cur.v += text.slice(i, j < 0 ? text.length : j + 1)
      i = j < 0 ? text.length : j + 1
      continue
    }
    if ((c === "$" && /[\w{]/.test(n)) || (c === "@" && !cur && /[A-Za-z_]/.test(n))) word().vars = true
    word().v += c
    i++
  }
  push()
  return [out, i]
}

const flat = (v) => String(v).replace(/\\/g, "")  // bash's `g\it` is `git`; a Windows path is read before this

const base = (v) => String(v).split(/[\\/]/).pop().toLowerCase().replace(/\.(exe|cmd|bat|com)$/, "")
const SHELLS = /^((ba|z|da|k)?sh|pwsh|powershell|cmd)$/  // a heredoc to one of these runs

function gitName(v) {  // "" for git itself, the command for `git-<command>`, null for any other program
  const b = base(v)
  if (b === "git" || flat(v).toLowerCase() === "git") return ""
  return b.startsWith("git-") && KNOWN.has(b.slice(4)) ? b.slice(4) : null
}

const isMsg = (w) => !!w && w !== SEP && (/^-[A-Za-z]*[mF]$/.test(flat(w.v)) || /^--(me|fi)/.test(flat(w.v)))

// git under another name (kit-trial-fixes review, round 2): a word that runs the next one, a command that names a value
const RUNNER = new Set([".", "call", "exec", "command", "builtin", "env", "nohup", "time", "sudo", "start"])
const SETTER = /^(set|setx|export|declare|typeset|local|readonly|alias|doskey|set-alias|sal|new-alias|nal|set-variable|sv|new-variable|nv|set-item|si|new-item|ni)$/
const namesGit = (v) => gitName(v) !== null || gitName(String(v).trim().split(/\s+/)[0]) !== null
const isVar = (w) => w.vars || /%[^%\s]+%|![\w]+!/.test(w.v)  // pwsh's and bash's `$g`, a `( )`, cmd's `%g%`
const GIVEN = "git given a new name (a variable, an alias): write `git` out where it runs"

function program(seg) {
  // [the words from the program word on, why]: runners and assignments before it dropped; why when git is held
  // as a value (`$g='git'`, `g=git`, `Set-Alias g git`, `set g=git`) or the program is a variable or a `( )`
  let s = seg
  for (;;) {
    const w = s[0]
    if (!w) return [s, ""]
    const pw = /^\$[\w:{}]+\s*[-+*/]?=/.exec(w.v)  // pwsh's `$g=<value>` in one word
    const sep = /^\$[\w:{}]+$/.test(w.v) && s[1] && /^[-+*/]?=/.exec(s[1].v)  // `$g = <value>`
    if (pw || sep) {
      const rest = sep ? s[1].v.slice(sep[0].length) : w.v.slice(pw[0].length)
      const head = sep ? (rest ? { ...s[1], v: rest } : s[2]) : { ...w, v: rest, vars: /\$[\w{]|\( \)/.test(rest) }
      if (!head) return [[], ""]
      if (head.q) return [[], namesGit(head.v) ? GIVEN : ""]  // a string: a value
      if (head.vars) return [[], ""]  // an expression: its `( )` calls are read on their own
      s = [head, ...s.slice(sep ? (rest ? 2 : 3) : 1)]  // `$h = git rev-parse HEAD` runs git
      continue
    }
    const v = flat(w.v)
    const bash = /^[A-Za-z_]\w*\+?=/.exec(v)  // bash's `g=git` or `X=1 git ...`
    if (bash) {
      if (namesGit(v.slice(bash[0].length))) return [[], GIVEN]
      s = s.slice(1)
      continue
    }
    if (!w.q && RUNNER.has(v.toLowerCase())) { s = s.slice(1); continue }
    break
  }
  const name = flat(s[0].v).toLowerCase()
  if (SETTER.test(name)) {
    const given = s.slice(1).some((w) => namesGit(w.v.includes("=") ? w.v.slice(w.v.indexOf("=") + 1) : w.v))
    return [s, given ? GIVEN : ""]
  }
  const n = s[1] ? flat(s[1].v) : ""
  const gitNext = KNOWN.has(n.toLowerCase()) || n === "-c" || GLOBAL_VALUE.has(n.split("=")[0]) || GLOBAL_FLAG.has(n)
  if (isVar(s[0]) && s[1] && (gitNext || isVar(s[1]))) return [s, GIVEN]
  return [s, ""]
}

export function calls(text, depth = 0, ws = words(text)[0], others = []) {
  // every git call in the command: [first word after git, ...] (a `git-<command>` gives its command first);
  // a call git runs under another name is an empty one with `why`; any other program's call goes into `others`,
  // with `at` (how many git calls came before it, in the order the result lists them) and `depth`
  const out = []
  let seg = []
  const flush = () => {
    const [s, why] = program(seg)
    if (why) { out.push(Object.assign([], { why })); others.git = (others.git ?? 0) + 1 }
    seg = s
    const k = seg.findIndex((w) => gitName(w.v) !== null)
    if (k < 0 && seg.length) others.push(Object.assign(seg, { at: others.git ?? 0, depth }))
    if (k >= 0) {
      const dashed = gitName(seg[k].v)
      out.push([...(dashed ? [{ v: dashed }] : []), ...seg.slice(k + 1)])
      others.git = (others.git ?? 0) + 1
    }
    seg = []
  }
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i]
    if (w === SEP) { flush(); continue }
    for (const inner of w.inner ?? []) out.push(...calls("", depth + 1, inner, others))
    const data = w.here ? !SHELLS.test(base(seg[0]?.v ?? "")) : isMsg(ws[i - 1])  // a message, a heredoc to git or cat
    if (depth < 4 && w.q && (w.sub || (/\s/.test(w.v) && !data)))
      out.push(...calls(w.v, depth + 1, undefined, others))
    seg.push(w)
  }
  flush()
  return out
}

function shape(sub, args) {
  // {short, long, pos, dd}: short flags as typed in any cluster, long names (before `=`), positionals, a `--`
  const [valued, attached] = SHORT[sub] ?? ["", ""]
  const s = { short: new Set(), long: [], pos: [], dd: false }
  for (let i = 0; i < args.length; i++) {
    const a = args[i]
    if (s.dd) { s.pos.push(a); continue }
    if (a === "--") { s.dd = true; continue }
    if (a.startsWith("--")) { s.long.push(a.split("=")[0]); continue }
    if (!a.startsWith("-") || a === "-") { s.pos.push(a); continue }
    for (let k = 1; k < a.length; k++) {
      s.short.add(a[k])
      if (attached.includes(a[k])) break
      if (valued.includes(a[k])) { if (k === a.length - 1) i++; break }
    }
  }
  return s
}

// a long option as git reads it: any unique prefix (`--no-verif`), so a typed prefix of `name`, at least `min` long
const has = (s, name, min = 3) => s.long.some((l) => l.length >= min && name.startsWith(l))
const anyShort = (s, chars) => [...chars].some((c) => s.short.has(c))

const RULES = {
  discard(sub, s) {
    if (sub === "clean") return "`clean` deletes untracked files"
    if (sub === "restore") return "`restore` discards uncommitted work"
    if (["read-tree", "checkout-index", "update-ref", "filter-branch", "replace"].includes(sub)) return `\`${sub}\` overwrites files or refs`
    if (sub === "checkout") {
      if (s.dd) return "`checkout -- <path>` discards a file's uncommitted work"
      if (anyShort(s, "fpBm") || ["--force", "--patch", "--ours", "--theirs", "--merge", "--conflict", "--overlay",
        "--no-overlay", "--pathspec-from-file"].some((n) => has(s, n))) return "this `checkout` overwrites uncommitted work"
      if ((s.short.has("b") || has(s, "--detach") || has(s, "--orphan")) && s.pos.length <= 1) return ""
      if (s.pos.length === 1 && ["main", "master", "-"].includes(s.pos[0])) return ""
      return "`checkout <name>` discards a file's work when <name> is a path: use `git switch <branch>` or `checkout -b`"
    }
    if (sub === "switch" && (anyShort(s, "fC") || ["--force", "--discard-changes", "--force-create"].some((n) => has(s, n))))
      return "`switch -f`, `--discard-changes` or `-C` drops uncommitted work or a branch's commits"
    if (sub === "reset" && ["--hard", "--merge", "--keep"].some((n) => has(s, n))) return "`reset --hard`, `--merge` or `--keep` overwrites files"
    if (sub === "stash" && !["list", "show"].includes(s.pos[0])) return "`stash` takes work out of the tree (the stash is shared with every worktree)"
    if (sub === "apply" && (s.short.has("R") || has(s, "--reverse", 5))) return "`apply -R` reverts uncommitted work"
    if (sub === "worktree" && s.pos[0] === "remove" && (s.short.has("f") || has(s, "--force"))) return "`worktree remove --force` deletes a dirty tree"
    if (sub === "branch" && (anyShort(s, "DfMC") || has(s, "--force"))) return "`branch -f`, `-D`, `-M` or `-C` moves or drops a branch's commits"
    if (sub === "symbolic-ref" && (s.pos.length > 1 || s.short.has("d") || has(s, "--delete"))) return "`symbolic-ref` rewrites a ref"
    if (sub === "reflog" && ["expire", "delete"].includes(s.pos[0])) return "`reflog expire` drops the way back"
    if (sub === "submodule" && (["foreach", "deinit"].includes(s.pos[0]) || s.short.has("f") || has(s, "--force"))) return "this `submodule` call runs a command or discards work"
    return ""
  },
  delete(sub) {
    return sub === "rm" ? "`rm` deletes a tracked file" : ""
  },
  hooks(sub, s) {
    if (["commit", "am"].includes(sub) && s.short.has("n")) return `\`${sub} -n\` skips the pre-commit hook`
    if (["commit", "am", "merge", "pull", "push", "cherry-pick", "revert", "rebase"].includes(sub) && has(s, "--no-verify", 6))
      return "`--no-verify` (or a prefix of it) skips the pre-commit hook"
    return ""
  },
  push(sub, s, args, opts) {  // the coordinator's: nothing outward but a push its `outward_allow` names (kitSets), and
    // only in the project's own repository: no `-C`, `--git-dir`, `--work-tree`, `cd` or other `workdir` (`moved`);
    // a `git -C <dir> push` entry: only in a folder under `<dir>` (pushedAt)
    if (sub !== "push" || (!opts?.moved && (opts?.pushAllow ?? []).some((p) => p.every((w, k) => args[k] === w)))) return ""
    if (pushedAt(s, opts)) return ""
    return "`push` publishes: the owner runs it; on their ask print the exact command (`roles.json` `outward_allow`: this project's own sends)"
  },
  history(sub, s) {
    if (["push", "rebase", "reset", "filter-branch", "replace", "update-ref"].includes(sub)) return `\`${sub}\` rewrites or publishes history`
    if (sub === "commit" && has(s, "--amend", 4)) return "`commit --amend` rewrites a commit"
    if (sub === "worktree" && s.pos[0] === "remove") return "`worktree remove` removes a tree"
    return ""
  },
}

function configWrites(s) {  // `git config` that changes a value: an alias or a hook path set there hides what runs
  const verb = s.pos[0]
  if (["set", "unset", "edit", "rename-section", "remove-section", "replace-all"].includes(verb)) return true
  if (["get", "list"].includes(verb)) return false
  return s.short.has("e") || ["--unset", "--unset-all", "--add", "--replace-all", "--edit", "--rename-section",
    "--remove-section"].some((n) => has(s, n, 4)) || s.pos.length > 1
}

// the sets a role gets from the kit's code whatever its `roles.json` says: an upgrade keeps a project's registry
// (as `coord_denies.py`'s denies); `push` lets a `git push <words>` of the role's `outward_allow` run
const KIT_SETS = { coordinator: ["push"] }

export function kitSets(reg) {
  // {role: {sets, pushAllow}}: each role's `agent.git_argv` and the kit's sets; `pushAllow`: the args a push may start with
  const roles = reg?.roles ?? {}
  const out = {}
  for (const name of new Set([...Object.keys(roles).filter((n) => roles[n]?.agent?.git_argv), ...Object.keys(KIT_SETS)])) {
    const agent = roles[name]?.agent ?? {}
    const allow = (agent.outward_allow ?? []).map((a) => String(a).trim().split(/\s+/))
    const pushAllow = allow.filter((w) => w[0] === "git" && w[1] === "push").map((w) => w.slice(2))
    const pushAt = allow  // its remote named: else the remote would be read as a branch; six words ending in `main`: it
      // may push that repository's `main` (an outside docs repository the project publishes to)
      .filter((w) => w.length >= 5 && w[0] === "git" && w[1] === "-C" && w[2]?.startsWith("/") && w[3] === "push")
      .map((w) => (w.length === 6 && w[5] === "main" ? { dir: w[2], pos: [w[4]], main: true } : { dir: w[2], pos: w.slice(4) }))
    out[name] = { sets: [...new Set([...(agent.git_argv ?? []), ...(KIT_SETS[name] ?? [])])], pushAllow, pushAt }
  }
  return out
}

// `pushAt` (kitSets): a `git -C <dir> push <remote>` entry of `outward_allow`, a second repository's worktrees. Its
// push runs with one `-C`, a literal absolute path that `<dir>` matches (its `*`: one folder name), no other move
// (`opts.at` is null after a `workdir`, `cd`, `pushd`, `popd` or `GIT_DIR`, or with a `\` in the call, which bash
// drops and pwsh keeps as a folder: M2 review 3, finding 1), only `-u`/`--set-upstream`, and plain branches after the
// remote, the entry's own words read as refspecs too (review 3, finding 2), alone or as `src:dst` of two: never
// `main`, `master`, `HEAD`, a `refs/` name or one git reads as a ref's own path (`heads/main` is `refs/heads/main`),
// one led by a remote's name, a force, a delete, `+`, `:dst` or `--`. An entry ending in `main` (`main: true`) adds
// `main` and `<branch>:main`, still with no force, and never in a tree of this repository (`opts.own`, git-guard.js).
const SEGMENT = "[A-Za-z0-9][\\w.-]*"
const BRANCH = /^[A-Za-z0-9][\w-]*(\.[\w-]+)*(\/[A-Za-z0-9][\w-]*(\.[\w-]+)*)*$/
const NOT_PUSHED = new Set(["head", "main", "master", "refs", "heads", "tags", "remotes", "notes", "origin"])

function pushedAt(s, opts) {
  const at = opts?.at ?? []
  if (at.length !== 1 || s.dd || [...s.short].some((c) => c !== "u") || s.long.some((l) => l !== "--set-upstream"))
    return false
  return (opts?.pushAt ?? []).some(({ dir, pos, main }) => {
    const glob = new RegExp(`^${dir.split("*").map((x) => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(SEGMENT)}/?$`)
    const specs = s.pos.slice(1)
    const first = (b) => b.split("/")[0].toLowerCase()
    const plain = (b) => BRANCH.test(b) && !NOT_PUSHED.has(first(b)) && first(b) !== pos[0].toLowerCase()
    const spec = (b) => {
      const [src, dst, ...more] = b.split(":")
      if (dst === undefined) return plain(src) || (!!main && src === "main")
      return !more.length && plain(src) && (plain(dst) || (!!main && dst === "main"))
    }
    return pos.length > 0 && glob.test(at[0]) && pos.every((w, k) => s.pos[k] === w) && s.pos.length > pos.length
      && specs.every(spec) && !(main && opts?.own?.(at[0]))
  })
}

export function mainPushAllowed(m, pushAt, own) {
  // a push `commits()` lists in `moves` that an `outward_allow` entry ending in `main` names: `mainRefusal`
  // (git-guard.js) lets it into that repository's `main`; `refusal` still reads the whole call
  return m?.sub === "push" && !!m.at && pushedAt(m, { at: m.at, pushAt: (pushAt ?? []).filter((p) => p.main), own })
}

function check(argv, sets, opts) {  // why this one call is refused, or ""
  if (argv.why) return argv.why
  const raw = argv.map((w) => flat(w.v))
  let i = 0
  let moved = Boolean(opts?.moved)
  // each `-C` value, for a `pushAt` entry; null: the call runs elsewhere anyway, or a `\` the two shells read apart
  let at = opts?.moved || argv.some((w) => String(w.v).includes("\\")) ? null : []
  for (; i < raw.length && raw[i].startsWith("-"); i++) {
    const [name, ...rest] = raw[i].split("=")
    const value = rest.length ? rest.join("=") : null
    if (name === "-c" || name === "--config-env") {
      const key = (value ?? raw[++i] ?? "").split("=")[0].toLowerCase()
      if (!CONFIG_OK.test(key)) return `\`git -c ${key}\`: a config set on the call can run a program or skip a hook`
    } else if (GLOBAL_VALUE.has(name)) {
      if (name === "-C") at?.push((value === null ? argv[i + 1]?.vars : argv[i].vars) ? "" : (value ?? raw[i + 1] ?? ""))
      moved ||= ["-C", "--git-dir", "--work-tree"].includes(name)
      if (name === "--git-dir" || name === "--work-tree") at = null  // as the shell unquotes it (`--'git-dir'`)
      if (value === null) i++
    } else if (name === "--exec-path" || name === "--list-cmds") {
      if (value !== null) return `\`git ${name}=\` runs git from another folder`
    } else if (!GLOBAL_FLAG.has(name)) return `\`git ${raw[i]}\`: an option before the command this check cannot read`
  }
  if (i >= raw.length) return ""
  const sub = raw[i].toLowerCase()  // Windows finds `git-CHECKOUT.exe` too
  if (argv[i].vars) return "the git command is a variable: write it out"
  if (!KNOWN.has(sub)) return `\`git ${raw[i]}\` is not a git command (an alias hides what runs): write the command out`
  if (RISKY.has(sub) && argv.slice(i + 1).some((w, k) => w.vars && !isMsg(argv[i + k]) && !/^--(me|fi)/.test(flat(w.v))))
    return `\`git ${sub}\` with a variable or a \`( )\`: write the value out, this check cannot read it`
  const s = shape(sub, raw.slice(i + 1))
  if (sub === "config" && configWrites(s)) return "`git config` that writes: an alias or a hook path set there hides what runs"
  // round 7: a remote retargeted at a clone of a lane, then `git pull --ff-only`, fast-forwarded `main` to the lane
  if (sub === "remote" && ["add", "set-url", "rename", "set-branches"].includes(s.pos[0]))
    return `\`git remote ${s.pos[0]}\` writes a remote: one aimed at a lane's copy fast-forwards \`main\` to it`
  for (const set of sets) {
    const why = RULES[set]?.(sub, s, raw.slice(i + 1), { ...opts, moved, at })
    if (why) return why
  }
  return ""
}

// Deletes (roles.json `agent.delete_guard`): a builder removed its probe files and an uncommitted new file under `src/`
// (kit-trial-final split-2-b, 2026-12-17). A delete program passes only when each path it names is under `.work/` or
// the OS temp folder; a tracked file goes with `git rm`. Not read: `find -delete`, an interpreter's own delete.
const DELETERS = /^(rm|rmdir|rd|del|erase|remove-item|ri|unlink|shred)$/
// `.work/<x>` (relative, or inside an absolute path: a lane's `<main tree>/.work/<id>/`), the temp folder by its
// variable, `/tmp/`, or an absolute path through a `temp`/`tmp` folder; not `.work` whole, not a relative `src/temp/`
const SCRATCH = new RegExp("^((\\.[\\\\/])?\\.work[\\\\/]+[^\\\\/]|/tmp[\\\\/]" +
  "|(\\$env:(temp|tmp)|%(temp|tmp)%|\\$\\{?(tmpdir|temp|tmp)\\}?)([\\\\/]|$))" +
  "|^([a-z]:)?[\\\\/].*[\\\\/](\\.work[\\\\/]+[^\\\\/]|(temp|tmp)[\\\\/])", "i")
// a word that runs the next one on its own words or on piped paths: `bash -c rm x`, `xargs rm`, `% { ri $_ }`
const WRAPS = /^(xargs|%|foreach|foreach-object)$/

// a pwsh parameter whose value is no path (`-ErrorAction SilentlyContinue`); a pwsh drive that is no file (`Env:X`)
const VALUE_PARAM = new RegExp(`^-(${["erroraction", "ea", "warningaction", "wa", "informationaction", "ia",
  "errorvariable", "ev", "outvariable", "ov", "filter", "include", "exclude", "stream"].join("|")})$`, "i")
const NOT_FILES = /^(env|variable|function|alias):/i
const HERE = /^(\(get-location\)\.path|\(pwd\)\.path|\$pwd(\.path)?|\.)$/i

function assigned(text) {  // {name: value} for `$x = "lit"`, `$env:X = ...`, `$x = Join-Path <a> <b>` in one call
  const unq = (s) => s.trim().replace(/^(["'])(.*)\1$/, "$2")
  const got = {}
  for (const [, name, raw] of String(text).matchAll(/\$((?:env:)?\w+)\s*=\s*([^;\n|]+)/gi)) {
    const j = /^join-path\s+(\S+)\s+(\S+)\s*$/i.exec(raw.trim())
    const at = (s) => got[s.slice(1).toLowerCase()] ?? s
    got[name.toLowerCase()] = j ? (HERE.test(at(j[1])) ? unq(j[2]) : `${unq(at(j[1]))}/${unq(j[2])}`) : unq(raw)
  }
  // bash's `d=<literal>` alone in its call, read only when set once and before its first use
  const set = {}
  for (const m of String(text).matchAll(/(?:^|[;&|\n])\s*([A-Za-z_]\w*)=("[^"$`]*"|'[^']*'|[^\s;&|$`()'"]*)\s*(?=[;&|\n]|$)/g)) {
    const name = m[1].toLowerCase()
    set[name] = !(name in set) ? { v: unq(m[2]), at: m.index } : set[name].v === unq(m[2]) ? set[name] : { v: null }
  }
  for (const [name, { v, at }] of Object.entries(set)) {
    const use = String(text).search(new RegExp(`\\$\\{?${name}\\b`, "i"))
    if (v !== null && !(name in got) && (use < 0 || use > at)) got[name] = v
  }
  return got
}

function deletes(text, depth = 0, ws = words(text)[0]) {  // [path words] of each delete call, as `calls` walks
  const out = []
  let seg = []
  const flush = () => {
    let [s] = program(seg)
    for (let k = 0; k < 4 && s[0] && !s[0].q && (SHELLS.test(base(flat(s[0].v))) || WRAPS.test(base(flat(s[0].v)))); k++) {
      let i = 1
      while (s[i] && !s[i].q && /^([-/]\w|\d+$)/.test(String(s[i].v))) i++  // its flags (`/c`, `-NoProfile`, `-n 1`)
      ;[s] = program(s.slice(i))
    }
    if (s[0] && DELETERS.test(base(flat(s[0].v)))) {  // a path keeps its `\`; flags (`-r`, `/q`) and a
      const args = s.slice(1).flatMap((w) => String(w.v).split(","))  // parameter's value dropped; `a,b` is two
      out.push(args.filter((v, i) => v && !/^-/.test(v) && !/^\/[A-Za-z]$/.test(v)
        && !VALUE_PARAM.test(args[i - 1] ?? "")))
    }
    seg = []
  }
  for (const w of ws) {
    if (w === SEP) { flush(); continue }
    for (const inner of w.inner ?? []) out.push(...deletes("", depth + 1, inner))
    if (depth < 4 && w.q && (w.sub || /\s/.test(w.v))) out.push(...deletes(w.v, depth + 1))
    seg.push(w)
  }
  flush()
  return out
}

export function deleteRefusal(command) {
  // "" when every delete in `command` names only paths under `.work/` or the temp folder; else `delete-guard: <why>`
  const vars = assigned(command ?? "")
  const value = (p) => p.replace(/^\$(?:\{((?:env:)?\w+)\}|((?:env:)?\w+))/i, (m, a, b) => vars[(a ?? b).toLowerCase()] ?? m)
  for (const paths of deletes(String(command ?? ""))) {
    const bad = paths.map(value).filter((p) => !NOT_FILES.test(p))
      .filter((p) => !SCRATCH.test(p) || /(^|[\\/])\.\.([\\/]|$)/.test(p))
    if (!paths.length || bad.length)
      return `delete-guard: no delete outside \`.work/\` and the temp folder (${bad.join(" ") || "no path named"}): ` +
        "a probe lives in `.work/<id>/`; a tracked file goes with `git rm`; a `$variable` path is read only when " +
        "this call assigns it a literal or a `Join-Path`."
  }
  return ""
}

// commit's long options that take the next word (`--message <m>`): not a path
const COMMIT_LONG_VALUE = new Set(["--message", "--file", "--author", "--date", "--reuse-message", "--reedit-message",
  "--fixup", "--squash", "--cleanup", "--template", "--trailer", "--pathspec-from-file", "--gpg-sign"])

// a call that moves the shell's folder for the calls after it, in either shell's spelling
const CD = /^(cd|chdir|sl|set-location|pushd|push-location|popd|pop-location)$/

// git told the tree by a variable instead of the folder it runs in (`GIT_DIR=x git`, `$env:GIT_DIR = x`)
const TREE_ENV = /\bGIT_(DIR|WORK_TREE|COMMON_DIR|INDEX_FILE)\s*=|env:GIT_(DIR|WORK_TREE|COMMON_DIR|INDEX_FILE)\b/i

function moved(seg, dirs, stack) {  // the folders after `seg`, each read against the one before; null: not readable
  const name = base(flat(seg[0]?.v ?? ""))
  // a cd not first in its call: inside a block (`if (..) { cd x }`, `try { cd x; ...`, bash's `then cd x`; `words`
  // drops the braces): not read
  if (seg.some((w, k) => k && !w.q && CD.test(base(flat(w.v))))) return null
  if (!CD.test(name) || !dirs) return dirs
  if (/^(popd|pop-location)$/.test(name)) return seg.depth ? null : stack.pop() ?? null
  const args = seg.slice(1).filter((w) => w.q || !/^-/.test(w.v))  // `-Path`, `-LiteralPath`, bash's `-P`
  const to = args[0]
  // a variable, a `( )`, `~`, `-` (none left: no argument), or a cd inside `( )` or a quoted script: not read
  if (seg.depth || args.length !== 1 || to.vars || /^~/.test(to.v)) return null
  if (/^(pushd|push-location)$/.test(name)) stack.push(dirs)
  return [...dirs, String(to.v)]
}

export function commits(command) {
  // each `git commit` in `command`: {dirs, all: `-a`/`--all`/`--pathspec-from-file`, paths: its pathspec as typed};
  // `dirs`: the folders it runs in, each read against the one before (a literal `cd`, `Set-Location` or `pushd`
  // before it in the call, then its `-C`), null when one of them cannot be read. The list's `adds`: each
  // `git add <pathspec>`'s {dirs, paths}, null when another call may stage anything; `merges`: each `git merge`'s
  // or `pull`'s {dirs, pull, ff: `--ff-only` last of the fast-forward options, stop: `--abort`, `--quit`,
  // `--continue` or `--skip`, revs: its positionals}; `moves`: each other call that can move a branch (MOVES) as
  // {dirs, sub, stop, pos, dd, up: a `branch` that sets an upstream, short, long, at: its `-C` values, null after a
  // `cd` or another move (mainPushAllowed)}. A path keeps its `\` (`a\B.md`). `--git-dir`, `--work-tree` or a `GIT_DIR`-like
  // variable: dirs null.
  const out = []
  const merges = []
  const moves = []
  const others = []
  let adds = []
  let cwd = TREE_ENV.test(String(command ?? "")) ? null : [], stack = [], seen = 0
  const all = calls(String(command ?? ""), 0, undefined, others)
  all.forEach((argv, j) => {
    for (; seen < others.length && others[seen].at <= j; seen++) cwd = moved(others[seen], cwd, stack)
    if (argv.why) { adds = null; return }
    const raw = argv.map((w) => flat(w.v))
    const lit = argv.map((w) => String(w.v))
    let i = 0
    const at = []  // each `-C`, read against the one before (`-C a -C b` is `a/b`)
    let elsewhere = false
    for (; i < raw.length && raw[i].startsWith("-"); i++) {
      const [name, ...rest] = raw[i].split("=")
      if (name !== "-c" && name !== "--config-env" && !GLOBAL_VALUE.has(name)) continue
      const value = rest.length ? lit[i].slice(lit[i].indexOf("=") + 1) : lit[++i]
      if (name === "-C" && value) at.push(value)
      if (name === "--git-dir" || name === "--work-tree") elsewhere = true
    }
    const dirs = !elsewhere && cwd && [...cwd, ...at]
    const sub = (raw[i] ?? "").toLowerCase()
    if (sub === "add" || sub === "stage") {
      const s = shape("add", lit.slice(i + 1))
      if (!s.pos.length || !dirs || has(s, "--pathspec-from-file")) adds = null
      else adds?.push({ dirs, paths: s.pos })
      return
    }
    const stop = (s) => ["--abort", "--quit", "--continue", "--skip"].some((n) => has(s, n, 6))
    if (sub === "merge" || sub === "pull") {
      const s = shape(sub, raw.slice(i + 1))
      const ff = s.long.filter((l) => l === "--ff" || (l.length >= 5 && ["--no-ff", "--ff-only"].some((n) => n.startsWith(l))))
      merges.push({ dirs, pull: sub === "pull", ff: !!ff.at(-1)?.startsWith("--ff-"), stop: stop(s), revs: s.pos })
    }
    if (MOVES.has(sub)) {
      const s = shape(sub, raw.slice(i + 1))
      const up = sub === "branch" && (s.short.has("u") || has(s, "--set-upstream-to", 5) || has(s, "--track", 4))
      moves.push({ dirs, sub, stop: stop(s), pos: s.pos, dd: s.dd, up, short: s.short, long: s.long,
        at: !elsewhere && cwd?.length === 0 ? at : null })
    }
    if (sub !== "commit") { adds = null; return }
    const args = []
    for (let k = i + 1; k < lit.length; k++) {
      args.push(lit[k])
      if (raw[k] === "--") { args.push(...lit.slice(k + 1)); break }
      if (COMMIT_LONG_VALUE.has(raw[k])) k++  // its value
    }
    const s = shape("commit", args)
    out.push({ dirs, all: s.short.has("a") || has(s, "--all") || has(s, "--pathspec-from-file", 11), paths: s.pos })
  })
  return Object.assign(out, { adds: others.some((o) => !CD.test(base(flat(o[0]?.v ?? "")))) ? null : adds, merges, moves })
}

// the calls besides `merge`, `pull` and `commit` that move `main` (kit-trial-fixes-3 review: a builder's way round the
// fast-forward rule): on it, a pick, rebase, revert, patch or reset; from any tree, a push or fetch into it or into a
// remote-tracking ref, a `branch -u` on it (fixes-5 review: both moved its upstream) (`update-ref`: the `discard` set)
const MOVES = new Set(["cherry-pick", "rebase", "revert", "am", "reset", "push", "fetch", "branch"])

// a call that changes folder or names another repository anywhere (an `env`, a `GIT_DIR`-like variable): any word
// but a message's (before: `git commit -m "cd into x"` moved nothing), quotes and escapes dropped (`'cd'`,
// `export GIT_\DIR=`, `--g\it-dir`), in `( )`, a block and a quoted script too
const AWAY = /^(cd|pushd|popd|chdir|set-location|sl|push-location|pop-location|env)$/i
const AWAY_TREE = /\bGIT_(DIR|WORK_TREE|COMMON_DIR)\b|^--(git-dir|work-tree)\b/i

function elsewhere(text, depth = 0, ws = words(text)[0]) {
  let first = null
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i]
    if (w === SEP) { first = null; continue }
    first ??= w
    if ((w.inner ?? []).some((inner) => elsewhere("", depth + 1, inner))) return true
    if (w.here ? !SHELLS.test(base(flat(first.v))) : isMsg(ws[i - 1])) continue  // a message, a heredoc to git or cat
    if (depth < 4 && w.q && (w.sub || /\s/.test(w.v)) && elsewhere(w.v, depth + 1)) return true
    if (AWAY.test(flat(w.v)) || AWAY_TREE.test(flat(w.v))) return true
  }
  return false
}

export function refusal(command, sets, opts = {}) {
  // "" when every git call in `command` passes `sets`; else `git-guard: <why>`; `opts.pushAllow`: see kitSets;
  // `opts.moved`: the call runs outside the project's repository (git-guard.js: another `workdir`)
  const text = String(command ?? "")
  const bare = text.replace(/[`^\\'"]/g, "")
  if (!/git/i.test(bare)) return ""
  if (sets.includes("hooks") && hooksOff(text)) return hooksOff(text)
  const moved = opts.moved || elsewhere(text)
  for (const argv of calls(text)) {
    const why = check(argv, sets, { ...opts, moved })
    if (why) return `git-guard: ${why}.`
  }
  return ""
}
