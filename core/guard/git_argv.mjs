// git_argv: which git calls a guarded role may not run, read from the words git receives, not from the command's text.
// A glob deny (roles.json `git_deny`) misses `git.exe`, `git -c k=v`, `git  x` (two spaces), `-nm`, `--no-verif` and
// `checkout <path>` (kit-trial-fixes review, round 1). This finds every git call in a shell command: behind `;`, `&&`,
// `|` or `&`, in `( )` and `$( )`, in a quoted string an interpreter runs (`bash -c '...'`), spelled `git.exe`, a full
// path or `git-<command>`; it drops the escapes pwsh, cmd and bash take (`` ` ``, `^`, `\` + newline) and redirections.
// `refusal(command, sets)`: "" or why. Sets: `discard` (uncommitted work), `delete` (files), `hooks` (the pre-commit),
// `history` (commits, branches), `push`, and `lose`: of `discard` and `push` only what can lose work.
// Pure, no file read: `git_guard.mjs` calls it per role (`roles.json` `agent.git_argv`). Over 400 lines: one reader, moved whole with its suite. Not read (no rule can):
// an alias from a config file, a script run from a file, `Start-Process` of a shell,
// pwsh `-EncodedCommand`, another program's own git call (`python -c "subprocess.run(['git', ...])"`).
import { existsSync } from "node:fs"
import { tmpdir } from "node:os"
import { isAbsolute, posix, resolve, win32 } from "node:path"
import { isMain } from "./root.mjs"

const SEP = { sep: true }
// a word that opens a block, or stands before one: `if ( )`, `try`, bash's `do`, pwsh's `%`
const BLOCK = /^(if|elseif|elif|else|while|until|foreach|for|switch|try|catch|finally|do|then|begin|process|end|%|\?)?(\( \))?$/i
const OPEN = { brace: 1 }, CLOSE = { brace: -1 }  // a `{ }` block's ends, for `deletes`; any other reader drops them
const SPACE = " \t\r"
const BREAK = ";|&\n"

// git's own commands: any other name is an alias or a plugin, so what runs cannot be read
const KNOWN = new Set(("add am annotate apply archive bisect blame branch bundle cat-file check-attr check-ignore " +
  "check-ref-format checkout checkout-index cherry cherry-pick clean clone commit commit-graph commit-tree config " +
  "count-objects describe diff diff-files diff-index diff-tree difftool fetch filter-branch for-each-ref " +
  "format-patch fsck gc grep hash-object help init log ls-files ls-remote ls-tree maintenance merge merge-base " +
  "merge-file merge-tree mv name-rev notes patch-id pull push range-diff read-tree rebase reflog remote repack replace rerere " +
  "reset restore rev-list rev-parse revert rm shortlog show show-branch show-ref sparse-checkout stash status " +
  "submodule switch symbolic-ref tag update-index update-ref var verify-commit verify-tag version whatchanged " +
  "worktree write-tree").split(" "))
