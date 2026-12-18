// The matcher of the plugin `.opencode/plugins/relpath-guard.js`: on Windows, .NET's `[IO.File]::*` and
// `[IO.Directory]::*` (also `[System.IO.*]`) read a relative path against the process folder, the folder the shell
// started in (the main tree), not pwsh's `cd` location; in the source project five lane writes landed in main's tree so.
// So do `[IO.Path]::GetFullPath('x')` (one argument) and a new `FileInfo`, `DirectoryInfo`, `StreamWriter`,
// `StreamReader` or `FileStream` (`::new(...)`, `New-Object`).
// `relative` names each non-rooted literal path such a call gets: a quoted path, or a `$name` this command set to one.
// Rooted (`C:\`, `C:/`, `\\`, `\`), a double-quoted path starting with `$` (`"$PWD\x"`), `(Join-Path ...)` or a
// variable set elsewhere passes: what this cannot read, it lets through. A call that is only text (in a string, a
// here-string or a comment: a commit message, a file's body) passes; a child `pwsh -Command "..."` starts in pwsh's
// location anyway. Pure, synchronous, no file read.

const ANY = /IO\.(?:File|Directory|Stream|Path)/i
const MADE = "FileInfo|DirectoryInfo|StreamWriter|StreamReader|FileStream" // types whose constructor takes a path
const CALL = new RegExp(String.raw`\[\s*(?:System\.)?IO\.(File|Directory|${MADE}|Path)\s*\]\s*::\s*(\w+)\s*\(`, "gi")
const NEW = new RegExp(
  String.raw`\bNew-Object\s+(?:-TypeName\s+)?(?:System\.)?IO\.(?:${MADE})\b\s*(?:-ArgumentList\s*)?(\(?)`, "gi")
const TOKEN = /^('(?:[^']|'')*'|"(?:[^"`]|`.|"")*"|\$[\w:]+)/ // `New-Object`'s first argument without brackets
const ASSIGN = /\$([\w:]+)\s*=(?!=)/g
const SET_LIT = /^\s*('(?:[^']|'')*'|"(?:[^"`]|`.|"")*")\s*(?:$|[;\r\n|}])/ // `$f = '...'` alone, to the statement's end
const ROOTED = /^(?:[A-Za-z]:[\\/]|[\\/])/
const PATHS = { copy: [0, 1], move: [0, 1], replace: [0, 1, 2] } // which arguments are paths; any other call: the first

/** Which arguments of `[IO.<type>]::<method>(list)` are paths read against the process folder. */
function paths(type, method, list) {
  const [t, m] = [type.toLowerCase(), method.toLowerCase()]
  if (t === "file" || t === "directory") return PATHS[m] ?? [0]
  if (t === "path") return m === "getfullpath" && list.length === 1 ? [0] : [] // a 2nd argument: its base
  return m === "new" ? [0] : []
}

/** The spans `[start, end)` of `s` that are only text: quoted strings, here-strings and comments. */
function textSpans(s) {
  const spans = []
  for (let i = 0; i < s.length; i++) {
    const c = s[i], start = i
    if (c === "@" && (s[i + 1] === "'" || s[i + 1] === '"') && /^[ \t]*\r?\n/.test(s.slice(i + 2))) {
      const close = new RegExp(`\\n[ \\t]*${s[i + 1]}@`, "g")
      close.lastIndex = i + 2
      const m = close.exec(s)
      i = m ? m.index + m[0].length - 1 : s.length
    } else if (c === "'" || c === '"') {
      for (i++; i < s.length; i++) {
        if (c === '"' && s[i] === "`") i++
        else if (s[i] === c) {
          if (s[i + 1] === c) i++
          else break
        }
      }
    } else if (c === "<" && s[i + 1] === "#") {
      const end = s.indexOf("#>", i + 2)
      i = end < 0 ? s.length : end + 1
    } else if (c === "#" && (i === 0 || /[\s;]/.test(s[i - 1]))) {
      const end = s.indexOf("\n", i)
      i = end < 0 ? s.length : end - 1
    } else continue
    spans.push([start, i + 1])
  }
  return spans
}

