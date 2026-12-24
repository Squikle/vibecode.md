// outside: what no git rule sees. For one tool call: what would leave this machine, a secret shown, a guard's own
// file changed in the main checkout, a file changed that says what an agent may do, a lane removed over a link, a `kit` command that is another role's, and what a
// role's `deny` names. It reads parsed command words (`words` of `git_argv.mjs`); a quoted text counts only where a
// shell runs it. It stops slips, not intent: a script, a variable that holds the program, or a new spelling gets through.
import { existsSync, lstatSync, readFileSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, isAbsolute, join, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { base, flat, full, literals, MAYBE_CD, moved, program, SEP, SHELLS, words } from "./git_argv.mjs"
import { real } from "./lane.mjs"
import { branchOf, mainTree, root as rootOf } from "./root.mjs"

const gate = (why, fix) => `gate: ${why}; fix: ${fix}`
const HIS = "the owner does it himself, or asks for it in his own chat"

// --- the calls of a command -----------------------------------------------------------------------------------------

const RUNS_TEXT = /^(iex|invoke-expression|eval|wsl|ssh|xargs)$/  // besides the shells: a quoted word of theirs runs
const BEFORE = /^(npx|pnpx|bunx|uvx|xargs|&|--no|--yes|-y|do|then|else)$/i  // stands before the program it runs

function runner(s) {  // how many words stand before the program that `python -m`, `uv run` or `npm exec` runs
  const prog = base(flat(s[0].v)), dash = (w) => !!w && String(w.v).startsWith("-")
  let k = 1
  if (/^(python[\d.]*|py)$/.test(prog)) {
    while (dash(s[k]) && s[k].v !== "-m") k += /^-[XW]$/.test(s[k].v) ? 2 : 1  // `-X utf8`
    return s[k]?.v === "-m" ? k + 1 : 0
  }
  if (!(/^(uv|pipx)$/.test(prog) && s[1]?.v === "run") && !(/^(npm|pnpm|yarn|bun)$/.test(prog) && /^(exec|dlx|x)$/.test(s[1]?.v))) return BEFORE.test(s[0].v) ? 1 : 0
  for (k = 2; dash(s[k]); k++) if (/^--?(with|python|p|package|spec)$/.test(s[k].v)) k++
  return k
}

const STARTS = /^(start-process|saps|start)$/

function started(args) {  // the program line of a `Start-Process`
  const at = (w, k) => (k && !args[k - 1].q ? String(args[k - 1].v) : "")  // the parameter it belongs to
  const mine = args.filter((w, k) => (w.q || !/^([-/]|$)/.test(w.v)) && !/^-(wo|wi|v|r|c|e)/i.test(at(w, k)))
  const file = mine.find((w) => /^-(f|pa)/i.test(at(w, args.indexOf(w)))) ?? mine[0]
  return [file, ...mine.filter((w) => w !== file)].flatMap((w) => (w?.inner?.length ? w.inner.flat() : [w])).map((w) => String(w?.v ?? "").replace(/,/g, " ")).join(" ")
}

function segments(text) {
  // every simple call, in order: its words, with `text` (what they stand in), `depth` (of `( )`, blocks and quoted
  // scripts), `paren` (inside a `( )`: its value is used, not shown), `prog` and `args` (runners and assignments off)
  const out = []
  let far = false  // behind `ssh`: another machine's folders
  const walk = (ws, from, depth, paren) => {
    let seg = [], block = 0
    const flush = () => {
      if (!seg.length) return
      let s = program(seg)[0]
      for (let k; s[1] && (k = runner(s)) && s[k];) s = program(s.slice(k))[0]
      const prog = s[0] ? base(flat(s[0].v)) || base(s[0].v) : "", runs = SHELLS.test(prog) || RUNS_TEXT.test(prog), near = far
      far ||= prog === "ssh"
      for (const w of seg) {
        for (const inner of w.inner ?? []) walk(inner, from, depth + 1, true)
        if (depth > 4 || !w.q) continue
        if (runs) walk(words(w.v)[0], w.v, depth + 1, false)
        else if (w.sub) for (const x of words(w.v)[0]) for (const inner of x.inner ?? []) walk(inner, w.v, depth + 1, true)
      }
      out.push(Object.assign(seg, { text: from, depth: depth + block, paren, prog, args: s.slice(1), far: near }))
      // a shell's `-c`, or `ssh <host>`, with the words of its call bare behind it
      const at = SHELLS.test(prog) ? s.findIndex((w) => /^(-\w*c|-com\w*|\/[ck])$/i.test(w.v)) : prog === "ssh" ? s.findIndex((w, i) => i && !/^-/.test(w.v)) : -1
      if (at > 0 && s[at + 1] && !s[at + 1].q && depth <= 4) walk(s.slice(at + 1), from, depth + 1, false)
      const k = seg.findIndex((w) => !w.q && STARTS.test(base(flat(w.v))))  // `program` takes `start` off as a runner
      const line = k >= 0 && k <= seg.length - s.length && depth <= 4 ? started(seg.slice(k + 1)) : ""
      if (line) walk(words(line)[0], line, depth + 1, false)
      seg = [], far = near
    }
    for (const w of ws) {
      if (w === SEP || w.brace) { flush(); block += w.brace ?? 0 } else seg.push(w)
    }
    flush()
    if (ws.to) out.push(Object.assign([], { text: from, depth, paren, prog: "", args: [], to: ws.to }))
  }
  walk(words(text)[0], text, 0, false)
  return out
}

const typed = (args) => args.map((w) => String(w.v))
const plain = (args) => typed(args).filter((v) => !v.startsWith("-"))
const isParam = (v, name, least = 3) => {  // pwsh takes any unique start of a parameter's name, `-Method:Post` too
  const p = v.split(":")[0].toLowerCase()
  return p.length >= least && `-${name}`.startsWith(p)
}

// --- what leaves this machine ---------------------------------------------------------------------------------------

const PUBLISH = { npm: ["publish"], pnpm: ["publish"], yarn: ["publish"], bun: ["publish"], uv: ["publish"], cargo: ["publish"],
  twine: ["upload"], hf: ["upload", "upload-large-folder"], "huggingface-cli": ["upload", "upload-large-folder"] }
const GH = { pr: /^(create|comment|review|merge|edit|ready|reopen|close)$/, issue: /^(create|comment|edit|close|reopen|delete)$/,
  release: /^(create|upload|edit|delete)$/, gist: /^(create|edit|delete)$/, repo: /^(create|delete|edit|rename|fork|sync)$/,
  workflow: /^run$/, run: /^(rerun|cancel|delete)$/ }
const LOCAL = /^(https?:\/\/)?([^/@\\\s]*@)?(localhost|127\.0\.0\.1|\[::1\]|::1)(:[^/@\\]*)?([/?#]|$)/i
const TALKS = /^(https?:\/\/)?[^/?#]*(\/[^/?#]+)*\/(session|tui|prompt)([/?#]|$)/i  // the OpenCode server's own paths, on any port
const SENDS = /^(post|put|patch|delete)$/i
const CURL_VALUE = "AbcCdDeEFHKmoPQrtTuUwxXyYz"  // curl's short options that take a value

function curl(args) {  // [does it send, its addresses]
  const at = []
  let sends = false, get = false
  for (let k = 0; k < args.length; k++) {
    const v = String(args[k].v), next = () => args[++k]
    if (/^--/.test(v)) {
      const [name, value] = v.split(/=(.*)/s)
      if (/^--(data|form|json|upload-file|post-|body-)/.test(name)) { sends = true; if (value === undefined) k++ }
      else if (/^--(request|method)$/.test(name)) sends ||= SENDS.test(value ?? next()?.v ?? "")
      else if (name === "--url") at.push(value === undefined ? next() : { v: value })
      else if (name === "--get") get = true
      else if (/^--(header|user|user-agent|output|cookie|cookie-jar|max-time|connect-timeout|write-out|retry|proxy|referer|config|cacert|cert|key)$/.test(name)
        && value === undefined) k++
      continue
    }
    if (!/^-./.test(v)) { at.push(args[k]); continue }
    for (let i = 1; i < v.length; i++) {
      if (v[i] === "G") get = true
      if (!CURL_VALUE.includes(v[i])) continue
      const value = v.slice(i + 1) || String(next()?.v ?? "")
      if ("dFT".includes(v[i])) sends = true
      if (v[i] === "X") sends ||= SENDS.test(value)
      break
    }
  }
  return [sends && !(get && !args.some((w) => /^(-X|--request|-F|-T)/.test(w.v))), at]
}

function invoke(args) {  // the same for Invoke-RestMethod and Invoke-WebRequest
  const at = [], loose = []
  let sends = false
  for (let k = 0; k < args.length; k++) {
    const v = String(args[k].v), own = v.includes(":") ? { ...args[k], v: v.slice(v.indexOf(":") + 1) } : null
    if (!/^-[a-z]/i.test(v)) { loose.push(args[k]); continue }
    const value = () => (own && own.v ? own : args[++k])
    if (isParam(v, "method") || isParam(v, "custommethod", 4)) sends ||= !/^(get|head|options)$/i.test(value()?.v ?? "")
    else if (isParam(v, "body", 2) || isParam(v, "infile", 4) || isParam(v, "form", 4)) { sends = true; value() }
    else if (isParam(v, "uri", 2)) at.push(value())
    else if (!/^-(use|skip|disable|allow|pass|resume|no|follow|preserve)/i.test(v)) value()
  }
  return [sends, at.length ? at : loose.slice(0, 1)]
}

const COMMANDS = /^(run|run-script|exec|x|dlx|view|info|show|install|i|add|ci|test|t|start|search|docs|help|pack|version|build|sync|download)$/i

function publishes(s) {  // the publishing word, when it is the program's command: a word behind an option may be that option's value
  for (let k = 0; k < s.args.length; k++) {
    const v = String(s.args[k].v), before = String(s.args[k - 1]?.v ?? "")
    if (/^[-+]/.test(v)) continue
    if (PUBLISH[s.prog].includes(v)) return v
    if (COMMANDS.test(v) || !(/^-[^=]*$/.test(before) || (s.prog === "yarn" && (/^(workspace|npm)$/.test(v) || before === "workspace")))) return ""
  }
  return ""
}

function leaves(s, val, coordinator) {
  const args = typed(s.args), [a, b] = plain(s.args.filter((w, k, all) => s.prog !== "gh" || !/^(-R|--repo)$/.test(all[k - 1]?.v)))
  if (args.includes("--help")) return ""
  const out = PUBLISH[s.prog] ? publishes(s) : ""
  if (out) return gate(`\`${s.prog} ${out}\` publishes`, HIS)
  if (s.prog === "gh") {
    if (coordinator && a === "pr" && b === "close") return ""
    if (GH[a]?.test(b ?? "")) return gate(`\`gh ${a} ${b}\` writes on GitHub`, HIS)
    if (a === "api" && args.some((v) => /^-[a-zA-Z]*[fFX]|^--(field|raw-field|method|input)\b/.test(v)))
      return gate("`gh api` with a field or a method writes on GitHub", `read without them (a plain GET), or ${HIS}`)
  }
  const web = /^(curl|wget)$/.test(s.prog) && !args.some((v) => /^-(me|bo|inf|uri)/i.test(v)) ? curl(s.args)
    : /^(invoke-restmethod|invoke-webrequest|irm|iwr|curl|wget)$/.test(s.prog) ? invoke(s.args) : [false, []]
  const to = web[0] ? web[1].map((w) => val(w) ?? String(w?.v ?? "")) : []
  if (web[0] && !(to.length && to.every((v) => LOCAL.test(v))))
    return gate(`\`${s.prog}\` sends to ${web[1].map((w) => w?.v).join(" ").slice(0, 80) || "an address it does not show"}, not to this ` +
      "machine", `write \`localhost\` or \`127.0.0.1\` out where it is meant, or ${HIS}`)
  // a session opened so has no parent, and one with the agent `build` would count as the owner's own chat
  if (to.some((v) => TALKS.test(v)) || (s.prog === "opencode" && (plain(s.args).slice(0, 3).some((v) => /^(run|mini|acp)$/.test(v))
    || (!/^(api|serve|service)$/.test(a) && args.some((v) => /^(--prompt(=|$)|-p$)/.test(v))))))
    return gate("this opens or writes to an OpenCode session in the owner's name", "`kit spawn <role> <batch>`; to a running one `--note \"<text>\"`")
  if (s.prog === "opencode" && a === "api") {
    const what = plain(s.args).slice(1).join(" ")
    const reads = /^get\s/i.test(what) || /^[\w.]*\.(get|list|messages?|children|status|active|context|history|diff|todo)(\s|$)/i.test(what)
    if (/session|prompt/i.test(what) && (!reads || args.some((v) => /^(-d|--data)/.test(v))))
      return gate("`opencode api` on a session writes in the owner's name", "`kit spawn <role> <batch> --note \"<text>\"`; a GET passes")
  }
  return ""
}

// --- secrets --------------------------------------------------------------------------------------------------------

const TOKEN_FILE = /(^|[\\/=@:,])(\.credentials|auth)\.json$/i
const SECRET = /(key|token|secret|password|passwd|credential)s?$|(^|_)(pat|secret|token|password)(_|$)/i
const COUNT = /(max|num|count|limit|budget)\w*tokens$/i  // `MAX_OUTPUT_TOKENS` is a number
const PRINTS = /^(echo|printf|write|write-(output|host|error|warning|verbose|information)|out-host|out-file|set-content|sc|add-content|ac|tee|tee-object|set-clipboard|clip)$/
const LISTS = /^(get-childitem|gci|ls|dir|get-item|gi|get-content|gc|cat|type)$/
const COMPARED = /^\s*(-[ci]?(ne|eq|like|match|notlike|notmatch|gt|lt)\b|\?(?!\?)|\.length\b)/i
const ASKED = /(\[bool\]\s*\(?|!\s*|-not\s*\(?|\b(if|elseif)\s*\(\s*|isnullor\w+\(\s*|-n\s+"?|-z\s+"?)$/i

function shownName(text) {  // the first secret variable whose value stands in `text`, or ""
  const src = text.replace(/"(?:[^"`\\]|[`\\][\s\S])*"|'[^']*'/g, (q) => (q[0] === '"' ? q : " ".repeat(q.length)))
  for (const m of src.matchAll(/\$\{?env:(\w+)\}?|\$\{([A-Z][A-Z0-9_]*)(?=[:}]|$)|\$([A-Z][A-Z0-9_]*)\b(?!:)|%([A-Za-z_]\w*)%/gi)) {
    const bash = m[2] ?? m[3], name = m[1] ?? bash ?? m[4]
    if (!SECRET.test(name) || COUNT.test(name) || (bash && bash !== bash.toUpperCase())) continue  // `$key`: a loop's own name
    const after = src.slice(m.index + m[0].length)
    if (!COMPARED.test(after) && !/^:\+/.test(after) && !ASKED.test(src.slice(0, m.index))) return name
  }
  return ""
}

function secrets(s) {
  for (const w of [...s, ...s.flatMap((w) => w.to ?? []), ...(s.to ?? [])])
    if (TOKEN_FILE.test(String(w.v).trim())) return gate(`\`${String(w.v).trim()}\` holds a login`,
      "leave the file alone; the program it belongs to reads it by itself")
  if (!s.length) return ""
  const from = s[0].s, end = Math.max(...s.map((w) => w.e ?? 0)), src = from === undefined ? "" : s.text.slice(from, end)
  const rest = s.text.slice(end).split(/;|\n|&&|\|\|/)[0], first = String(s[0].v), args = typed(s.args)
  const HOW = "give the program the variable by its name, or ask only whether it is set: `[bool]$env:NAME`"
  let name = PRINTS.test(s.prog) || (!s.paren && !/^\$\S+?\s*[-+?]*=/.test(src) && (/^\$\{?env:/i.test(first) || (s[0].q && s[0].vars))) ? shownName(src) : ""
  if (s.prog === "printenv") name ||= args.find((v) => SECRET.test(v)) ?? ""
  if (LISTS.test(s.prog)) name ||= args.map((v) => /^env:[\\/]?(.+)$/i.exec(v)?.[1]?.replace(/\*/g, "") ?? "").find((v) => SECRET.test(v)) ?? ""
  const net = /^\[(system\.)?environment\]::getenvironmentvariable(s?)\( \)(?!\.length)/i.exec(first)
  if (net && !net[2] && !s.paren) name ||= SECRET.test(s[0].inner?.[0]?.[0]?.v.split(",")[0] ?? "") ? s[0].inner[0][0].v : ""
  if (name) return gate(`this shows the value of \`${name}\``, HOW)
  const bare = s[0].q ? "" : base(flat(first))  // the call as typed: `env` alone, not `env X=1 cmd`; `$e = gci env:` keeps it
  const whole = (/^(env|printenv|set|export)$/.test(bare) && s.length === 1)
    || (/^(export|declare)$/.test(bare) && /^-[xp]+$/.test(s[1]?.v ?? "") && s.length === 2)
    || (LISTS.test(bare) && s.slice(1).some((w) => /^env:[\\/]?\*?$/i.test(w.v))) || net?.[2]
  if (!whole) return ""
  const names = [/\|\s*(select|select-object|%|foreach|foreach-object)\s+(-\w+\s+)*["']?(name|key)["']?\s*\)?\s*($|\|)/i,
    /\{\s*\$_\.(name|key)\s*\}/i, /\|\s*(measure|measure-object|wc)\b/i, /\|\s*cut\s.*-f\s*1\b/i,
    /^\s*\)\s*\.(name|key|keys|count|length)\b/i, /^\.(keys|count)\b/i].some((x) => x.test(rest))
  const picks = /\|\s*(?:\?|(?:where|where-object|grep|egrep|rg|sls|select-string|findstr)\b)((?:'[^']*'|"[^"]*"|[^|'"])*)/i.exec(rest)?.[0]
  if (names || (picks && (!/key|token|secret|passw|credential/i.test(picks) || /-notmatch|-notlike|grep\s+-\w*v/i.test(picks)))) return ""
  return gate("this prints the whole environment, keys and tokens with it", "list the names: `Get-ChildItem env: | Select-Object Name`")
}

// --- the guards' own files in the main checkout, and a lane over a link ---------------------------------------------

const WRITES = /^(set-content|sc|add-content|ac|clear-content|clc|out-file|tee|tee-object|new-item|ni|touch|truncate|remove-item|rm|ri|del|erase|rd|rmdir|unlink|mkdir|md|rename-item|ren|rni|move-item|mv|move|mi)$/
const COPIES = /^(copy-item|cp|copy|cpi|xcopy|robocopy|install|ln)$/
const MOVES = /^(move-item|mv|move|mi)$/
const NO_PATH = /^-(value|encoding|itemtype|type|filter|include|exclude|inputobject|newname)$/i
const OWN = /^(tools\/kit|\.kit|\.git\/hooks)(\/|$)|^\.git\/config$|^\.opencode\/plugins\/(git-guard|outside|relpath-guard|nested-rules|alarm)\.js$/i
// What says what an agent may do: OpenCode reads a change of it within seconds, so an agent could free itself. The agents and
// the settings in every tree; a plugin, or a command (its shell blocks pass no guard) only in the main checkout, a lane is reviewed.
const RIGHTS = /^\.opencode(\/agents?(\/|$)|\/opencode\.jsonc?$|$)|^opencode\.jsonc?$/i, RUNS = /^\.opencode\/(plugins?|commands?)(\/|$)/i
const AGENTS = /(^|[\\/])\.(opencode[\\/]+agents?|config[\\/]+opencode)([\\/]|$)/i
// the same for the whole machine: each folder, or the file, OpenCode reads its settings from
const { XDG_CONFIG_HOME: XDG, OPENCODE_CONFIG_DIR: DIR, OPENCODE_CONFIG: FILE } = process.env
const MACHINE = [join(homedir(), ".config/opencode"), join(homedir(), ".opencode"), XDG && join(XDG, "opencode"), DIR, FILE].filter(Boolean).map(real)
const KITS_OWN = /^core\/(guard|roles)(\/|$)/i  // in the kit's own repository

function guardFile(path, root) {  // why no agent writes `path`, or null; `soft`: in the owner's own chat it may. Another repository: null
  try {
    const p = real(path), top = rootOf(p)
    if (MACHINE.some((d) => !isAbsolute(relative(d, p)) && !relative(d, p).startsWith(".."))) return { why: rights(p), soft: true }
    if (!top || relative(mainTree(top), mainTree(root)) !== "") return null
    const rel = relative(top, p).replace(/\\/g, "/"), lane = relative(top, real(root)) !== "" && branchOf(top) !== "main"
    if (/^\.work\/kit(\/|$)/i.test(rel)) return { why: gate("`.work/kit/` holds the kit's own records, so no role writes there", "the `kit` command they belong to") }
    if (!lane && (OWN.test(rel) || (KITS_OWN.test(rel) && existsSync(join(top, "core", "VERSION")))))
      return { why: gate(`\`${rel}\` is a guard's own file, and this is the main checkout`, /^\.git\//i.test(rel)
        ? "the owner changes it in a terminal" : "change it in a lane: `kit start <id>`; its review is `fixed`") }
    return RIGHTS.test(rel) || (!lane && RUNS.test(rel)) ? { why: rights(rel), soft: true } : null
  } catch { return null }
}
const rights = (rel, first = "") => gate(`\`${rel}\` says what an agent may do, so no agent writes it`, first + (AGENTS.test(rel)
  ? "a ban or a role goes into `.kit/kit.json` in a lane, then `kit roles gen`" : RUNS.test(rel) ? "change it in a lane: `kit start <id>`"
    : "say in your report what it should hold") + "; or the owner asks for it in his own `build` chat")

function netFiles(s) {  // `[IO.File]::WriteAllText(<path>, ..)`: its path; both of a copy or a move
  return s.flatMap((w) => {
    const verb = !w.q && /\bio\.(?:file|directory)\]::(write|append|create|delete|move|copy|replace)\w*\( \)/i.exec(w.v)?.[1]
    const args = verb ? (w.inner?.[0] ?? []).flatMap((x) => String(x.v).split(",").filter(Boolean).map((v) => ({ ...x, v }))) : []
    return args.slice(0, /^(move|copy|replace)$/i.test(verb) ? 2 : 1)
  })
}

// a path that says what an agent may do, as it stands in a word: what a target nobody can read may come from
const NAMES = /(^|[\\/=])\.opencode([\\/]+(agents?([\\/]|$)|opencode\.jsonc?$)|[\\/]*$)|(^|[\\/=])opencode\.jsonc?$|\.config[\\/]+opencode([\\/]|$)|\bOPENCODE_CONFIG(_DIR)?\b|\bXDG_CONFIG_HOME\b/i
const speaks = (v) => String(v).split(",").some((p) => NAMES.test(p)) && (!/\s/.test(v) || /^([a-z]:[\\/]|[~.$/])[^\n;|]*$/i.test(v))
const CDS = /^(cd|chdir|sl|set-location|pushd|push-location)$/
const home = (p) => p.replace(/^~(?=[\\/]|$)/, () => homedir())

function reader() {
  // {read(word, dir), assign(call, dir), from(word), start(word, dir)}: a word's value through `~`, `$HOME`, `$PWD`, the
  // environment, `Join-Path` and what the calls before it assigned; null when it cannot be told: then `from` says whether
  // it comes from such a path, and `start` how far it can be read. `dir`: the folder the call runs in, or null
  const got = Object.create(null), bad = Object.create(null), begun = Object.create(null)
  let pipe = false, last = null, was = false
  const REF = /\$\{((?:env:)?\w+)\}|\$(?:(?:script|global|local|private):)?((?:env:)?\w+)/gi
  const from = (w) => speaks(w.v) || (w.inner ?? []).flat().some((x) => x !== SEP && from(x))
    || (!!w.vars && [...String(w.v).matchAll(REF)].some((m) => { const n = (m[1] ?? m[2]).toLowerCase(); return /^(_|psitem)$/.test(n) ? pipe : !!bad[n] }))
  const known = (name, dir) => {
    const n = name.toLowerCase(), env = n.replace(/^env:/, "")
    if (n in got) return got[n]
    if (/^(home|userprofile)$/.test(env)) return homedir()
    return n === "pwd" ? dir : SECRET.test(env) ? null : process.env[name.replace(/^env:/i, "")] ?? null
  }
  const said = (ws, dir) => {  // what `Join-Path a b`, `Resolve-Path a`, `pwd` or `git rev-parse --show-toplevel` gives
    const [head, ...rest] = ws, args = rest.filter((w) => w.q || !/^-/.test(w.v)), prog = base(head?.v ?? "")
    if (!rest.length && !/^(pwd|get-location)$/.test(prog)) return head ? read(head, dir) : null
    if (/^(pwd|get-location)$/.test(prog)) return dir
    if (/^git rev-parse --show-toplevel$/.test(ws.map((w) => w.v).join(" "))) return dir && rootOf(dir)
    if (/^(resolve-path|convert-path|get-item|gi)$/.test(prog) && args.length === 1) return read(args[0], dir)
    const parts = prog === "join-path" ? args.map((w) => read(w, dir)) : [null]
    return parts.includes(null) ? null : parts.join("/")
  }
  const start = (w, dir) => {  // what stands before the first part that cannot be read, "" for nothing
    const v = String(w?.v ?? ""), lost = [...v.matchAll(REF)].find((m) => read({ v: m[0], vars: true }, dir) === null)
    if (/^\$?\( \)/.test(v)) return w.inner?.length === 1 ? begin(w.inner[0].filter((x) => x !== SEP), dir) : ""
    return !lost ? "" : lost.index ? read({ ...w, v: v.slice(0, lost.index) }, dir) || "" : begun[(lost[1] ?? lost[2]).toLowerCase()] ?? ""
  }
  const begin = (ws, dir) => {  // the same for the words of `Join-Path a b`, or for one word
    if (base(ws[0]?.v ?? "") !== "join-path") return ws.length === 1 ? start(ws[0], dir) : ""
    const top = ws.slice(1).find((w) => w.q || !/^-/.test(w.v)), known = top ? read(top, dir) : null
    return known === null ? start(top, dir) : known + "/"
  }
  const read = (w, dir) => {
    const v = String(w?.v ?? "")
    if (/^\$?\( \)(\.(path|fullname))?$/i.test(v)) return w.inner?.length === 1 ? said(w.inner[0].filter((x) => x !== SEP), dir) : null
    if (!w.vars && !/%\w+%/.test(v)) return home(v)
    if (!w.q && /\$\w+\.(?!path$)\w+$/i.test(v) && !/[\\/]/.test(v)) return null  // `$f.FullName`
    let lost = false
    const out = v.replace(/\$\((git rev-parse --show-toplevel|pwd|get-location)\)|\$\{((?:env:)?\w+)\}|\$(?:(?:script|global|local|private):)?((?:env:)?\w+)(?:\.path$)?|%(\w+)%/gi,
      (m, run, ...n) => { const x = run ? said(words(run)[0], dir) : known(n.slice(0, 3).find(Boolean), dir); lost ||= !x; return x ?? "" })
    return lost || /\$|\( \)|`/.test(out) ? null : home(out)
  }
  const assign = (s, dir) => {
    if (s.length) {  // `$_` comes from the call before the `|`
      const gap = last?.text === s.text ? s.text.slice(Math.max(...last.map((w) => w.e ?? 0)), s[0].s ?? 0) : ""
      pipe = /(^|[^|])\|([^|]|$)/.test(gap) ? was : pipe && s.depth > 0
      was = pipe || s.some(from), last = s
    }
    const ws = /^(export|declare|local|readonly)$/.test(s[0]?.v) ? s.slice(1) : [...s], loop = ws.findIndex((w) => w.v === "in")
    if (loop > 0) {  // `foreach ($f in ..)`, `for f in ..`
      const name = String(ws[loop - 1].v).replace(/^\$/, "").toLowerCase()
      got[name] = null, bad[name] = ws.slice(loop + 1).some((w) => from(w))
    }
    const one = /^\$?\{?(?:(?:script|global|local|private):)?((?:env:)?\w+)\}?([-+*/?]*=)?(.*)$/is.exec(ws[0]?.v ?? "")
    if (!one || (!one[2] && !(String(ws[0].v).startsWith("$") && /^[-+*/?]*=/.test(ws[1]?.v ?? "")))) return
    const [op, rest, more] = one[2] ? [one[2], one[3], ws.slice(1)] : [...(/^([-+*/?]*=)(.*)$/s.exec(ws[1].v)).slice(1), ws.slice(2)]
    const name = one[1].toLowerCase(), given = [...(rest ? [{ ...(one[2] ? ws[0] : ws[1]), v: rest }] : []), ...more], value = op === "=" ? said(given, dir) : null
    const comes = s.some((w) => from(w)), both = s.depth && name in got && got[name] !== value  // in a block: it may not have run
    begun[name] = op === "=" && value === null && !(s.depth && name in got && bad[name]) ? begin(given, dir) : ""
    got[name] = both ? null : value, bad[name] = comes || (both && !!bad[name])
  }
  return { read, assign, from, start }
}

function targets(s) {  // the words a call writes to
  const to = [...(s.to ?? []), ...s.flatMap((w) => w.to ?? []), ...netFiles(s)]
  const paths = s.args.filter((w, k, a) => (w.q || !/^-/.test(w.v)) && !NO_PATH.test(a[k - 1]?.v ?? ""))
  if (/^(set-content|sc|add-content|ac)$/.test(s.prog))  // the word after the path is what it writes
    return [...to, ...paths.filter((w, k) => !k || /,$/.test(paths[k - 1].v) || /^-(p|lit)/i.test(s.args[s.args.indexOf(w) - 1]?.v ?? ""))]
  if (WRITES.test(s.prog) || (/^(sed|perl)$/.test(s.prog) && s.args.some((w) => /^(-\w*i|--in-place)/.test(w.v)))) return [...to, ...paths]
  if (!COPIES.test(s.prog)) return to
  const named = s.args.findIndex((w) => isParam(String(w.v), "destination", 2) || w.v === "-t")
  return [...to, ...(named >= 0 ? s.args.slice(named + 1, named + 2) : s.prog === "robocopy" ? paths.slice(1, 2) : paths.slice(-1))]
}

function linked(s, dirs, val, kitFile) {  // `git worktree remove <tree>` while one of the project's links stands in it
  let i = 0
  for (; s.args[i] && flat(s.args[i].v).startsWith("-"); i++) {
    if (!/^(-C|-c|--git-dir|--work-tree|--namespace)$/.test(flat(s.args[i].v))) continue
    if (s.args[i].v === "-C" && dirs) { const f = val(s.args[i + 1]); dirs = f ? [...dirs, f] : null }
    i++
  }
  const [sub, verb, ...rest] = s.args.slice(i)
  if (sub?.v !== "worktree" || verb?.v !== "remove") return ""
  const to = rest.find((w) => w.q || !w.v.startsWith("-")), f = to && val(to) !== null ? full(String(val(to)), val) : null
  const tree = f && (f[1] ? f[0] : dirs && resolve(...dirs, f[0]))
  const how = "`kit drop <id>`: it takes the links out first"
  if (tree && f[1] && !existsSync(tree)) return ""  // nothing stands there; a bare name can be a tree's last folder
  if (!tree || !existsSync(tree)) return gate(`the tree of this \`git worktree remove\` cannot be read`, `${how}; or write its full path out`)
  let links
  try { links = JSON.parse(readFileSync(kitFile, "utf8")).links ?? [] } catch (x) {
    if (x.code !== "ENOENT") return gate(`${kitFile} could not be read, so its links are not known`, "the owner puts it right")
    links = []
  }
  const stands = links.find((l) => { try { return lstatSync(join(tree, l)).isSymbolicLink() } catch { return false } })
  return stands ? gate(`\`${stands}\` in that tree is a link: git would empty the folder it points at`, how) : ""
}

// --- the kit's commands, and a role's own `deny` --------------------------------------------------------------------

function kitCall(s) {  // the words after `kit` or `<path>/kit.py`, or null
  if (s.prog === "kit") return typed(s.args)
  const k = s.findIndex((w) => base(w.v) === "kit.py")
  return k < 0 ? null : typed(s.slice(k + 1))
}

function kitCommand(s, agent, role) {
  const args = kitCall(s)
  if (!args) return ""
  const [a, b] = args, flag = (name) => args.some((v) => v.length > 3 && name.startsWith(v.split("=")[0]))
  if (a === "review" && !role.reviews) return gate(`\`kit review\` is the reviewer's`, "`kit ready <id>`: the review starts by itself")
  const his = ["drop", "owner", "deploy", "spawn"].includes(a) ? a : a === "gate" && b === "ship" ? "gate ship" : a === "ask" && b === "done" ? "ask done"
    : a === "tick" && ["mode", "resume"].includes(b) ? `tick ${b}` : a === "merge" && flag("--unreviewed") ? "merge --unreviewed"
      : a === "level" && flag("--lower") ? "level --lower" : ""
  return his && (agent !== "coordinator" || role.broken) ? gate(`\`kit ${his}\` is the coordinator's`,
    "say in your report what it should do, or `kit ask`") : ""
}

function asTheOwner(s) {  // without his words such a call counts as typed at his own keyboard, and an agent's shell can look like one
  const args = kitCall(s) ?? []
  if (!/^(owner|menu)$/.test(args[0] ?? "") || args.some((v) => /^--(help|words)(=|$)/.test(v))) return ""
  return gate(`\`kit ${args[0]}\` without \`--words\` counts as typed by the owner himself`, "`kit owner set <key> <value> --words \"<his words>\"`")
}

function denied(s, deny) {  // a role's `{"shell": "npm ci", "why": ...}`: its words, from the program or a script's name on
  const path = (v) => flat(v) === v ? v : v.replace(/\\/g, "/")
  const words = s.map((w) => path(String(w.v))), same = (v, want) => v.toLowerCase() === want.toLowerCase()
  for (const { shell, why } of deny) {
    const [head, ...more] = shell.trim().split(/\s+/)
    for (let k = 0; k < words.length; k++) {
      if (!same(base(words[k]), head) && !same(words[k], head) && !(head.includes("/") && words[k].toLowerCase().endsWith("/" + head.toLowerCase()))) continue
      if (k && s.prog !== base(words[k]) && !/^(python[\d.]*|py|node|uv|npx|pnpx|bunx|uvx|pwsh|powershell|bash|sh)$/.test(base(words[0]))) break
      const after = words.slice(k + 1), pos = after.filter((v) => !v.startsWith("-"))
      const want = more.filter((m) => !m.startsWith("-"))
      const bare = after.filter((v, i) => !v.startsWith("-") && (!/^-[^=]+$/.test(after[i - 1] ?? "") || after[i - 1] === "--" || same(v, want[0] ?? "")))  // no option's value
      if ([pos, bare].some((p) => want.every((m, i) => same(p[i] ?? "", m))) && more.every((m) => !m.startsWith("-") || after.includes(m)))
        return `gate: \`${shell}\`: ${why ?? "this role's table refuses it"}`
      break
    }
  }
  return ""
}

// --- one tool call --------------------------------------------------------------------------------------------------

async function shell(command, role, agent, { root, kit }, cwd, chat) {
  const text = String(command ?? ""), val = literals(text), stack = []
  let dirs = MAYBE_CD.test(text) ? null : [cwd]
  const vars = reader()
  let lost = false  // the folder the call runs in is not known, and comes from such a path
  const open = (w, v, here) => {  // may a target that cannot be read be one of these files
    if (v !== null) return speaks(v) || lost
    const p = full(vars.start(w, here), val), at = p?.[0] && (p[1] || here) ? resolve(here ?? "", p[0], /[\\/]$/.test(p[0]) ? "." : "..") : ""
    if (at && !guardFile(at, root) && rootOf(at) !== at && !MACHINE.some((d) => !isAbsolute(relative(at, d)) && !relative(at, d).startsWith(".."))) return false
    return vars.from(w)
  }
  const folder = (w, here) => {  // only the file's name cannot be read (`tools/kit/guard/$f`): its folder is judged
    const p = full(vars.start(w, here), val), at = p?.[0] && (p[1] || here) && /[\\/]$/.test(p[0]) ? resolve(here ?? "", p[0]) : ""
    const hit = at && guardFile(at, root)
    return hit && !(hit.soft && basename(at) === ".opencode") ? hit : null
  }
  for (const s of segments(text)) {
    const here = dirs && resolve(...dirs)
    vars.assign(s, here)
    // into a folder: the file it makes there has its source's name
    const names = COPIES.test(s.prog) || MOVES.test(s.prog) ? plain(s.args).map((v) => basename(flat(v))) : []
    for (const w of targets(s)) {  // a target nobody can read passes, as `kit status` names a changed guard in the next tick; an agent's file is not
      const v = vars.read(w, here), f = full(v ?? String(w.v), val), at = f && (f[1] || dirs) ? (f[1] ? f[0] : resolve(...dirs, f[0])) : ""
      const into = at && names.length && existsSync(at) && statSync(at).isDirectory() ? names.map((n) => join(at, n)) : []
      const hit = at ? [at, ...into].map((p) => guardFile(p, root)).find(Boolean) 
        : (v === null && folder(w, here)) || (open(w, v, here) ? { why: rights(String(w.v).slice(0, 80), "write the full path out if it is another file: this one cannot be read here; "), soft: true } : null)
      if (hit && !(hit.soft && await chat())) return hit.why
    }
    const always = secrets(s) || (s.prog === "git" && !s.far ? linked(s, dirs, val, kit) : "") || asTheOwner(s) || denied(s, role.deny ?? [])
    if (always) return always
    const others = leaves(s, val, agent === "coordinator" && !role.broken) || kitCommand(s, agent, role)
    if (others && !(await chat())) return others  // the owner's own chat (his yes, 2026-12-22): none of these there
    if (!s.length) continue
    const into = CDS.test(s.prog) ? s.args.find((w) => w.q || !/^-/.test(w.v)) : null, to = here && into && !s.depth ? vars.read(into, here) : null
    if (into) lost = to === null && vars.from(into)
    const next = moved(s, dirs, stack, val)
    dirs = to ? [here, to] : next
  }
  return ""
}

// what the tool `grep` may not print: a login file by its name or place, or a `.env`, as the agent files' `read` rules name it; in `.ssh` all but what holds no key
const LOGIN_FILE = /(^|[\\/])((\.credentials|auth)\.json|(gh|GitHub CLI)[\\/]hosts\.yml|glab-cli[\\/]config\.yml|\.git-credentials|[._]netrc|\.pypirc|\.pgpass|\.docker[\\/]config\.json|\.kube[\\/]config|\.aws[\\/]credentials|\.ssh([\\/](?!(config|known_hosts[^\\/]*|authorized_keys|[^\\/]*\.pub)$).*)?|(users|home)[\\/][^\\/]+[\\/]\.npmrc|root[\\/]\.npmrc|[^\\/]*\.env(\.(?!example$)[^\\/]*)?)$/i
// where logins lie, from the home folder: a search in a folder above one prints it
const LOGINS = [".ssh/id", ".npmrc", ".docker/config.json", ".kube/config", ".aws/credentials", ".netrc", ".pypirc", ".pgpass", ".git-credentials", ".config/gh/hosts.yml", ".config/glab-cli/config.yml",
  ".claude/.credentials.json", ".codex/auth.json", ".pi/agent/auth.json", ".local/share/opencode/auth.json", "AppData/Roaming/GitHub CLI/hosts.yml"]
// an `include` that names only files that are none: plain letters and `*`, one ending or `{ts,tsx}`; `!*.md` searches all the others
const NOT_LOGINS = /^[\w.*?/\\-]*\.(?:(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml)|\{(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml)(,(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml))*\})$/i
// what a `*` may stand for. Names, no rule "`.env.` and anything": `*.ts` takes in a `.env.ts` too, and `*.test.*` a `.env.test.local`
const ENVS = [".env", "x.env", ...["local", "dev", "development", "development.local", "prod", "production", "production.local", "stage", "staging", "test", "ci", "docker", "qa", "uat", "preview"].map((x) => `.env.${x}`)]

// logins known by the file's own name, for an `include` that spells one by a pattern (`.cred*`)
const NAMED = [".credentials.json", "auth.json", ".netrc", "_netrc", ".pypirc", ".pgpass", ".git-credentials"]

function branches(glob) {  // each name the braces stand for, `{a,{b,c}}` too; too many, or a brace left open: null
  const out = [glob]
  for (let k = 0; k < out.length;) {
    if (glob.length > 5000 || out.length > 500) return null
    const m = /^([^]*?)\{([^{}]*)\}([^]*)$/.exec(out[k])
    if (m) out.splice(k, 1, ...m[2].split(",").map((x) => m[1] + x + m[3]))
    else if (/[{}]/.test(out[k++])) return null
  }
  return out.flatMap((x) => x.split(","))  // a list without braces too
}

function picksEnv(include) {  // an `include` opens what git ignores too: `*` prints the `.env` that a search without one leaves out
  return /[[\\]/.test(include) || include.split(/\s+/).filter((g) => g && g[0] !== "!").some((g) => {  // `[^a]`, `[[:punct:]]`, `\.`: ripgrep's own rules, not read here
    const all = branches(g)
    return !all || all.some((path) => {  // not read, so not opened
      const name = path.replace(/^.*\//, "").replace(/\*+|[?.+^$()|]/g, (c) => (c[0] === "*" ? ".*" : c === "?" ? "." : `\\${c}`))
      const one = new RegExp(`^${name}$`, "i"), takes = (x) => one.test(x)
      return LOGIN_FILE.test(path) || ENVS.some(takes) || (NAMED.some(takes) && !takes("x.json"))  // `*.json` passes: one search in fifty has it
    })
  })
}

// Windows: a disk's own network share (`\\localhost\C$\...`) as the disk itself, whatever the host's name
const disk = (p) => (process.platform === "win32" ? p.replace(/^\\\\(?:[?.]\\UNC\\)?[^\\]+\\([a-z])\$(?:\\|$)/i, "$1:\\") : p)

function places(dir, path) {  // what a typed path opens: as it stands and as a tool reads it (`~`; pi's `@` and `file://`; a drive as Git Bash or WSL writes it),
  // each with its real path (a link, a short name, `\\?\`)
  const typed = String(path ?? ".")
  let as = typed.replace(/\s/g, " ").replace(/^@/, "")
  if (process.platform === "win32") as = as.replace(/^[\\/](?:(?:mnt|cygdrive)[\\/])?([a-z])(?=[\\/]|$)/i, "$1:/")
  as = /^file:\/\//i.test(as) ? fileURLToPath(as) : as.replace(/^~(?=[\\/]|$)/, () => homedir())
  return [typed, as].map((p) => disk(resolve(dir, p))).flatMap((p) => [p, disk(real(p))])
}

function searched(dir, input) {  // null or [why, the way out]: the tool `grep` prints the lines it finds, and OpenCode's own rules on `read` do not reach it
  if ([input?.path, input?.include, input?.glob].flat().some((x) => String(x ?? "").length > 1000)) return ["this path is too long to be checked", "name a folder, and the files by their ending"]  // looking through one takes the square of its length
  const at = places(dir, input?.path), names = [input?.include, input?.glob].flat().filter((x) => x != null && x !== "").map(String)  // `glob`: pi's and Claude Code's key
  const to = LOGINS.map((x) => join(homedir(), x)).flatMap((p) => [p, real(p)]).map(disk)
  const ways = at.flatMap((p) => to.map((q) => relative(p.toLowerCase(), q.toLowerCase()))).filter((way) => !way.startsWith("..") && !isAbsolute(way))  // "": the login itself
  if (at.some((p) => LOGIN_FILE.test(p)) || ways.includes("") || (ways.length && !(names.length && names.every((x) => NOT_LOGINS.test(x)))))
    return [`\`${at[2]}\` holds a login, and this search would print it`, "search a folder without one, or name the files in `include` (`*.md`)"]
  const bad = names.find(picksEnv)
  return bad === undefined ? null : [`\`include\` \`${bad}\` takes in a \`.env\` or another login, or may (a \`[\` or a \`\\\` is not read here), and this search would print it`,
    "name the files by their ending (`*.ts`, `*.{ts,tsx}`), give the folder as `path` (`docs`, not `docs/**`), or leave `include` out"]
}

const patched = (text) => [...String(text ?? "").matchAll(/^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$/gm)].map((m) => m[1])

export async function judge(table, at, { tool, agent, input, dir, chat }) {
  // "" or why this call is refused. `at`: {root: the checkout this guard runs from, kit: its `.kit/kit.json`}; `dir`: the
  // session's folder and `chat`: is this a chat of the owner's own, both async
  if (tool === "opencode_worktree_remove") return gate("this tool removes a worktree past every check", "`kit drop <id>`")
  const named = !table.broken && Object.hasOwn(table.roles, agent), role = named ? table.roles[agent] : { broken: !!table.broken }
  const own = async () => !!role.chat && !!(await chat())
  try {
    if (tool === "shell" || tool === "bash")
      return await shell(input.command, role, agent, at, resolve(await dir(), input.workdir ?? "."), own)
    if (tool === "subagent" || tool === "task")
      return input.model && !(await own()) ? gate("a `subagent` call names no model", "leave `model` out: the agent's own entry holds") : ""
    if (tool === "grep") {
      const hit = searched(await dir(), input)
      return hit ? gate(...hit) : ""
    }
    if (["edit", "write", "multiedit", "patch", "apply_patch"].includes(tool)) {
      const files = [input.path, input.filePath, ...patched(input.patchText ?? input.patch)].filter(Boolean)
      for (const f of files) {
        const hit = guardFile(resolve(await dir(), home(String(f))), at.root)  // OpenCode takes `~/` for the home folder
        if (hit && !(hit.soft && await own())) return hit.why
      }
    }
    return ""
  } catch (x) {
    return gate(`outside.js could not read this call (${x?.message ?? x})`, "split it into plain commands")
  }
}