const GLOBAL_VALUE = new Set(["-C", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--attr-source", "--shallow-file"])
export const TAKES_NEXT = new Set([...GLOBAL_VALUE, "-c", "--config-env"])  // git's options before the command whose value may be the next word
const GLOBAL_FLAG = new Set(["-p", "--paginate", "-P", "--no-pager", "--bare", "--no-replace-objects", "--no-lazy-fetch",
  "--no-optional-locks", "--no-advice", "--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs",
  "--icase-pathspecs", "-v", "--version", "-h", "--help", "--html-path", "--man-path", "--info-path"])
// `-c <key>=`: these only; any other key can run a program (`diff.external`) or skip a hook (`core.hooksPath`)
const CONFIG_OK = new RegExp("^(user\\..*|color\\..*|advice\\..*|core\\.(autocrlf|safecrlf|quotepath)|init\\.defaultbranch|" +
  "merge\\.conflictstyle|log\\.date|versionsort\\.suffix|commit\\.gpgsign|rerere\\.enabled|(gc|maintenance)\\.auto)$")
const CONFIG_PAIR = /^(core\.pager=(cat)?|core\.editor=(true|:))$/i  // a program, but one that does nothing
// the subcommands whose values decide what they touch: a variable or a `( )` there cannot be read
const RISKY = new Set(["am", "apply", "branch", "checkout", "checkout-index", "cherry-pick", "clean", "commit", "config",
  "merge", "pull", "push", "read-tree", "rebase", "reflog", "reset", "restore", "revert", "rm", "stash", "submodule",
  "switch", "symbolic-ref", "update-ref", "worktree"])
// short options that take a value (the rest of the cluster or the next word), then those whose value is only attached
const SHORT = { commit: ["mFCct", "Su"], clean: ["e", ""], restore: ["s", "U"], am: ["", "SCp"],
  checkout: ["bB", ""], switch: ["cC", ""], worktree: ["bB", ""], branch: ["u", ""],
  apply: ["", "pC"], merge: ["msX", "S"], pull: ["sX", "S"], tag: ["mFu", ""], revert: ["m", "S"], "cherry-pick": ["mX", "S"] }
// a hook path set on the call, or a config file git reads instead (GIT_CONFIG_GLOBAL, _SYSTEM, a moved HOME: its
// `.gitconfig`, XDG_CONFIG_HOME: its `git/config`; Git for Windows falls back to HOMEDRIVE+HOMEPATH, then USERPROFILE)
const HOME_ENV = "(XDG_CONFIG_HOME|HOME|USERPROFILE|HOMEDRIVE|HOMEPATH)"
// (`HOME=`, `$env:HOME =`, `Env:HOME`, `{'HOME': }`, `environ['HOME'] =`, `("HOME", `; a read such as `$env:HOME` passes)
// A bare name in capitals only: `{ k: 'home', .. }` and `home = 1` are any program's own words
const HOOK_TEXT = new RegExp("hookspath|core\\.hooks|GIT_CONFIG|" +
  "(precommit\\.py|main_hook\\.mjs)[\"']?\\s+remove|" +
  `(^|[^\${\\w])env:${HOME_ENV}\\b|env:${HOME_ENV}\\}?\\s*=(?!=)|\\bsetx?\\s+["']?${HOME_ENV}\\b|(setenvironmentvariable\\(\\s*|environ\\[)["']${HOME_ENV}["'](,|\\]\\s*=(?!=))`, "i")
const HOME_TEXT = new RegExp(`(?<!\\bget(env)?\\(["'])\\b${HOME_ENV}(?!["'],\\s*["'][A-Z_]{3,}["'])(['"]\\]?\\s*[=,:]|\\s*=)(?!=)`)
const offHooks = (text) => HOOK_TEXT.test(text) || HOME_TEXT.test(text)

// `git config [--get] core.hooksPath` with nothing after it only reads, when git is the program (`xargs` would add a value)
const HOOK_READ = new RegExp("(?<=(^|[;|&({=\\n])\\s*git(\\.exe)?\\s+(-C\\s+(\"[^\"]*\"|'[^']*'|\\S+)\\s+)*)config\\s+((--(get|get-all|show-origin|show-scope|local|global|system|worktree)|get)\\s+)*" +
  "(--get-regexp\\s+[\"']?[\\w.|\\\\^]*hookspath[\\w.|\\\\]*|core\\.hookspath)(?=[\"']?[ \\t]*(\\d?>[ \\t]*(\\$null|/dev/null|&\\d)[ \\t]*)*($|[;|)}\\r\\n]|&&))", "gi")
// a call that names git's hooks folder: `.git/hooks`, `.git/*`, or git's folder and a hook's name apart (`cd .git; x hooks/y`)
const HOOK_DIR = /\.git[\\/]+(\.[\\/]+)*(hooks|[^\s\\/]*[*?[])/i
const GIT_DIR = /(^|[\s\\/=(,;])\.git(?![\w.-])|--(git-(path|dir|common-dir)|absolute-git-dir)/i, HOOK = /\b(hooks|pre-push|reference-transaction)\b/i
// Such a call passes only when each program in it is known to read: no list of writers is ever whole (`gzip` was missing).
// The way past is a call of its own, so this list stays short.
const READERS = new RegExp("^(ls|dir|gci|gi|cat|type|gc|get-[a-z]+|convert(from|to)-[a-z]+|head|tail|more|test-path|test|stat|" +
  "resolve-path|join-path|split-path|readlink|realpath|dirname|basename|cd|sl|set-location|push-location|pushd|pop-location|popd|" +
  "pwd|echo|printf|write-output|write-host|rg|e?grep|fgrep|sls|select-string|findstr|find|sort|sort-object|wc|diff|cmp|" +
  "du|cut|tr|compare-object|sha\\d+sum|shasum|md5sum|cksum|select-object|select|where-object|where|\\?|foreach-object|foreach|%|" +
  "measure-object|out-string|out-host|out-null|format-table|ft|format-list|fl|done|fi|true)$")
const GIT_READS = new Set(("status log show diff rev-parse rev-list ls-files ls-tree cat-file grep blame branch remote describe " +
  "for-each-ref show-ref worktree config add commit tag version").split(" "))
const WRITES_TOO = /^(--pre\b|--output|--file\b|-(exec|execdir|ok|okdir|delete|fprint\w*|fls)$)/i  // a reader's option that writes or runs
const ONLY = /^(\$[\w:]+|(\( \))+)(\.\w+(\( \))?)*$/  // `$x.Name`, `(ls).Count`: a value, when nothing stands behind it
const METHOD = /(?:::|\.)(\w+)\( \)/g, READ_METHOD = /^(readall\w+|exists|trim\w*|substring|split|tostring|startswith|endswith|contains|min|max)$/i
const COMPARES = /^-[ci]?(not)?(match|like|in|contains|eq|ne|gt|lt|ge|le|replace|split|join|and|or)$/i
const FIELD = /^(name|fullname|basename|extension|length|lastwritetime|path|line|linenumber|hash|count)$/i  // `% Name`; `% Delete` deletes
const TO_FILE = /(^|[^-=])>(?!\s*(\$null|\/dev\/null|nul\b|&\d))/i
const WRITER = new RegExp("(?<![\\w.-])(remove-item|rm|ri|del|erase|rd|rmdir|unlink|shred|set-content|sc|add-content|ac|" +
  "clear-content|clc|out-file|new-item|ni|mkdir|md|touch|copy-item|copy|cp|cpi|xcopy|robocopy|move-item|move|mv|mi|" +
  "rename-item|ren|rni|tee|tee-object|install|ln|mklink|dd|truncate|sed|awk|perl|tar|unzip|7z|expand-archive|curl|wget|iwr|irm|" +
  "invoke-webrequest|invoke-restmethod|start-bitstransfer|rsync|scp|patch|chmod|attrib|icacls|set-acl|set-item|si|" +
  "set-itemproperty|sp)(?![\\w-])|" +
  "(?<![\\w.-])(python[\\d.]*|py|node|ruby|deno|bun|php)(\\.exe)?(?![\\w-])(\\s*($|[;|\\n])|[^;|\\n]*(\\s-{1,2}([a-z]*[cepr]|eval|print)?(?![\\w-])|\\.git[\\\\/]+hooks))|" +
  "write(all|_|text|bytes|line|file)|append|open\\s*\\(|\\.(delete|moveto|copyto|create\\w*|replace)\\s*\\(|" +
  "\\]::(move|copy|delete|create|replace)|&\\s*[$(]|(^|[^-=])>(?!\\s*(\\$null|/dev/null|nul\\b|&\\d))", "i")
const writer = (text) => WRITER.test(text) || WRITER.test(text.replace(/[`^\\'"]/g, ""))

export function hooksOff(typed) {  // "" unless `typed` can turn git's hooks off (the pre-commit hook, main_hook.mjs's)
  const text = String(typed ?? "").replace(HOOK_READ, "config x"), bare = text.replace(/[`^'"]/g, "")
  if (!offHooks(text) && [text, bare].some((t) => HOOK_DIR.test(t) || (GIT_DIR.test(t) && HOOK.test(t))) && !onlyReads(text))
    return "git-guard: git's hooks stay on: a call that names their folder may only read, and this one holds a program not known to; " +
      "fix: read them in a call of its own (`ls .git/hooks`, `Get-Content .git/hooks/pre-push`), the rest in another; " +
      "words that are not about git's hooks go into a file (a script, `git commit -F <file>`); a change is the owner's"
  return offHooks(text) ? "git-guard: git's hooks stay on: no hooksPath, no GIT_CONFIG* " +
    "variable, no HOME, USERPROFILE, HOMEDRIVE, HOMEPATH or XDG_CONFIG_HOME set, no edit under .git/hooks, no " +
    "`precommit.py remove` or `main_hook.mjs remove`; fix: let the hooks run; is one in the way, say in your answer which one and what it says" : ""
}

function onlyReads(text, ws) {  // is each program of `text` known to read, those in a `( )` or a `"$( )"` too
  if (!ws) {  // bash's own ways to run: a backtick pair, `<( )`
    if (TO_FILE.test(text) || /`\s*[a-z]{2,}[^`]*`|[<>]\(/i.test(text)) return false
    ws = words(text)[0]
  }
  const inner = (w) => (w.q ? (w.sub ? words(w.v)[0].flatMap(inner) : []) : w.inner ?? [])
  const reads = (seg) => {
    if (seg[1]?.v === "in" && isVar(seg[0])) seg = seg.slice(2)  // `foreach ($f in ls x)`
    if (seg[0]?.v === "for" && seg[2]?.v === "in") return true  // bash's `for f in <words>`: `do` starts the next call
    if (seg.length > 1 && /^(\?|where-object)$/i.test(seg[0].v)) return true  // `? Name -like x`
    if (seg.length === 2 && /^(%|foreach-object)$/i.test(seg[0].v)) return FIELD.test(seg[1].v)
    const [s] = program(unblock(seg)), v = String(s[0]?.v ?? ""), name = base(flat(v))
    if (!s.length) return true  // a value
    if ((s.length === 1 && (s[0].q || BLOCK.test(v))) || (!s[0].q && /^(\d+(,|$)|\[)/.test(v))) return true  // `0,[Math]::Min(..)`
    if (ONLY.test(v) && (s.length === 1 || COMPARES.test(s[1].v)))  // bash's `c='gzip x'; $c` runs its value
      return !new RegExp(`(^|[^$\\w:])${/\w*/.exec(v.slice(1))[0] || "=x"}=`).test(text)
    if (s.some((w) => WRITES_TOO.test(w.v)) || (name === "sort" && s.some((w) => /^-\w*o/.test(w.v)))) return false
    if (name !== "git") return !s[0].vars && READERS.test(name)
    let i = 1
    while (/^-/.test(s[i]?.v ?? "")) i += s[i].v === "-C" ? 2 : 1
    return GIT_READS.has(s[i]?.v) && !(s[i].v === "config" && s.some((w) => w.v === "-f"))
  }
  let seg = []
  for (const w of [...ws, SEP]) {
    if (w !== SEP && !w.brace) { seg.push(w); continue }
    if (seg.length && !reads(seg)) return false
    seg = []
  }
  return ws.every((w) => w.brace || w === SEP || ((w.q || [...w.v.matchAll(METHOD)].every((m) => READ_METHOD.test(m[1])))
    && inner(w).every((x) => onlyReads(text, x))))
}

// bash runs what stands between backticks in double quotes; pwsh writes `` `n ``, so only a program that agents write there counts
const TICK = "`((?:git|gh|glab|rm|rmdir|sudo|rtk|cd|npm|npx|curl|kit)\\s[^`]*)"
const TICKED = new RegExp(TICK + "$"), TICKS = new RegExp(TICK + "`", "g")

export function words(text, at = 0, close = "") {
  // [words, end]: each word {v, q (quoted), vars (a `$x` or `( )` it holds), sub (a `$(` inside double quotes),
  // inner (the words of each `( )`), here (a heredoc's body, with what stands behind it on its first line), to (the targets of the redirections behind it)}; SEP
  // between commands. A redirection before any word: its target in the list's own `to`
  const out = []
  const open = []  // for each `{` not closed yet: is it a block's
  let cur = null, skip = false, i = at
  const word = () => (cur ??= { v: "", q: false, vars: false, s: i })  // `s`, `e`: where it stands in `text`
  const push = () => {
    if (cur && !skip) out.push(Object.assign(cur, { e: i }))
    else if (cur) {
      const w = out.at(-1), by = !w || w === SEP || w.brace ? out : w
      ;(by.to ??= []).push(cur)
      skip = false
    }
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
    // pwsh's here-string, literal or expanding, also behind `$s=` or a comma without a space
    if (c === "@" && (n === "'" || n === '"') && (!cur || (/[=,]/.test(text[i - 1]) && /^[ \t]*\r?\n/.test(text.slice(i + 2, i + 40))))) {
      const j = text.indexOf("\n" + n + "@", i + 2)
      const body = text.slice(i + 2, j < 0 ? text.length : j).replace(/^\r?\n/, "")
      const sub = n === '"' && body.includes("$(")
      i = j < 0 ? text.length : j + 3
      if (cur) { cur.v += body; cur.q = true; cur.sub ||= sub; push() } else out.push({ v: body, q: true, vars: false, sub })
      continue
    }
    if (c === "<" && n === "<" && text[i + 2] === "<") { push(); i += 3; continue }  // bash's `<<<`: a text as any other
    if (c === "<" && n === "<") {  // a heredoc: its body is one quoted word, and what stands behind it on the line comes after it
      push()
      const m = /^<<-?\s*(['"]?)([\w.-]+)\1([^\n]*)\n/.exec(text.slice(i))
      if (!m) { i += 2; continue }
      const start = i + m[0].length, end = new RegExp(`^\\s*${m[2]}\\s*$`, "m").exec(text.slice(start))
      const body = text.slice(start, end ? start + end.index : text.length)
      const [more] = words(text.slice(0, start - 1), start - 1 - m[3].length)
      out.push({ v: body, q: true, vars: false, here: true, open: !m[1], rest: m[3], sub: !m[1] && body.includes("$("), to: more.to }, ...more)
      i = end ? start + end.index + end[0].length : text.length
      continue
    }
    if (c === ">" || c === "<" || (c === "&" && n === ">")) {  // a redirection and its target are not git's words
      if (cur && /^[\d*]*$/.test(cur.v) && !cur.q) cur = null
      push()
      while (/[<>&]/.test(text[i] ?? "")) i++
      if (c === "<" && text[i] === "(") { skip = false; continue }  // bash's `<( )` runs its words
      if (/[\d-]/.test(text[i] ?? "") && /&$/.test(text.slice(0, i))) { while (/[\d-]/.test(text[i] ?? "")) i++; continue }
      skip = true
      while (SPACE.includes(text[i] ?? "x")) i++
      continue
    }
    if (c === "\\" && cur && text.slice(i - 1, i + 3) === "'\\''") { cur.v += "'"; i += 2; continue }  // bash's `'it'\''s'`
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
        // the second backtick of a pair is not pwsh's escape of the quote behind it
        if ((text[j] === "\\" || (text[j] === "`" && !TICKED.test(text.slice(i, j)))) && text[j + 1] === '"') j++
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
    const rev = c === "{" && /@\\?$/.test(cur?.v ?? "") && /^\{[-\w]+\\?\}/.exec(text.slice(i))  // sh's bare `@{-1}`, `@\{-1\}`, `main@{u}`: one word
    if (rev) { cur.v += rev[0]; i += rev[0].length; continue }
    if (c === "{" && n !== "}" && (!cur || BLOCK.test(cur.v))) { push(); out.push(OPEN); open.push(true); i++; continue }
    if (c === "{" && n !== "}") open.push(false)  // `${x}`, `@{u}`, bash's `a{b,c}`
    if (c === "}" && text[i - 1] !== "{" && open.pop()) { push(); out.push(CLOSE); i++; continue }
    if (SPACE.includes(c) || c === "{" || c === "}" || c === ")") { push(); i++; continue }
    if (BREAK.includes(c)) { push(); out.push(SEP); i++; continue }
    if (c === "`" || c === "^") { i++; continue }  // pwsh's and cmd's escape: `check`out` runs checkout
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

// a program that only prints or searches its words, and one that only reads what is piped to it
const SHOWS = /^(echo|printf|write-output|write-host|write|rg|grep|egrep|fgrep|select-string|sls|findstr)$/
const READS = /^(sort|sort-object|head|tail|more|less|out-host|out-string|select-object|select|measure-object|wc|uniq|format-table|ft|format-list|fl)$/
// `%` and `?` read what is piped to them, unless the call names a shell or a program that could run or write it
const EACH = /^(%|\?|foreach-object|foreach|where-object|where)$/
const RUNS = new RegExp("\\b(iex|eval|xargs|source|wsl|ssh|(ba|z|da|k)?sh|pwsh|powershell|cmd|start|start-process|saps|" +
  "scriptblock|invoke\\w*|icm|setx|setenvironmentvariable|export)\\b|[&]\\s*[$({'\"]|(^|[\\s;{(|])\\.\\s+[$({'\"]", "i")
// a quote behind `\` or a backtick, or a curly one (pwsh takes it for a straight one): the shells differ on where the
// word ends (pwsh closes `"C:\p\"`, bash does not), so no quoted word of such a call is blanked
const UNSURE = /[\\`]["']|[\u2018-\u201f]/
const DEFINES = /\b(set-alias|sal|new-alias|nal|alias|doskey|function|filter)\b|\w\s*\(\)\s*\{/i  // `echo` may be renamed

// a pwsh here-string, a heredoc; and what in the rest of the call could run one as commands, now or out of a file
const DOC = /@(['"])[ \t]*\r?\n([\s\S]*?)\n\1@|(?<!<)<<-?[ \t]*(['"]?)([\w.-]+)\3[^\n]*\n([\s\S]*?)\n[ \t]*\4[ \t]*\r?(?=\n|$|\))/g
const SCRIPT = /\.(ps1|sh|bash|zsh|cmd|bat|command)\b/i

function papers(text) {  // `text` with its documents blanked, when nothing in the call could run them: another language, a page, a message
  const rest = text.replace(DOC, (m) => m.split("\n")[0]).replace(/&\s*\$(py|python|node)\w*\b/gi, "")
  if (RUNS.test(rest) || SCRIPT.test(rest)) return text
  return text.replace(DOC, (m, q, body, d, _, here) => {
    const doc = body ?? here, k = m.indexOf("\n") + 1
    return (q ? q === '"' : !d) && /\$\(|`/.test(doc) ? m : m.slice(0, k) + doc.replace(/[^\n]/g, " ") + m.slice(k + doc.length)
  })
}

export function shown(command) {
  // `command` with the quoted words of a print or search call blanked (`echo 'git push origin main'`, `rg "rm -rf"`):
  // its words only show. Kept: a word that runs something (`$( )`, a backtick), a call whose output goes to a file or
  // on to a program that is no reader (`| bash`, also behind the end of a block), any call when the command defines a name
  const text = papers(String(command ?? ""))
  if (DEFINES.test(text) || UNSURE.test(text)) return text
  // looked for outside the quoted words, which are what is searched for
  const plain = text.replace(/'[^']*'|"[^"]*"/g, (q) => (q[0] === '"' && q.includes("$(") ? q : '""'))
  const each = !RUNS.test(plain) && !writer(plain)
  const segs = [[]]
  for (const w of words(text)[0]) if (w === SEP || w.brace) segs.push([]); else segs.at(-1).push(w)
  const runs = segs.filter((s) => s.length && s.every((w) => w.s !== undefined))
  const name = (s) => (s[0].vars ? "" : base(flat(s[0].v)))
  const shows = (s) => (SHOWS.test(name(s)) || (name(s) === "git" && flat(s[1]?.v ?? "") === "grep"))
    && !s.some((w) => /^(--pre\b|-O|--open)/.test(w.v))  // `rg --pre <cmd>`, `git grep -O<cmd>` run a program
  let out = text, safe = true, reads = false  // walking back: does this call's output end in readers only
  let leaks = false  // a block after it sends its output to a file or a program: any call before that may stand in it
  for (let k = runs.length - 1; k >= 0; k--) {
    const s = runs[k], end = s.at(-1).e, next = runs[k + 1]
    const rest = text.slice(end, next ? next[0].s : text.length)
    const piped = /^[^|]*\|(?!\|)/.test(rest)  // past a redirection and a block's end
    const shut = /[})]/.test(rest) || /^(done|fi|esac)$/.test(name(s))
    let own = text.slice(s[0].s, end)  // its redirections: `>` writes a file (`2>&1`, `> $null` only show)
    for (const w of s) if (w.q) own = own.slice(0, w.s - s[0].s) + " ".repeat(w.e - w.s) + own.slice(w.e - s[0].s)
    const writes = /(^|[^2])>(?!\s*(\$null|\/dev\/null|nul\b|&\d))/i.test(own + (shut ? rest : rest.split(/[;|&\n]/)[0]))
    safe = !writes && (!piped || (reads && safe))
    leaks ||= shut && !safe
    reads = (shows(s) || READS.test(name(s)) || (each && EACH.test(name(s)))) && safe
    if (!shows(s) || !safe || leaks) continue
    for (const w of s.slice(1)) {
      if (w.q && !w.sub && !w.inner && !/`|\$\(/.test(text.slice(w.s, w.e)))
        out = out.slice(0, w.s) + " ".repeat(w.e - w.s) + out.slice(w.e)
    }
  }
  return out
}

function gitName(v) {  // "" for git itself, the command for `git-<command>`, null for any other program
  const b = base(v)
  if (b === "git" || flat(v).toLowerCase() === "git") return ""
  return b.startsWith("git-") && KNOWN.has(b.slice(4)) ? b.slice(4) : null
}

const isMsg = (w) => !!w && w !== SEP && (/^-[A-Za-z]*[mF]$/.test(flat(w.v)) || /^--(me|fi)/.test(flat(w.v)))

// a text git only keeps or looks for: behind one of these or glued to it. `-x`, `--exec` and `-c` run theirs
const KEEPS = "(-[aqsevnp]*m|-[SG]|--(me\\w*|grep|author|committer)"
const KEPT = new RegExp(`^${KEEPS})$`), GLUED = new RegExp(`^${KEEPS}=)`)
const kept = (seg, w) => seg.some((x, k) => !x.q && gitName(x.v) !== null && !/^(-u|--user)$/.test(seg[k - 1]?.v))
  && (KEPT.test(flat(seg.at(-1).v)) || GLUED.test(w.v) || (seg.some((x) => x.v === "grep") && ![...seg, w].some((x) => /^(-O|--open)/.test(x.v))))  // `git grep -E "git push|a b"`

export function feeds(seg, w) {  // does a shell run this heredoc: one in its own call (`ssh box 'bash -s' <<E`) or behind a pipe (`cat <<E | bash`)
  return [seg.map((x) => x.v).join(" "), ...w.rest.split(/&&|\|\||;/)[0].split("|")].some((call) => {
    const names = call.split(/[\s'"]+/).map(base), any = (x) => names.some((n) => x.test(n))
    return any(SHELLS) || (any(/^(ssh|wsl)$/) && !any(/^(cat|tee|dd|node|python[\d.]*)$/))
  })
}

function ran(w, text, data) {
  // the scripts in a quoted word, [text, words] each: the whole of it, or of a `data` one only its `$( )`; and what stands between
  // backticks in double quotes or an open heredoc: bash runs that, and in a message it is how an agent marks a word
  const src = (w.here ? w.open && w.v : w.s !== undefined && text[w.e - 1] === '"' && text.slice(w.s, w.e - 1)) || ""
  const out = [...src.replace(/\\`|`["$`]/g, "").matchAll(TICKS)].map((m) => ({ text: m[1], ticks: true }))
  if (data) return w.sub ? [...out, ...subs(w.v).map((ws) => ({ text: w.v, ws }))] : out
  return w.sub || /\s/.test(w.v) ? [...out, { text: w.v.replace(/^(--?[\w-]+=|-[xO])(?=\S)/, "") }] : out  // `--exec="git push"`
}

export function subs(v) {  // the words of each `$( )` in a text; a `(..)` or a `'` beside it is prose
  const out = []
  for (let i = v.indexOf("$("), inner; i >= 0; i = v.indexOf("$(", i)) { [inner, i] = words(v, i + 2, ")"); out.push(inner) }
  return out
}

const bisected = (seg) => seg.findIndex((w, k) => k && w.v === "run" && seg[k - 1].v === "bisect") + 1  // `git bisect run <program>`: where that one stands, or 0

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
  const gitWord = (w) => {  // `$py -c "import x"` and `$py --version` are not git's
    const n = w ? flat(w.v) : ""
    return KNOWN.has(n.toLowerCase()) || (n === "-c" && /^[\w-]+\.[\w.-]+=/.test(s[2]?.v ?? "")) || GLOBAL_VALUE.has(n.split("=")[0]) || (GLOBAL_FLAG.has(n) && !/^(-v|--version|-h|--help)$/.test(n))
  }
  // `$g reset`, and `$g $s -C <dir> ...` (two variables, then a tree only git is told); `$x $y` alone passes
  const tree = (w) => !!w && /^(-C|--git-dir|--work-tree)(=|$)/.test(flat(w.v))
  const two = s[1] && !BLOCK.test(s[0].v) && /^(\$[\w:{}]+|%\w+%)$/.test(s[1].v) && tree(s[2])  // not `if( ) $l=git -C`
  if (isVar(s[0]) && (gitWord(s[1]) || two)) return [s, GIVEN]
  return [s, ""]
}

export function calls(text, depth = 0, ws = words(text)[0], others = []) {
  // every git call in the command: [first word after git, ...] (a `git-<command>` gives its command first);
  // `first`: git is the program word; `plain`: only a block's own words stand before it;
  // a call git runs under another name is an empty one with `why`; any other program's call goes into `others`,
  // with `at` (how many git calls came before it, in the order the result lists them) and `depth`
  const out = []
  let seg = []
  const flush = () => {
    const [s, why] = program(seg)
    if (why) { out.push(Object.assign([], { why })); others.git = (others.git ?? 0) + 1 }
    seg = s
    const k = seg.findIndex((w) => gitName(w.v) !== null), b = bisected(seg)
    if (b) out.push(...calls(text, depth + 1, seg.slice(b), others))
    if (k < 0 && seg.length) others.push(Object.assign(seg, { at: others.git ?? 0, depth }))
    if (k >= 0) {
      const dashed = gitName(seg[k].v)
      out.push(Object.assign([...(dashed ? [{ v: dashed }] : []), ...seg.slice(k + 1)],
        { first: k === 0, depth, plain: seg.slice(0, k).every((w) => !w.q && BLOCK.test(w.v)) }))
      others.git = (others.git ?? 0) + 1
    }
    seg = []
  }
  ws = ws.filter((w) => !w.brace)
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i]
    if (w === SEP) { flush(); continue }
    for (const inner of w.inner ?? []) out.push(...calls(text, depth + 1, inner, others))
    const data = w.here ? !feeds(seg, w) : isMsg(ws[i - 1]) || kept(seg, w)  // a message, a heredoc to git or cat
    if (depth < 4 && w.q) for (const x of ran(w, text, data))
      out.push(...(x.ticks ? calls(x.text, depth + 1).filter((c) => c.first) : calls(x.text, depth + 1, x.ws, others)))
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
  lose(sub, s) {  // the owner's own chat: a stash, a plain `reset`, an unstage and a normal push pass
    if (sub === "push") {
      return s.short.has("f") || s.short.has("d") || ["--force", "--force-with-lease", "--delete", "--mirror", "--prune"].some((n) => has(s, n))
        || s.pos.some((p) => /^\+|^:./.test(p)) ? "a forced push, or one that deletes a branch or tag, loses what the remote holds; fix: " +
          "push without it, or to a new branch; no chat forces one, so say in your answer what stands in the way" : ""
    }
    if (sub === "stash") return ["drop", "clear"].includes(s.pos[0]) ? "`stash drop` or `clear` deletes stashed work" : ""
    if (sub === "clean" && (s.short.has("n") || has(s, "--dry-run"))) return ""
    if (sub === "restore" && (s.short.has("S") || has(s, "--staged", 4)) && !s.short.has("W") && !has(s, "--worktree")) return ""
    return RULES.discard(sub, s)
  },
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
    if (sub === "worktree" && s.pos[0] === "prune" && !s.short.has("n") && !has(s, "--dry-run"))
      return "`worktree prune` drops the git data, staged work with it, of every worktree whose folder is away just now; " +
        "fix: delete your own folder and leave its entry; `git branch <name> <commit>` keeps a commit that no branch holds; `--dry-run` only lists"
    if (sub === "worktree" && s.pos[0] === "remove" && (s.short.has("f") || has(s, "--force"))) return "`worktree remove --force` deletes a dirty tree"
    if (sub === "branch" && (anyShort(s, "mMcC") || has(s, "--move") || has(s, "--copy")) && isMain(s.pos.at(-1) ?? ""))
      return "a branch renamed or copied to `main` moves it, and git runs no hook there; fix: take another name; a batch merges by `kit merge`"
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
    return "`push` publishes; fix: on the owner's ask the coordinator runs a plain `git push origin <commit>:refs/heads/<branch>`, " +
      "alone in its call, in the chat where they asked; another role says in its report what is ready to go out" +
      (/roles\.json$/.test(opts?.table ?? "") ? ` (the kit's own sends: \`outward_allow\` in \`${opts.table}\`)` : "")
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

// the config keys the owner's own chat may write, beside CONFIG_OK: none runs a program or hides what a command does
const CHAT_CONFIG = /^(branch\..+|pull\.(rebase|ff)|push\.(default|autosetupremote|followtags)|fetch\.prune|remote\..+\.(url|fetch))$/
const chatWrites = (s) => {
  const key = String(s.pos[["set", "unset", "replace-all"].includes(s.pos[0]) ? 1 : 0] ?? "").toLowerCase()
  return CONFIG_OK.test(key) || CHAT_CONFIG.test(key)
}

// the sets a role gets from the kit's code whatever its `roles.json` says: an upgrade keeps a project's registry
// `push` lets a `git push <words>` of the role's `outward_allow` run
const KIT_SETS = { coordinator: ["push"] }

export function kitSets(reg) {
  // {role: {sets, pushAllow}}: each role's `agent.git_argv` and the kit's sets; `pushAllow`: the args a push may start with
  const roles = reg?.roles ?? {}
  const out = {}
  for (const name of new Set([...Object.keys(roles).filter((n) => roles[n]?.agent?.git_argv), ...Object.keys(KIT_SETS)])) {
    const agent = roles[name]?.agent ?? {}
    const allow = (agent.outward_allow ?? []).map((a) => String(a).trim().split(/\s+/))
    const pushAllow = allow.filter((w) => w[0] === "git" && w[1] === "push").map((w) => w.slice(2))
    const pushAt = allow  // its remote named: else the remote would be read as a branch
      .filter((w) => w.length >= 5 && w[0] === "git" && w[1] === "-C" && w[2]?.startsWith("/") && w[3] === "push")
      .map((w) => ({ dir: w[2], pos: w.slice(4) }))
    out[name] = { sets: [...new Set([...(agent.git_argv ?? []), ...(KIT_SETS[name] ?? [])])], pushAllow, pushAt }
  }
  return out
}

// `pushAt` (kitSets): a `git -C <dir> push <remote>` entry of `outward_allow`, a second repository's worktrees. Its
// push runs with one `-C`, a literal absolute path that `<dir>` matches (its `*`: one folder name), no other move
// (`opts.at` is null after a `workdir`, `cd` or `GIT_DIR`), only `-u`/`--set-upstream`, and plain branches after the
// remote: never `main`, `master`, `HEAD`, a `refs/` name or one git reads as a ref's own path (`heads/main` is
// `refs/heads/main`), one led by a remote's name, a force, a delete, `+`, `:` or `--`.
const SEGMENT = "[A-Za-z0-9][\\w.-]*"
const BRANCH = /^[A-Za-z0-9][\w-]*(\.[\w-]+)*(\/[A-Za-z0-9][\w-]*(\.[\w-]+)*)*$/
const NOT_PUSHED = new Set(["head", "main", "master", "refs", "heads", "tags", "remotes", "notes", "origin"])

function pushedAt(s, opts) {
  const at = opts?.at ?? []
  if (at.length !== 1 || s.dd || [...s.short].some((c) => c !== "u") || s.long.some((l) => l !== "--set-upstream"))
    return false
  return (opts?.pushAt ?? []).some(({ dir, pos }) => {
    const glob = new RegExp(`^${dir.split("*").map((x) => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(SEGMENT)}/?$`)
    const specs = s.pos.slice(pos.length)
    const first = (b) => b.split("/")[0].toLowerCase()
    return pos.length > 0 && glob.test(at[0]) && pos.every((w, k) => s.pos[k] === w) && specs.length > 0
      && specs.every((b) => BRANCH.test(b) && !NOT_PUSHED.has(first(b)) && first(b) !== pos[0].toLowerCase())
  })
}

// the coordinator's push on the owner's word (his yes, 2026-12-24): nothing but `git [-C <dir>] push origin <what>[:<branch>]`, word for
// word, alone in its call. {at: its `-C` or "", from, to}, or null: any other form is refused as ever. Whether it may go is
// `branch/asked.py`'s to say
export function plainPush(command) {
  const [ws] = words(String(command ?? "").trim())
  if (ws.to || ws.some((w) => w === SEP || w.brace || w.vars || w.inner || w.here || w.to)) return null
  const [git, ...rest] = ws.map((w) => w.v)
  const at = rest[0] === "-C" ? rest.splice(0, 2)[1] : ""
  const [push, origin, spec, ...more] = rest, two = String(spec ?? "").split(":")
  if (!/^git(\.exe)?$/.test(git) || at === undefined || push !== "push" || origin !== "origin" || more.length || two.length > 2) return null
  const from = two[0], to = (two[1] ?? from).replace(/^refs\/heads\//, "")
  const named = (b) => BRANCH.test(b) && (b === "main" || !NOT_PUSHED.has(b.split("/")[0].toLowerCase()))
  return named(from) && named(to) ? { at, from, to } : null
}

function spread(argv) {
  // the words git gets: a quoted word with spaces or commas is a list (`Start-Process git '-C x reset --hard'`, `saps git
  // -ArgumentList 'reset','--hard'`); when git is another program's word, that program's options before git's
  // command are dropped (`x git --bogus=1 reset --hard`)
  // split up to the word that holds git's command: a commit message after it stays one word
  const takes = (v) => { const n = flat(v).split("=")[0]; return !flat(v).includes("=") && TAKES_NEXT.has(n) }
  const parts = []
  let sub = false
  for (const w of argv) {
    const value = parts.length && takes(parts.at(-1).v)  // `-c user.name="A B"` stays one word
    const list = !sub && !value && w.q && /[\s,]/.test(String(w.v)) ? String(w.v).split(/[\s,]+/).filter(Boolean)
      .map((v) => ({ v, q: true, vars: w.vars && /\$|\( \)/.test(v) })) : [w]
    for (const p of list) {
      if (!sub && !flat(p.v).startsWith("-") && !(parts.length && takes(parts.at(-1).v))) sub = true
      parts.push(p)
    }
  }
  const out = []
  let i = 0
  for (; !argv.first && i < parts.length && flat(parts[i].v).startsWith("-"); i++) {
    const [name, ...rest] = flat(parts[i].v).split("=")
    if (TAKES_NEXT.has(name)) {
      out.push(parts[i])
      if (!rest.length && parts[i + 1]) out.push(parts[++i])
    } else if (GLOBAL_FLAG.has(name) || name === "--exec-path" || name === "--list-cmds") out.push(parts[i])
  }
  return Object.assign([...out, ...parts.slice(i)], { first: argv.first, depth: argv.depth, plain: argv.plain })
}

function check(whole, sets, opts) {  // why this one call is refused, or ""
  if (whole.why) return whole.why
  const argv = spread(whole)
  const raw = argv.map((w) => flat(w.v))
  let i = 0
  let moved = Boolean(opts?.moved)
  let at = opts?.moved ? null : []  // each `-C` value, for a `pushAt` entry; null: the call runs elsewhere anyway
  for (; i < raw.length && raw[i].startsWith("-"); i++) {
    const [name, ...rest] = raw[i].split("=")
    const value = rest.length ? rest.join("=") : null
    if (name === "-c" || name === "--config-env") {
      const pair = value ?? raw[++i] ?? "", key = pair.split("=")[0].toLowerCase()
      // `--config-env=core.pager=cat` names a variable, not a value
      if (!CONFIG_OK.test(key) && !(name === "-c" && CONFIG_PAIR.test(pair)))
        return `\`git -c ${key}\`: a config set on the call can run a program or skip a hook`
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
  if (!KNOWN.has(sub) && !(argv.first && /^[a-z][\w-]*$/.test(sub))) return ""  // prose: `the git hooks`, `git 2.38`
  if (!KNOWN.has(sub)) return `\`git ${raw[i]}\` is not a git command (an alias hides what runs): write the command out; as a search, take other words`
  const s = shape(sub, raw.slice(i + 1))
  // the owner's yes, 2026-12-21: a builder undoes its own files in its own lane (`git apply $patch` is no undo, but
  // there a variable hides nothing worse than one); `opts.own(dirs)` knows whose tree it is
  const undo = sub === "restore" || (sub === "apply" && !s.short.has("R") && !has(s, "--reverse", 5)) || (sub === "checkout" && !anyShort(s, "fBm")
    && !["--force", "--ours", "--theirs", "--merge", "--conflict"].some((n) => has(s, n)))
  if (undo && argv.plain && opts?.dirs && opts.own?.(opts.dirs)) return ""
  const adds = (sub === "worktree" && ["add", "list"].includes(s.pos[0])) || (sub === "apply" && has(s, "--check", 5)) ||  // each names only a new tree, or only looks
    (sub === "branch" && ["--contains", "--merged", "--no-merged", "--list", "--show-current"].some((n) => has(s, n, 6)))
  if (RISKY.has(sub) && !adds && argv.slice(i + 1).some((w, k) => w.vars && !isMsg(argv[i + k]) && !/^--(me|fi)/.test(flat(w.v))))
    return `\`git ${sub}\` with a variable or a \`( )\`: write the value out, this check cannot read it`
  if (sub === "config" && configWrites(s) && !(opts?.chat && chatWrites(s)))
    return "`git config` that writes: an alias or a hook path set there hides what runs; fix: `-c <key>=<value>` on one call, or " +
      (!opts?.chat && chatWrites(s) ? "the owner asks for it in their own `build` chat" : "leave it as it is: no chat may set this one, so say in your answer what needs it")
  // round 7: a remote retargeted at a clone of a lane, then `git pull --ff-only`, fast-forwarded `main` to the lane
  if (sub === "remote" && !opts?.chat && ["add", "set-url", "rename", "set-branches"].includes(s.pos[0]))
    return `\`git remote ${s.pos[0]}\` writes a remote: one aimed at a lane's copy fast-forwards \`main\` to it; fix: the owner asks for it in their own \`build\` chat`
  for (const set of sets) {
    const why = RULES[set]?.(sub, s, raw.slice(i + 1), { ...opts, moved, at })
    const back = set === "discard" && raw.slice(i + 1).some((x) => SETTINGS.test(x)) ? "; `.kit/kit.json` alone the coordinator brings back: `kit settings back`" : ""
    if (why) return set === "push" || why.includes("; fix: ") ? why : `${why}; fix: ${WAY[set]}${back}`
  }
  return ""
}

const SETTINGS = /(^|[\\/])\.kit[\\/]+kit\.json$/i
const WAY = {  // the way past each set, in one line
  lose: "keep the work first (`git stash` and a commit pass), change branch with `git switch <branch>`, drop a merged one " +
    "with `git branch -d`; what is left stays, and you name it in your answer",
  discard: "do it in your own lane, or in a scratch clone in the temp folder; in main it stays, and you name it in your answer",
  delete: "a builder deletes in its own lane; anyone in a scratch clone in the temp folder; a lane goes by the coordinator's `kit drop <id>`",
  hooks: "let the hook run and fix what it names",
  history: "rewrite only on your own lane's branch; `main` moves by `kit merge`, a lane goes by the coordinator's `kit drop <id>`",
}

// Deletes (roles.json `agent.delete_guard`): a builder removed its probe files and an uncommitted new file under `src/`
// (kit-trial-final split-2-b, 2026-12-17). A delete program passes only when each path it names is under `.work/` or
// the OS temp folder or the caller's own lane (the owner's own chat: also a plain one, no force and no recursion, in its
// checkout); `git rm`, `git worktree move|remove`, `find -delete`, an alias of a
// delete program and `[IO.File]::Delete` count too. Not read: an interpreter's own delete (`shutil.rmtree`).
const DELETERS = /^(rm|rmdir|rd|del|erase|remove-item|ri|unlink|shred)$/
// `.work/<x>` (relative, or inside an absolute path: a lane's `<main tree>/.work/<id>/`), the temp folder by its
// variable, `/tmp/`, or an absolute path through a `temp`/`tmp` folder; not `.work` whole, not a relative `src/temp/`
const TEMP = /^(\$env:(temp|tmp|localappdata[\\/]+temp)|%(temp|tmp|localappdata%[\\/]+temp)%?|\$\{?(tmpdir|temp|tmp)\}?)(?=[\\/]|$)/i
const SCRATCH = new RegExp("^((\\.[\\\\/])?\\.work[\\\\/]+[^\\\\/]|/tmp[\\\\/]" +
  `|${TEMP.source.slice(1)})` +
  "|^([a-z]:)?[\\\\/].*[\\\\/](\\.work[\\\\/]+[^\\\\/]|(temp|tmp)[\\\\/])", "i")
// `.work/kit` or `.work/vault` itself (the owner types notes there, and its own git lies in it), or a wildcard that takes one along
const KIT = /(^|\/)\.work\/((kit|vault)(\/|$)|(k(it?)?|v(a(u(lt?)?)?)?)?[*?[])/i
// a word that runs the next one on its own words or on piped paths: `bash -c rm x`, `xargs rm`, `% { ri $_ }`
const WRAPS = /^(xargs|parallel|timeout|nice|ionice|stdbuf|setsid|doas|wsl|%|foreach|foreach-object)$/

// a pwsh parameter whose value is no path (`-ErrorAction SilentlyContinue`); a pwsh drive that is no file (`Env:X`)
const VALUE_PARAM = new RegExp(`^-(${["erroraction", "ea", "warningaction", "wa", "informationaction", "ia",
  "errorvariable", "ev", "outvariable", "ov", "filter", "include", "exclude", "stream"].join("|")})$`, "i")
const CALM = /^-(-|[iv]|-verbose|verbose|path|literalpath|whatif)$/i  // the flags of a delete that force nothing
// options in another shape than a plain word: a splat (`@o`), bash's `{-r,-f}`, `$'-rf'` and `"$@"`; pwsh's own defaults
const HANDED = /^@|[{}]|\$(?![\w:])/, DEFAULTS = /PSDefaultParameterValues/i
const NOT_FILES = /^(env|variable|function|alias):/i
const HERE = /^(\(get-location\)\.path|\(pwd\)\.path|\$pwd(\.path)?|\.)$/i

// what sets `$x` past a plain `$x = <value>`: then no `$x` of this call is read
const setElse = (x) => new RegExp(`(^|[\\s;(|&])(set-variable|sv|new-variable|nv|set-item|si|read|param)\\s[^;\\n]*\\b${x}\\b|` +
  `\\[ref\\]\\s*\\$${x}\\b|-(outvariable|ov|pipelinevariable|pv|errorvariable|ev)\\s+\\+?${x}\\b|\\$\\{${x}\\}\\s*[-+*/?]*=|` +
  `\\$(script|global|local|private|using):${x}\\b|\\$${x}\\s*,\\s*\\$|,\\s*\\$${x}\\s*(,|=(?!=))`, "i")

export function literals(command) {
  // word -> its value: a word without a variable, or `$x`, `$x/more` whose `$x` this call sets once, before its first
  // use, to a plain string; null when it cannot be read
  const text = String(command ?? ""), got = Object.create(null)
  for (const m of text.matchAll(/\$((?:env:)?\w+)\s*([-+*/?]*)=(?!=)\s*([^;\n|)}]*)/gi)) {
    const name = m[1].toLowerCase(), r = m[3].trim()
    const v = /^"[^"$`]*"$|^'[^']*'$/.test(r) ? r.slice(1, -1) : null
    const first = text.search(new RegExp(`\\$\\{?${m[1]}\\b`, "i")) === m.index
    got[name] = name in got || m[2] || !first || setElse(m[1]).test(text) ? null : v
  }
  for (const [, name] of text.matchAll(/(?:foreach|for)\s*\(\s*\$(\w+)/gi)) got[name.toLowerCase()] = null
  return (w) => {
    if (!w) return null
    if (!isVar(w)) return String(w.v)
    const m = /^\$\{?((?:env:)?\w+)\}?((?:[\\/][^$(`%!]*)?)$/i.exec(String(w.v))
    const v = m && got[m[1].toLowerCase()]
    return v ? v + m[2] : null
  }
}

function assigned(text) {  // {name: value} for `$x = "lit"`, `$env:X = ...`, `$x = Join-Path <a> <b>` in one call
  const unq = (s) => s.trim().replace(/^(["'])(.*)\1$/, "$2")
  const got = {}
  for (const [, name, raw] of String(text).matchAll(/(?:^|[\s;&|('"])([A-Za-z_]\w*)=([^\s;|&=][^\s;|&]*)/g)) got[name.toLowerCase()] = unq(raw)  // bash's `d=/tmp/a`
  for (const [, name, raw] of String(text).matchAll(/\$((?:env:)?\w+)\s*=\s*([^;\n|]+)/gi)) {
    const j = /^join-path\s+(\S+)\s+(\S+)\s*$/i.exec(raw.trim())
    const at = (s) => got[s.slice(1).toLowerCase()] ?? s
    got[name.toLowerCase()] = j ? (HERE.test(at(j[1])) ? unq(j[2]) : `${unq(at(j[1]))}/${unq(j[2])}`) : unq(raw).replace(/^\$\w+(?=[\\/])/, at)  // `$w = "$d\win"`
  }
  for (const [, name] of String(text).matchAll(/\$((?:env:)?\w+)\s*[-+*/?]+=/g)) delete got[name.toLowerCase()]  // `$x += ..`
  return got
}

// a program in a quoted text that changes its folder unseen (`python -c "os.chdir(..); os.system('rm x')"`)
const AWAY = /chdir|cwd\s*=|workingdirectory/i
// a `cd` that may not run, with a call after it that runs anyway: `a && cd b; rm c`
const MAYBE_CD = /(&&|\|\|)\s*(cd|chdir|sl|set-location|pushd|push-location)\b[^;\n]*[;\n]/i
const UP = (p) => /(^|[\\/])\.\.([\\/]|$)/.test(p) || /(^|\/)\.\.(\/|$)/.test(flat(p))  // bash reads `.\./` as `../`

function unblock(seg) {  // a segment without the words that open a block: bash's `do rm x`, `then rm x`
  let i = 0
  while (seg[i + 1] && !seg[i].q && BLOCK.test(seg[i].v)) i++
  return seg.slice(i)
}

const named = (args) => args.filter((v, i) => v && !/^-/.test(v) && !/^\/[A-Za-z]$/.test(v) && !VALUE_PARAM.test(args[i - 1] ?? ""))  // the paths

const SAME = /^((\?|where|where-object|sort|sort-object)\b|\?|(select|select-object)\s+-(first|last|skip|skiplast)\b(?!.*-exp))/i  // a stage that hands on the files it gets

function deletes(text, val, at, depth = 0, ws = words(text)[0]) {
  // each delete call's paths as typed, as `calls` walks: a list with `dirs` (the folders it runs in, null when not
  // readable), `depth` and `deep` (it goes into folders). `at`: {dirs, stack}, moved along by each `cd`
  const out = []
  let seg = [], block = 0, listed = null  // `listed`: what the last `gci` names, and where it ends
  const piped = (s, args) => {  // `gci x | ri`, `gci x | ? { .. } | % { ri $_.FullName }`: a delete of what lies in `x`
    const way = listed && s[0].s !== undefined ? text.slice(listed.end, s[0].s) : "", each = /[|]\s*(%|foreach-object)\s*\{\s*$/i.test(way)
    const said = way.replace(/'[^']*'|"[^"]*"/g, ""), stages = (each ? said.replace(/[|][^|]*$/, "") : said).split("|").slice(1).map((x) => x.trim()).filter(Boolean)
    // only what hands the same files on: `gc`, `select -expand Target` or `% Name` make other paths of them, and so does `ls x | xargs rm`: bare names, for the folder the shell stands in
    const mine = /^\s*\|(?:[^;\n]|(?<=[|{]\s*)\n)*$/.test(way) && !listed.bare && !seg.some((w) => /^(xargs|parallel)$/.test(w.v)) && stages.every((x) => SAME.test(x))
    const all = () => listed.from.map((p) => `${p}/*`)
    return !mine ? args : each ? args.flatMap((v) => (/^\$_(\.(fullname|pspath))?$/i.test(v) ? all() : [v])) : args.length ? args : all()
  }
  const flush = () => {
    let [s] = program(unblock(seg))
    if (bisected(s)) [s] = program(s.slice(bisected(s)))
    for (let k = 0; k < 4 && s[0] && !s[0].q && (SHELLS.test(base(flat(s[0].v))) || WRAPS.test(base(flat(s[0].v)))); k++) {
      let i = 1
      while (s[i] && !s[i].q && (/^(--?\w|--$|\/\w[^/]*$|\d+[smhd]?$)/.test(String(s[i].v)) || /^-(s|-signal)$/.test(s[i - 1].v))) i++  // its flags (`/c`, `-n 1`, `-s KILL`)
      ;[s] = program(s.slice(i))
    }
    const name = s[0] ? base(flat(s[0].v)) : ""
    if (s[0] && (DELETERS.test(name) || at.alias?.has(name))) {  // a path keeps its `\`; flags (`-r`, `/q`) and a
      const args = s.slice(1).flatMap((w) => String(w.v).split(","))  // parameter's value dropped; `a,b` is two
      out.push(Object.assign(piped(s, named(args)),
      { dirs: at.dirs, depth, calm: named(args).length && name !== "shred" && DELETERS.test(name) && !at.alias?.has(name)
        && args.every((v) => !HANDED.test(v) && (!/^-|^\/[A-Za-z]$/.test(v) || CALM.test(v) || VALUE_PARAM.test(v))), deep: args.some((v) => /^(-rec|-[dfiv]*r[dfiv]*$|\/s$|--rec)/i.test(v)) }))
    }
    if (/^(get-childitem|gci|ls|dir|get-item|gi)$/.test(name)) {
      const from = named(s.slice(1).flatMap((w) => String(w.v).split(","))).filter((v) => !/^\d+$/.test(v))
      listed = { from: from.length ? from : ["."], end: s.at(-1).e, bare: s.some((w) => /^-n(a|am|ame)?$/i.test(w.v)) }
    }
    // `find <paths> -delete` or `-exec rm`: a delete of each place it starts from (none: `.`)
    if (name === "find" && s.some((w, k) => /^-delete$/.test(w.v) || (/^-(exec|execdir|ok|okdir)$/.test(w.v)
      && s[k + 1] && (DELETERS.test(base(flat(s[k + 1].v))) || at.alias?.has(base(flat(s[k + 1].v))))))) {
      const from = []
      for (const w of s.slice(1)) { if (/^[-(!]/.test(w.v)) break; from.push(String(w.v)) }
      out.push(Object.assign(from.length ? from : ["."], { dirs: at.dirs, depth, deep: true }))
    }
    // `git rm` and `git worktree move|remove`: a delete of the place they name, where the call runs (its `-C`)
    if (s[0] && gitName(s[0].v) === "") {
      let i = 1, dirs = at.dirs
      for (; s[i] && flat(s[i].v).startsWith("-"); i++) {
        const [f, ...v] = flat(s[i].v).split("=")
        if (f === "--git-dir" || f === "--work-tree") dirs = null
        if (!TAKES_NEXT.has(f) || v.length) continue
        if (f === "-C" && dirs) { const v = val(s[i + 1]); dirs = goes(dirs, v, "", at.win) }
        i++
      }
      const sub = flat(s[i]?.v ?? "").toLowerCase(), rest = s.slice(i + 1).map((w) => String(w.v))
      const pos = rest.filter((v) => !v.startsWith("-"))
      // `git rm` alone keeps uncommitted work (git refuses), so only `-f` can lose some; `--cached` only unstages
      if (sub === "rm" && !rest.includes("--cached") && rest.some((v) => /^-[a-z]*f[a-z]*$/i.test(v) || /^--f/.test(v)))
        out.push(Object.assign(pos, { dirs, depth, deep: rest.some((v) => /^-[a-z]*r/.test(v)) }))
      if (sub === "worktree" && ["move", "remove"].includes(pos[0]))
        out.push(Object.assign(pos.slice(1, 2), { dirs, depth, deep: true, tree: true }))
    }
    // `[IO.File]::Delete(<path>)`, `[System.IO.Directory]::Delete(<path>, $true)`, wherever it stands in the call
    for (const w of seg) {
      if (!/^\[(system\.)?io\.(file|directory)\]::delete\( \)$/i.test(String(w.v)) || !w.inner?.[0]?.[0]) continue
      out.push(Object.assign([String(w.inner[0][0].v).split(",")[0]], { dirs: at.dirs, depth, deep: true }))
    }
    if (seg.length) at.dirs = moved(Object.assign([...seg], { depth: depth + block - (at.base ?? 0) }), at.dirs, at.stack, (w) => (TEMP.test(w.v) ? full(w.v, val)?.[0] : val(w)), "", at.win)
    seg = []
  }
  for (const w of ws) {
    if (w === SEP || w.brace) { flush(); block += w.brace ?? 0; continue }
    for (const inner of w.inner ?? []) out.push(...deletes(text, val, at, depth + 1, inner))
    if (depth < 4 && w.q) for (const x of ran(w, text, w.here ? !feeds(seg, w) : kept(seg, w))) {
      const far = seg.some((y) => base(y.v) === "ssh")  // none of this machine's folders, so none in Windows' letters
      const sub = { ...at, stack: [], base: depth + 1, ...(far ? { win: false } : {}) }  // a script has a folder of its own (`bash -c "cd x && rm y"`); `iex "cd x"` moves this one
      out.push(...deletes(x.text, val, sub, depth + 1, x.ws).map((d) => Object.assign(d, { far: far || d.far })))
      if (sub.dirs !== at.dirs && !feeds(seg, { rest: "" })) at.dirs = null
    }
    seg.push(w)
  }
  flush()
  return out
}

function aliases(text) {  // the names this call gives a delete program: `Set-Alias zap Remove-Item`, `alias zap='rm -rf'`
  const got = new Set()
  for (const [, rest] of text.matchAll(/\b(?:set-alias|sal|new-alias|nal)\b([^;\n|]*)/gi)) {
    const [n, v] = rest.replace(/['"]/g, " ").split(/\s+/).filter((w, k, a) => w && !w.startsWith("-")
      && !/^-(option|scope|description)$/i.test(a[k - 1] ?? ""))
    if (n && v && DELETERS.test(base(v))) got.add(n.toLowerCase())
  }
  for (const [, n, v] of text.matchAll(/\b(?:alias|doskey)\s+([\w.-]+)=['"]?\s*([^\s'"]+)/gi))
    if (DELETERS.test(base(v))) got.add(n.toLowerCase())
  return got
}

// A path as Git Bash writes it, as Windows and this guard have it: `/c/x` is `c:/x`. null: any other that begins with `/` or `\`
// (`/tmp/../c/x`, `//c/x`, `/proc/cygdrive/c/x`): which folder that is, the shell alone knows
export function onDisk(p, win = process.platform === "win32") {
  if (!win || !/^[\\/]/.test(p)) return p
  const drive = /^\/[a-z](?=[\\/]|$)/i.test(p) && /^\/([a-z])(\/.*)?$/is.exec(posix.normalize(p.replace(/\\/g, "/")))
  return drive && drive[1].toLowerCase() === p[1].toLowerCase() ? `${drive[1]}:${drive[2] ?? "/"}` : null
}

// A folder that a tool is given (`workdir`): OpenCode reads `/c/x`, `/mnt/c/x` and `/cygdrive/c/x` as `c:/x` by itself
export const given = (p) => (process.platform === "win32" ? String(p).replace(/^[\\/](?:(?:mnt|cygdrive)[\\/])?([a-z])(?=[\\/]|$)/i, "$1:/") : String(p))

// `dirs`, each read against the one before, and the folder `to` behind them; null: not to be read. `from`: where the first one
// starts. In Git Bash a path can climb out of its drive, or out of the temp folder, which is `/tmp` there, and come
// down on any drive: `cd ../../../c/x`. A `$` is one of bash's own quotes (`$'\x2fc'`), as no variable is left here
export function goes(dirs, to, from = "", win = process.platform === "win32") {
  if (!dirs || !to || /\$/.test(to)) return null
  if (!win) return [...dirs, to]
  const at = onDisk(to, win)
  if (!at || /^[a-z]:(?![\\/])/i.test(at)) return null  // `c:x` hangs on the folder that the shell has on that drive
  if (win32.isAbsolute(at)) return [...dirs, at]
  const was = win32.resolve(from, ...dirs), out = (top) => win32.relative(top, was).startsWith("..") || win32.isAbsolute(win32.relative(top, was))
  const top = out(tmpdir()) ? win32.parse(was).root : tmpdir()
  return /^\.\.(\/|$)/.test(posix.normalize(`${win32.relative(top, was)}/${at}`.replace(/\\/g, "/").replace(/^\/+/, ""))) ? null : [...dirs, at]
}

function full(p, val) {  // [the path, is it absolute], or null when it cannot be read
  const temp = TEMP.exec(p)
  const v = temp ? tmpdir() + p.slice(temp[0].length) : val({ v: p, vars: /\$|\( \)/.test(p) })
  if (!v || /^~/.test(v) || (process.platform !== "win32" && v.includes("\\"))) return null
  return [onDisk(v) ?? v, /^([a-z]:)?[\\/]/i.test(v)]
}

export function deleteRefusal(command, opts = {}) {
  // "" when every delete in `command` names only paths under `.work/`, the temp folder or the caller's own lane; else
  // `delete-guard: <why>`. `opts.dirs`: the folders the call runs in; `opts.place(dirs, path, absolute, deep)` knows the
  // trees (`lane.mjs`): "own" passes, "closed" is refused even in `.work/` or temp, "" leaves it to the path's words;
  // `opts.plain(dirs, path, absolute)`: may a delete without force or recursion take it; `opts.tree(dirs, name)`: does
  // git read `name` as another worktree's last folders (`git worktree remove other`)
  const text = String(command ?? ""), vars = assigned(text), val = literals(text)
  const value = (p) => p.replace(/^\$((?:env:)?\w+)/i, (m, n) => vars[n.toLowerCase()] ?? m)
  for (const paths of deletes(text, val, { dirs: MAYBE_CD.test(text) ? null : opts.dirs ?? null, stack: [],
    alias: aliases(text) })) {
    const why = { kit: [], bad: [] }
    for (const long of paths) {
      const typed = long.replace(/^\\\\\?\\/, ""), p = value(typed)  // `\\?\C:\x`
      if (NOT_FILES.test(p)) continue
      const sure = full(typed, val), f = sure ?? full(p, val)  // a path put together (`Join-Path`) can close, never open
      const went = (paths.dirs ?? []).slice(1), cd = sure && !sure[1] && went.some((d) => isAbsolute(d))
        && (paths.far || existsSync(resolve(...went)))  // behind a `cd <full path>` in this call; where that folder is not there, the delete runs in this one
      const words = cd ? resolve(...went, f[0]).replace(tmpdir(), "/tmp").replace(/^[a-z]:\\tmp\\/i, "/tmp/") : f?.[1] && !TEMP.test(p) ? f[0] : p  // macOS: the temp folder's own path has no `temp` in it
      const place = paths.tree && opts.tree?.(paths.dirs, f?.[0] ?? p) ? "closed"
        : f && opts.place ? opts.place(paths.dirs, f[0], f[1], paths.deep) : ""
      const there = f && paths.dirs ? resolve(...paths.dirs, f[0]) : ""  // a call that begins in there, or went there by `cd`
      if ([p, words, there].some((x) => KIT.test(x.replace(/[\\/]+(\.[\\/]+)*/g, "/")))) why.kit.push(p)
      else if (sure && !(paths.depth && AWAY.test(text))
        && (place === "own" || (paths.calm && !DEFAULTS.test(text) && opts.plain?.(paths.dirs, f[0], f[1])))) continue
      else if (place === "closed" || !SCRATCH.test(words) || UP(words)) why.bad.push(p)
    }
    if (why.kit.length) return `delete-guard: \`.work/kit/\` holds the kit's own records, \`.work/vault/\` the owner's notes with their history (${why.kit.join(" ")}): no role ` +
      "deletes there; name one batch's folder, `.work/<id>/`."
    if (!paths.length || why.bad.length)
      return `delete-guard: no delete outside \`.work/\`, the temp folder and a builder's own lane ` +
        `(${why.bad.join(" ") || "no path named"}): a probe lives in \`.work/<id>/\`; a builder deletes in its own ` +
        "lane, a reviewer in a scratch clone in the temp folder; a lane goes by the coordinator's `kit drop <id>`; " +
        (opts.plain ? "in this chat a delete with no force and no recursion passes, but for a guard's own file; " : "") +
        "a link's target, a linked folder and what holds one stay; a `$variable` path is read only when this call " +
        "assigns it a literal or a `Join-Path`."
  }
  return ""
}

// commit's long options that take the next word (`--message <m>`): not a path
const COMMIT_LONG_VALUE = new Set(["--message", "--file", "--author", "--date", "--reuse-message", "--reedit-message",
  "--fixup", "--squash", "--cleanup", "--template", "--trailer", "--pathspec-from-file", "--gpg-sign"])

// a call that moves the shell's folder for the calls after it, in either shell's spelling
const CD = /^(cd|chdir|sl|set-location|pushd|push-location|popd|pop-location)$/

// git told the tree by a variable instead of the folder it runs in (`GIT_DIR=x git`, `$env:GIT_DIR = x`), or its folder by
// another word than `cd`: `env -C x git`, and `CDPATH`, where `cd x` looks for `x` first
const TREE_ENV = /\bCDPATH\s*=|\benv(\.exe)?(\s+(-u\s+\S+|-\S+|\w+=("[^"]*"|'[^']*'|\S*)))*?\s+(-[a-z0]*C|--c[a-z]*)(?=[\s='"./\\~$]|$)|\bGIT_(DIR|WORK_TREE|COMMON_DIR|INDEX_FILE)\s*=|env:GIT_(DIR|WORK_TREE|COMMON_DIR|INDEX_FILE)\b/i

function moved(seg, dirs, stack, val, from, win) {  // the folders after `seg`, each read against the one before; null: not readable
  const name = base(flat(seg[0]?.v ?? ""))
  // a cd not first in its call: inside a block (`if (..) { cd x }`, `try { cd x; ...`, bash's `then cd x`; `words`
  // drops the braces): not read
  if (seg.some((w, k) => k && !w.q && CD.test(base(flat(w.v))))) return null
  if (!CD.test(name) || !dirs) return dirs
  if (/^(popd|pop-location)$/.test(name)) return seg.depth ? null : stack.pop() ?? null
  const args = seg.slice(1).filter((w) => w.q || !/^-/.test(w.v))  // `-Path`, `-LiteralPath`, bash's `-P`
  const to = args[0]
  // a variable, a `( )`, `~`, `-` (none left: no argument), or a cd inside `( )` or a quoted script: not read
  if (seg.depth || args.length !== 1 || /^~/.test(to.v)) return null
  const there = val ? val(to) : to.vars ? null : String(to.v)
  if (!there) return null
  if (/^(pushd|push-location)$/.test(name)) stack.push(dirs)
  return goes(dirs, there, from, win)
}

// what stands before a `cd` and makes no folder for it: programs that show, read or delete, and git calls (the
// second line writes files, but only in the tree the shell stands in, and that one is on the same branch in every folder)
const NO_FOLDER = /^((!|-not)?(\( \))?|exit|return|true|false|pwd|ls|dir|cat|gc|gci|rm|del|ri|sleep|clear|cls|test|\[|touch|set-content|add-content|(get|test|out)-\w+|start-sleep|remove-item)$/
const GIT_NO_FOLDER = new RegExp("^(add|stage|commit|status|log|diff|show|branch|fetch|push|tag|config|remote|rev-parse|rev-list|ls-files|reflog|blame|" +
  "switch|checkout|restore|reset|pull|merge|rebase|cherry-pick|revert|am|apply|stash|rm|mv)$")
const NEVER_FOLDER = /^(add|stage|commit|status|log|diff|show|branch|fetch|push|tag|config|remote|rev-parse|rev-list|ls-files|reflog|blame)$/  // nor in the tree a `-C` names
const FOLDER = /^(mkdir|md|new-item|ni)$/  // one of these makes a plain folder: it belongs to the tree it lies in

function stages(sub, args) {  // the paths this git call puts in the index, [] for any file, null for none
  const s = shape(sub, args)
  if (["add", "stage", "rm", "mv"].includes(sub)) return has(s, "--pathspec-from-file") ? [] : s.pos
  if (sub === "checkout" && s.pos.length > 1 && args[0] !== "--") return s.pos.slice(1)  // out of a commit
  if (sub === "restore" && (s.short.has("s") || has(s, "--source", 4)) && (s.short.has("S") || has(s, "--staged", 4))) return []
  if (sub === "apply" && (s.short.has("3") || ["--index", "--cached", "--3way"].some((n) => has(s, n)))) return []
  return ["read-tree", "update-index"].includes(sub) || (sub === "stash" && has(s, "--index", 4)) ? [] : null
}

export function commits(command, near, from) {
  // each `git commit` in `command`: {dirs, all: `-a`/`--all`/`--pathspec-from-file`, paths: its pathspec as typed};
  // `blind`: its `-C` cannot be read; `dirs`: the folders it runs in, each read against the one
  // before (a literal `cd`, `Set-Location` or `pushd`
  // before it in the call, then its `-C`), null when one of them cannot be read. The list's `adds`: each
  // `git add <pathspec>`'s {dirs, paths}, null when another call may stage anything; `merges`: each `git merge`'s
  // or `pull`'s {dirs, pull, ff: `--ff-only` last of the fast-forward options, stop: `--abort`, `--quit`,
  // `--continue` or `--skip`, revs: its positionals}; `moves`: each other call that can move a branch (MOVES) as
  // {dirs, sub, stop, pos, dd, up: a `branch` that sets an upstream}. `went` on all three: each earlier call that puts
  // a folder on another branch, {dirs, tree: a new worktree, to: the name typed, "" a new one or none, null unread}. A path keeps its `\` (`a\B.md`). `--git-dir`, `--work-tree` or a `GIT_DIR`-like
  // variable: dirs null. `near(dirs)`: "" when that folder is there, else the nearest one above it that is. A `cd` into a
  // folder that is not there, and that no call before it can have made, fails, and what follows runs where the shell stood;
  // the list's `gone`: the first such folder. One that `mkdir` made is read as the folder above it (`fresh`: as typed).
  // `named` on a commit: what the calls before it stage, {dirs, paths} each, null: any file. The list's `writes`: a
  // program in the call may write, so git cannot say yet which files the commit takes. `from`: the folder the call starts in
  const out = []
  const merges = []
  const moves = []
  const others = []
  const went = [], named = []
  let adds = []
  let cwd = TREE_ENV.test(String(command ?? "")) ? null : [], stack = [], seen = 0
  const val = literals(command ?? "")
  const all = calls(String(command ?? ""), 0, undefined, others)
  let made = 0, gone = ""  // `made`: a call so far can have made 1: a plain folder, 2: a repository, or not known what
  const step = (seg) => {
    const name = base(flat((seg.find((w) => w.q || !BLOCK.test(w.v)) ?? { v: "( )" }).v)), was = cwd, held = stack.length
    cwd = moved(seg, cwd, stack, val, from)
    if (!CD.test(name)) { if (!NO_FOLDER.test(name) && !SHOWS.test(name) && !READS.test(name))
      made = Math.max(made, FOLDER.test(name) && !seg.some((w) => /^(junction|symboliclink)$/i.test(w.v)) ? 1 : 2); return }
    if (!near || !was || !cwd || made || /^pop/.test(name) || !near(cwd)) return
    gone ||= cwd.at(-1)
    cwd = was
    if (held) stack.length = held  // else a `popd` behind it finds nothing to go back to and stays here as well
  }
  all.forEach((argv, j) => {
    for (; seen < others.length && others[seen].at <= j; seen++) step(others[seen])
    if (argv.why) { adds = null; made = 2; return }
    const raw = argv.map((w) => flat(w.v))
    const lit = argv.map((w) => String(w.v))
    let i = 0
    const at = []  // each `-C`, read against the one before (`-C a -C b` is `a/b`)
    let elsewhere = false, blind = false
    for (; i < raw.length && raw[i].startsWith("-"); i++) {
      const [name, ...rest] = raw[i].split("=")
      if (!TAKES_NEXT.has(name)) continue
      const value = rest.length ? lit[i].slice(lit[i].indexOf("=") + 1) : lit[++i]
      if (name === "-C" && value) {
        const v = rest.length ? null : val(argv[i])
        const to = v === null || /^~/.test(v) ? null : goes([...cwd ?? [], ...at], v, from)
        if (to) at.push(to.at(-1))
        else blind = true
      }
      if (name === "--git-dir" || name === "--work-tree") elsewhere = true
    }
    const typed = !elsewhere && cwd && [...cwd, ...at]
    const sub = (raw[i] ?? "").toLowerCase()
    if (!NEVER_FOLDER.test(sub)) made = GIT_NO_FOLDER.test(sub) ? made || +(!typed || at.length > 0) : 2
    const above = made === 1 && typed && near?.(typed), dirs = above ? [above] : typed
    const read = argv.slice(i + 1).map((w) => val(w) ?? String(w.v))
    const staged = stages(sub, read)
    if (staged) named.push(typed && !blind && staged.length ? { dirs: typed, paths: staged } : null)
    if (sub === "add" || sub === "stage") {
      const s = shape("add", lit.slice(i + 1))
      if (!s.pos.length || !dirs || has(s, "--pathspec-from-file")) adds = null
      else adds?.push({ dirs: typed, paths: s.pos })
      return
    }
    const tree = sub === "worktree" && raw[i + 1] === "add"
    if (tree || sub === "switch" || sub === "checkout") {
      const args = argv.slice(i + 1).map((w) => val(w) ?? "$").filter((_, k, all) => !/^--(conflict|reason)$/.test(all[k - 1]))  // no option's value
      const s = shape(sub, args), pos = tree ? s.pos.slice(2) : s.pos
      const own = anyShort(s, "bBcCd") || ["--create", "--force-create", "--orphan", "--detach"].some((n) => has(s, n))
      const b = tree ? args.findIndex((a) => /^-[a-z]*B/.test(a)) : -1  // `worktree add -B main`: `main` itself, not a new one
      const put = b < 0 ? "" : args[b].replace(/^-[a-z]*B/, "") || (args[b + 1] ?? "")
      const to = own ? (put === "$" || isMain(put) ? put : "") : pos[0] ?? (tree ? base(s.pos[1] ?? "") : null)
      if (tree || own || (pos.length === 1 && (!s.dd || sub === "switch" || args.at(-1) === "--")))  // else files are checked out
        went.push({ dirs: dirs && !blind ? (tree ? goes(dirs, s.pos[1], from) : [...dirs]) : null, tree, to: to === "$" ? null : flat(to) })
    }
    const stop = (s) => ["--abort", "--quit", "--continue", "--skip"].some((n) => has(s, n, 6))
    if (sub === "merge" || sub === "pull") {
      const s = shape(sub, raw.slice(i + 1))
      const ff = s.long.filter((l) => l === "--ff" || (l.length >= 5 && ["--no-ff", "--ff-only"].some((n) => n.startsWith(l))))
      merges.push({ dirs, blind, pull: sub === "pull", ff: !!ff.at(-1)?.startsWith("--ff-"), stop: stop(s), revs: s.pos, went: [...went] })
    }
    if (MOVES.has(sub)) {
      const s = shape(sub, raw.slice(i + 1))
      const up = sub === "branch" && (s.short.has("u") || has(s, "--set-upstream-to", 5) || has(s, "--track", 4))
      moves.push({ dirs, blind, sub, stop: stop(s), pos: s.pos, dd: s.dd, up, went: [...went] })
    }
    if (sub !== "commit") { adds = null; return }
    const args = []
    for (let k = i + 1; k < lit.length; k++) {
      args.push(lit[k])
      if (raw[k] === "--") { args.push(...lit.slice(k + 1)); break }
      if (COMMIT_LONG_VALUE.has(raw[k])) k++  // its value
    }
    const s = shape("commit", args)
    out.push({ dirs, fresh: above && typed, blind, all: s.short.has("a") || has(s, "--all") || has(s, "--pathspec-from-file", 11), paths: s.pos, went: [...went], named: [...named] })
  })
  return Object.assign(out, { writes: !onlyReads(String(command ?? "")), adds: others.some((o) => !CD.test(base(flat(o[0]?.v ?? "")))) ? null : adds, merges, moves, gone })
}

// the calls besides `merge`, `pull` and `commit` that move `main` (kit-trial-fixes-3 review: a builder's way round the
// fast-forward rule): on it, a pick, rebase, revert, patch or reset; from any tree, a push or fetch into it or into a
// remote-tracking ref, a `branch -u` on it (fixes-5 review: both moved its upstream) (`update-ref`: the `discard` set)
const MOVES = new Set(["cherry-pick", "rebase", "revert", "am", "reset", "push", "fetch", "branch"])

// a call that changes folder or names another repository anywhere (an `env`, a `GIT_DIR`-like variable); read on the
// text as typed and with the shells' quotes and escapes dropped (`'cd'`, `export GIT_\DIR=`, `--g\it-dir`)
const ELSEWHERE = /(^|[;&|(\s])(cd|pushd|chdir|set-location|sl|env)(\s|$)|\bGIT_(DIR|WORK_TREE|COMMON_DIR)\b|--(git-dir|work-tree)\b/i

// the word `git`, or two variables told a tree (`& $g $s -C <dir> --hard`)
export const mayGit = (text) => /git/i.test(String(text).replace(/[`^\\'"]/g, "")) ||
  /[$%][\w:{}%]+\s+[$%][\w:{}%]+\s+(-C|--git-dir|--work-tree)(\s|=)/.test(String(text))

export function refusal(command, sets, opts = {}) {
  // "" when every git call in `command` passes `sets`; else `git-guard: <why>`; `opts.pushAllow`: see kitSets;
  // `opts.moved`: the call runs outside the project's repository (another `workdir`); `opts.dirs`: the folders it runs
  // in; `opts.own(dirs)`: is that a tree where this role may undo
  const text = String(command ?? "")
  const bare = text.replace(/[`^\\'"]/g, "")
  if (!mayGit(text)) return ""
  if (sets.includes("hooks") && hooksOff(text)) return hooksOff(text)
  const others = [], stack = [], val = literals(text)
  let cwd = TREE_ENV.test(text) || TREE_ENV.test(bare) || MAYBE_CD.test(text) ? null : opts.dirs ?? null, seen = 0
  for (const [j, argv] of calls(text, 0, undefined, others).entries()) {
    for (; seen < others.length && others[seen].at <= j; seen++) cwd = moved(others[seen], cwd, stack, val)
    let dirs = argv.depth && AWAY.test(text) ? null : cwd
    for (let k = 0; dirs && !argv.why && k < argv.length && flat(argv[k].v).startsWith("-"); k++) {
      const f = flat(argv[k].v)
      if (/^--(git-dir|work-tree)/.test(f)) dirs = null
      else if (f === "-C") {
        const v = val(argv[++k])
        dirs = !v || /^~/.test(v) ? null : goes(dirs, v)
      } else if (TAKES_NEXT.has(f)) k++
    }
    const why = check(argv, sets, { ...opts, dirs, moved: opts.moved || ELSEWHERE.test(text) || ELSEWHERE.test(bare) })
    if (why) return `git-guard: ${why}.`
  }
  return ""
}

export { base, flat, full, MAYBE_CD, moved, program, SEP, SHELLS }