/** The arguments of a call whose `(` ends before `i`, each trimmed, up to its `)`; quotes and brackets kept whole. */
function args(s, i) {
  const out = []
  let depth = 0, start = i, q = null
  for (; i < s.length; i++) {
    const c = s[i]
    if (q) {
      if (c === "`" && q === '"') i++
      else if (c === q) {
        if (s[i + 1] === q) i++
        else q = null
      }
    } else if (c === "'" || c === '"') q = c
    else if ("([{".includes(c)) depth++
    else if (")]}".includes(c)) {
      if (depth === 0) break
      depth--
    } else if (c === "," && depth === 0) {
      out.push(s.slice(start, i).trim())
      start = i + 1
    }
  }
  out.push(s.slice(start, i).trim())
  return out
}

/** One argument: `{ lit }` a quoted string (`expand` in double quotes), `{ name }` a bare variable, else `{}`. */
function kind(raw) {
  let m = /^'((?:[^']|'')*)'$/.exec(raw)
  if (m) return { lit: m[1].replace(/''/g, "'"), expand: false }
  m = /^"((?:[^"`]|`.|"")*)"$/.exec(raw)
  if (m) return { lit: m[1], expand: true }
  m = /^\$([\w:]+)$/.exec(raw)
  return m ? { name: m[1].toLowerCase() } : {}
}

const relativeLit = (k) => k.lit !== undefined && k.lit !== "" && !(k.expand && k.lit.startsWith("$")) && !ROOTED.test(k.lit)

/** What `$name` was last set to before `at` in this command (`{}` when set to anything but a quoted string, or never). */
function setTo(command, name, at, text) {
  let last = {}
  for (const m of command.matchAll(ASSIGN)) {
    if (m.index >= at) break
    if (m[1].toLowerCase() !== name || text(m.index)) continue
    const q = SET_LIT.exec(command.slice(m.index + m[0].length))
    last = q ? kind(q[1]) : {}
  }
  return last
}

/** Each `{ call, path }`: a call in `command`'s code (the header's list) handed a non-rooted literal path. */
export function relative(command) {
  const hits = []
  if (typeof command !== "string" || !ANY.test(command)) return hits
  const spans = textSpans(command)
  const text = (i) => spans.some(([a, b]) => a <= i && i < b)
  const check = (at, call, list, ns) => {
    for (const n of ns) {
      let k = kind(list[n] ?? "")
      if (k.name) k = setTo(command, k.name, at, text)
      if (relativeLit(k)) hits.push({ call, path: k.lit })
    }
  }
  for (const m of command.matchAll(CALL)) {
    if (text(m.index)) continue
    const list = args(command, m.index + m[0].length)
    check(m.index, m[0].replace(/\s*\($/, "").replace(/\s+/g, ""), list, paths(m[1], m[2], list))
  }
  for (const m of command.matchAll(NEW)) {
    if (text(m.index)) continue
    const end = m.index + m[0].length
    const list = m[1] ? args(command, end) : [TOKEN.exec(command.slice(end))?.[1] ?? ""]
    check(m.index, m[0].replace(/\s*(?:-ArgumentList\s*)?\(?$/i, "").replace(/\s+/g, " "), list, [0])
  }
  return hits
}

/** The refusal: the first hit, its fix, the rest by path. */
export function refusal(hits) {
  const [h, ...more] = hits
  const also = more.length ? `; also ${more.map((x) => `'${x.path}'`).join(", ")}` : ""
  return `relpath-guard: ${h.call} reads '${h.path}' against the shell's start folder (the main tree), not pwsh's ` +
    `\`cd\` location${also}; fix: an absolute path, or (Join-Path $PWD '${h.path}')`
}
