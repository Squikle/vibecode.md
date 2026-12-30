// outside: what no git rule sees. For one tool call: what would leave this machine, a secret shown, a guard's own
// file changed in the main checkout, a file changed that says what an agent may do or that starts by itself, a lane removed over a link, a `kit` command that is another role's, and what a
// role's `deny` names. It reads parsed command words (`calls.mjs`); a quoted text counts only where a shell runs it.
// It stops slips, not intent: a script, or a program under a name nobody can read, gets through.
import { existsSync, lstatSync, readFileSync, statSync } from "node:fs"
import { homedir, networkInterfaces, tmpdir } from "node:os"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { banned, fetches } from "./bans.mjs"
import { behind, called, dim, named, segments } from "./calls.mjs"
import { forge, FORGES, HIS, strangers } from "./forges.mjs"
import { base, deleteRefusal, flat, full, given, goes, literals, MAYBE_CD, moved, onDisk, SEP, SHELLS, TAKES_NEXT, words } from "./git_argv.mjs"
import { inside, lanes, real } from "./lane.mjs"
import { patched } from "./patched.mjs"
import { once, patient } from "./patient.mjs"
import { branchOf, hostOf, mainTree, root as rootOf } from "./root.mjs"
import { docsFolder } from "./git_guard.mjs"
import { live, start } from "./starts.mjs"

const gate = (why, fix) => `gate: ${why}; fix: ${fix}`

const typed = (args) => args.map((w) => String(w.v))
const plain = (args) => typed(args).filter((v) => !v.startsWith("-"))
const isParam = (v, name, least = 3) => {  // pwsh takes any unique start of a parameter's name, `-Method:Post` too
  const p = v.split(":")[0].toLowerCase()
  return p.length >= least && `-${name}`.startsWith(p)
}

// --- what leaves this machine ---------------------------------------------------------------------------------------

const PUBLISH = { npm: ["publish"], pnpm: ["publish"], yarn: ["publish"], bun: ["publish"], uv: ["publish"], cargo: ["publish"],
  twine: ["upload"], hf: ["upload", "upload-large-folder"], "huggingface-cli": ["upload", "upload-large-folder"] }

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

const ALIASES = /^(set-alias|sal|new-alias|nal|alias|doskey)$/
const PULLS = { "pr close": "close", "pr merge": "take" }  // what the coordinator has `kit pulls` for
const A_WRITE = /^(pr|mr|issue|release|repo|project|gist|secret|label|variable|workflow|auth) (create|merge|comment|note|close|reopen|delete|edit|update|set|upload|review|approve|run|token)$/

function forges(s, read) {  // what this call of `gh` or `glab` does, when it does more than read (`forge`), or null
  const head = s.head && dim(s.head) ? s.head : null, value = (w) => (dim(w) ? read(w) : String(w.v)), a = plain(s.args).slice(0, 2).join(" ")
  if (!s.prog) return null  // `$x = "..."` runs nothing; a call behind the `=` has its name in `prog`
  if (ALIASES.test(s.prog) && s.args.some((w) => FORGES.test(called(String(w.v).split("=").pop().trim().split(/\s/)[0]))))
    return { at: [], why: "`gh` or `glab` under another name is a call that no guard can follow", fix: "write `gh` out where it runs" }
  if (FORGES.test(s.prog)) return forge(s.prog, s.args.map((w) => ({ v: value(w) ?? String(w.v), dark: value(w) === null })))
  // a program in a variable is looked at as a call of its own (`behind`), when its name can be told
  return head && value(head) === null && !FORGES.test(named(head, read) ?? "") && A_WRITE.test(a)
    ? { at: [], why: `what \`${String(head.v).slice(0, 80)}\` runs cannot be read here, and \`${a}\` is a write of \`gh\` or \`glab\``, fix: "write the program out" } : null
}

function leaves(s, val, coordinator, found) {
  if (found) {
    const at = found.at.join(" "), own = coordinator && found.prog === "gh" && Object.hasOwn(PULLS, at) && PULLS[at]
    return own ? gate(`\`gh ${at}\` writes on GitHub and asks for no word of the owner's`, `\`kit pulls ${own} <number>\` with \`--words "<their words>"\``) : gate(found.why, found.fix)
  }
  const args = typed(s.args), a = plain(s.args)[0]
  if (args.includes("--help")) return ""
  const out = PUBLISH[s.prog] && !(/^(npm|pnpm|bun|cargo|uv)$/.test(s.prog) && args.some((v, k) => v === "--dry-run" && args[k + 1] !== "false")) ? publishes(s) : ""
  if (out) return gate(`\`${s.prog} ${out}\` publishes`, HIS)
  const web = /^(curl|wget)$/.test(s.prog) && !args.some((v) => /^-(me|bo|inf|uri)/i.test(v)) ? curl(s.args)
    : /^(invoke-restmethod|invoke-webrequest|irm|iwr|curl|wget)$/.test(s.prog) ? invoke(s.args) : [false, []]
  const to = web[0] ? web[1].map((w) => val(w) ?? String(w?.v ?? "")) : []
  if (web[0] && !(to.length && to.every((v) => LOCAL.test(v))))
    return gate(`\`${s.prog}\` sends to ${web[1].map((w) => w?.v).join(" ").slice(0, 80) || "an address it does not show"}, not to this ` +
      "machine", `write \`localhost\` or \`127.0.0.1\` out where it is meant, or ${HIS}`)
  // a session opened so has no parent, and one with the agent `build` would count as the owner's own chat
  if (to.some((v) => TALKS.test(v)) || (s.prog === "opencode" && (plain(s.args).slice(0, 3).some((v) => /^(run|mini|acp)$/.test(v))
    || (!/^(api|serve|service)$/.test(a) && args.some((v) => /^(--prompt(=|$)|-p$)/.test(v))))))
    return gate("this opens or writes to an OpenCode session in the owner's name", "the coordinator's `kit spawn <role> <batch>`; to a running one `--note \"<text>\"`")
  if (s.prog === "opencode" && a === "service" && /^(restart|stop)$/.test(plain(s.args)[1] ?? ""))
    return gate(`\`opencode service ${plain(s.args)[1]}\` cuts every agent on this machine and tells nobody`, "`kit restart`, the coordinator's, on the owner's words; else say in your report why it is needed")
  if (s.prog === "opencode" && a === "api") {
    const what = plain(s.args).slice(1).join(" ")
    const reads = /^get\s/i.test(what) || /^[\w.]*\.(get|list|messages?|children|status|active|context|history|diff|todo)(\s|$)/i.test(what)
    if (/session|prompt/i.test(what) && (!reads || args.some((v) => /^(-d|--data)/.test(v))))
      return gate("`opencode api` on a session writes in the owner's name", "the coordinator's `kit spawn <role> <batch> --note \"<text>\"`; a GET passes")
  }
  return ""
}

// --- secrets --------------------------------------------------------------------------------------------------------

const TOKEN_FILE = /(^|[\\/=@:,])((\.credentials|auth)\.json|(gh|GitHub CLI)[\\/]+(hosts\.yml|\*(\.yml)?)|glab-cli[\\/]+config\.yml|\.git-credentials|[._]netrc)$/i
// a login by its place: `ssh -i <key>`, `ls` and the like only name it; a project's own `.npmrc` stays open
const LOGIN_AT = /(((^|[\\/])(users|home)[\\/][^\\/]+|^~|^\$\{?(env:)?(home|userprofile)\}?|^%userprofile%|^[\\/]root)[\\/]\.npmrc|^([a-z]:.*|\S*)(\.ssh[\\/]id_(?!.*\.pub$)[^\\/]*|\.docker[\\/]config\.json|\.aws[\\/]credentials))$/i
const OPENS = /^\[(system\.)?io\.file\]::(read|open|copy)\w*\( \)/i  // .NET's own way to read or copy a file
const NAMES_IT = /^(test-path|test|\[|ls|dir|gci|get-childitem|gi|get-item|stat|chmod|icacls|ssh|ssh-add|ssh-keygen|ssh-copy-id|rm|ri|remove-item)$/
const GIT_NAMES_IT = /^(add|rm|check-ignore)$/  // any other verb may print the file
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

function secrets(s, read, here) {
  // `scp`, `sftp` and `rsync` send what they name; only the key behind `-i`, `-F` or `-o` is for themselves
  const verb = s.prog === "git" && s.args.find((w, k) => !/^-/.test(w.v) && !TAKES_NEXT.has(s.args[k - 1]?.v ?? ""))?.v
  const own = (w) => s.includes(w) && (NAMES_IT.test(s.prog) || GIT_NAMES_IT.test(verb || "") || (/^(scp|sftp)$/.test(s.prog) && /^-\w*[iFo]($| |[^ ]+$)/.test(/^-/.test(w.v) ? w.v : `${s[s.indexOf(w) - 1]?.v} `)))
  const holds = (w) => [String(w.v).trim(), read(w), here && /^[\w.]+$/.test(w.v) ? join(here, w.v) : ""].some((v) => TOKEN_FILE.test(v ?? "") || (w !== s.head && !own(w) && LOGIN_AT.test(v ?? "")))
  for (const w of s) {
    const file = OPENS.test(w.v) && w.inner?.[0]?.[0]
    if (file && [read(file), file.v].some((v) => LOGIN_AT.test(String(v ?? "").split(",")[0]))) return gate(`\`${file.v}\` holds a login`, "leave the file alone; the program it belongs to reads it by itself")
  }
  if (s.prog !== "test-path") for (const w of [...s, ...s.flatMap((w) => w.to ?? []), ...(s.to ?? [])])
    if (holds(w)) return gate(`\`${String(w.v).trim()}\` holds a login`,
      "leave the file alone; the program it belongs to reads it by itself")
  if (!s.length) return ""
  const from = s[0].s, end = Math.max(...s.map((w) => w.e ?? 0)), src = from === undefined ? "" : s.text.slice(from, end)
  const rest = s.text.slice(end).split(/;|\n|&&|\|\|/)[0], first = String(s[0].v), args = typed(s.args)
  const HOW = "give the program the variable by its name, or ask only whether it is set: `[bool]$env:NAME`"
  let name = PRINTS.test(s.prog) || (!s.paren && !/^\$\S+?\s*[-+?]*=/.test(src) && (/^\$\{?env:/i.test(first) || (s[0].q && s[0].vars))) ? shownName(src) : ""
  if (s.prog === "printenv") name ||= args.find((v) => SECRET.test(v)) ?? ""
  if (LISTS.test(s.prog)) name ||= args.map((v) => /^env:[\\/]?(.+)$/i.exec(v)?.[1]?.replace(/\*/g, "") ?? "").find((v) => SECRET.test(v)) ?? ""
  const net = /^\[(system\.)?environment\]::getenvironmentvariable(s?)\( \)(?!\.(length|keys|count)\b)/i.exec(first)
  if (net && !net[2] && !s.paren) name ||= SECRET.test(s[0].inner?.[0]?.[0]?.v.split(",")[0] ?? "") ? s[0].inner[0][0].v : ""
  if (name) return gate(`this shows the value of \`${name}\``, HOW)
  const bare = s[0].q ? "" : base(flat(first))  // the call as typed: `env` alone, not `env X=1 cmd`; `$e = gci env:` keeps it
  const whole = (/^(env|printenv|set|export)$/.test(bare) && s.length === 1)
    || (/^(export|declare)$/.test(bare) && /^-[xp]+$/.test(s[1]?.v ?? "") && s.length === 2)
    || (LISTS.test(bare) && s.slice(1).some((w) => /^env:[\\/]?\*?$/i.test(w.v))) || net?.[2]
  const each = /environmentvariables\(\)\.keys\b/i.test(src) && /environmentvariable\(\s*["']?\$/i.test(rest)  // the names, and then the value of each
  if (!whole && !each) return ""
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
const MOVES = /^(move-item|mv|move|mi)$/, RENAMES = /^(rename-item|ren|rni)$/
const NO_PATH = /^-(value|encoding|itemtype|type|filter|include|exclude|inputobject|newname)$/i
// What pwsh does on trouble is no path either, but these words alone: bash's `tee -ia <file>` writes one.
const TROUBLE = /^-(ea|wa|infa|erro\w*|warn\w*|info\w*|prog\w*)$/i, ANSWER = /^(silentlycontinue|ignore|continue|stop|inquire|break|suspend)$/i
const OWN = /^(tools\/kit|\.kit|\.git\/hooks)(\/|$)|^\.git\/config$|^\.opencode\/plugins\/(git-guard|outside|key-wall|relpath-guard|nested-rules|alarm)\.js$/i
// What says what an agent may do: OpenCode reads a change of it within seconds, so an agent could free itself. The agents and
// the settings in every tree; a plugin, a command (its shell blocks pass no guard) or the list of `after-cut.js`
// (it starts programs) only in the main checkout, a lane is reviewed.
const RIGHTS = /^\.opencode(\/(agent|mode)s?(\/|$)|\/opencode\.jsonc?$|$)|^opencode\.jsonc?$/i, RUNS = /^\.opencode\/((plugins?|commands?)(\/|$)|after-cut\.json$)/i
const AGENTS = /(^|[\\/])\.(opencode[\\/]+(agent|mode)s?|config[\\/]+opencode)([\\/]|$)/i
// the same for the whole machine: each folder, or the file, OpenCode reads its settings from
const { XDG_CONFIG_HOME: XDG, OPENCODE_CONFIG_DIR: DIR, OPENCODE_CONFIG: FILE } = process.env
const MACHINE = [join(homedir(), ".config/opencode"), join(homedir(), ".opencode"), XDG && join(XDG, "opencode"), DIR, FILE].filter(Boolean).map(real)
// What starts by itself, with a shell, the computer or a clock: it would run later, past every guard. PowerShell's own folders, a
// shell's settings in the home folder (also by a link, or the file such a link points at), Startup, macOS' agents, Linux' services.
const SELF = /(^|[\\/])(documents[\\/]+(windows)?powershell|start menu[\\/]+programs[\\/]+startup|library[\\/]+launch(agents|daemons)|\.config[\\/]+(powershell|fish|autostart|systemd))([\\/]|$)/i
const RCS = [".bashrc", ".bash_profile", ".bash_login", ".bash_logout", ".bash_aliases", ".profile", ".zshrc", ".zshenv", ".zprofile", ".zlogin", ".zlogout"]
const same = (p) => (process.platform === "linux" ? p : p.toLowerCase())
const PLACES = ["Documents/PowerShell", "Documents/WindowsPowerShell", "Library/LaunchAgents", ".config/powershell", ".config/fish", ".config/autostart", ".config/systemd",
  "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"]
const ONEDRIVE = /^onedrive[^\\/]*[\\/]documents[\\/](windows)?powershell([\\/]|$)/i  // where Windows' own `Documents` lies once OneDrive keeps it
// is it such a place itself: the folder, or the one file that the home folder links to under the same name (as `stow` does)
const lives = (p) => PLACES.some((f) => inside(p, real(join(homedir(), f)))) || ONEDRIVE.test(relative(real(homedir()), p))
  || same(real(join(homedir(), p.slice(SELF.exec(p)?.index ?? p.length)))) === same(p)
const TEMPS = [tmpdir(), ...(process.platform === "win32" ? [] : ["/tmp"])]
// A project whose product is such a file, or a made-up home in the temp folder: only a name. Not where the home folder lies in that tree or links to it, nor a path that comes in by a link
const onlyNamed = (path, p, tree) => !lives(p) && [tree, ...TEMPS].some((t) => t && inside(p, real(t))
  && (inside(path, t) || inside(path, real(t))) && !(inside(real(homedir()), real(t)) && [p, path].some((x) => inside(x, real(homedir())))) && !SELF.test(real(t)))
const startsItself = (path, p, tree) => RCS.some((f) => same(real(join(homedir(), f))) === same(p)) || ((SELF.test(path) || SELF.test(p)) && !onlyNamed(path, p, tree))
const itself = (what, first = "") => gate(`\`${what}\` starts by itself, with a shell, the computer or a clock, so no agent writes it`, `${first}say in your report what it should hold; or the owner asks for it in their own \`build\` chat`)
const KITS_OWN = /^core\/(guard|roles)(\/|$)/i  // in the kit's own repository

function fenced(p, first, mine) {  // where the kit lies in a project's hidden folder: a role writes in its own places, and nowhere else
  if (/^([a-z]:)?[\\/]dev[\\/](null|stdout|stderr|tty)$/i.test(p) || /^nul$/i.test(basename(p))) return null
  const { lane, id, docs } = mine(), work = join(first, ".work")
  if (lane && inside(p, lane) && relative(lane, p)) return null
  if (inside(p, id ? join(work, id) : work) && relative(work, p)) return null
  if (!id && inside(p, join(first, docs))) return null
  if (!inside(p, dirname(first)) && TEMPS.some((x) => inside(p, real(x)))) return null
  return { soft: true, why: gate(`\`${p.replace(/\\/g, "/")}\` is not yours to write: ${id ? `${lane ? `your lane \`jobs/${id}/\`, ` : ""}\`.work/${id}/\`` : `\`.work/\`, \`${docs}/\``} and the temp folder are`,
    id ? "write it there with its full path; what lies elsewhere goes into your report" : "the project's code changes in a job, `kit start <id>`; vibecode's own files in one by `kit own <id>`") }
}

function guardFile(path, root, mine) {  // why no agent writes `path`, or null; `soft`: in the owner's own chat it may. Another repository: null
  try {
    const p = real(path), top = rootOf(p), first = hostOf(root) && mine ? real(mainTree(root)) : ""
    const else_ = () => first ? fenced(p, first, mine) : null
    if (MACHINE.some((d) => !isAbsolute(relative(d, p)) && !relative(d, p).startsWith(".."))) return { why: rights(p), soft: true }
    const own = top && relative(real(mainTree(top)), real(mainTree(root))) === ""
    if (startsItself(path, p, own && top)) return { why: itself(p.replace(/\\/g, "/")), soft: true, self: true }
    if (!own) return else_()
    const rel = relative(top, p).replace(/\\/g, "/"), lane = relative(top, real(root)) !== "" && branchOf(top) !== "main"
    if (/^\.work\/kit(\/|$)/i.test(rel)) return { why: gate("`.work/kit/` holds the kit's own records, so no role writes there", "the `kit` command they belong to") }
    // the older place too: `kit gate take-over` makes that file the one that counts
    if (/^\.git\/vibecode(\/|$)|^\.work\/ci(\/machine\.json)?$/i.test(rel)) return { soft: true, why: gate(`\`${rel}\` says which machines get this code, so no agent writes it`,
      "the owner asks for it in their own `build` chat, or writes it themselves") }
    if (!lane && (OWN.test(rel) || (KITS_OWN.test(rel) && existsSync(join(top, "core", "VERSION")))))
      return { why: gate(`\`${rel}\` is a guard's own file, and this is the main checkout`, /^\.git\//i.test(rel)
        ? "let it stand, and say in your answer what is wrong with it" : `change it in a lane: \`kit ${first ? "own" : "start"} <id>\`; its review is \`fixed\``) }
    return RIGHTS.test(rel) || (!lane && RUNS.test(rel)) ? { why: rights(rel), soft: true } : else_()
  } catch (x) {
    if (hostOf(root) && mine) throw x  // the call is refused then: a wall that breaks stays shut
    return null
  }
}
const settings = (file) => { try { return JSON.parse(readFileSync(file, "utf8"))?.docs_folder } catch { return undefined } }
const rights = (rel, first = "") => gate(`\`${rel}\` says what an agent may do, so no agent writes it`, first + (AGENTS.test(rel)
  ? "a ban or a role goes into `.kit/kit.json` in a lane, then `kit roles gen`" : RUNS.test(rel) ? "change it in a lane: `kit start <id>`"
    : "say in your report what it should hold") + "; or the owner asks for it in their own `build` chat")

function netFiles(s) {  // `[IO.File]::WriteAllText(<path>, ..)`: its path; both of a copy or a move
  return s.flatMap((w) => {
    const verb = !w.q && /\bio\.(?:file|directory)\]::(write|append|create|delete|move|copy|replace)\w*\( \)/i.exec(w.v)?.[1]
    const args = verb ? (w.inner?.[0] ?? []).flatMap((x) => String(x.v).split(",").filter(Boolean).map((v) => ({ ...x, v }))) : []
    return args.slice(0, /^(move|copy|replace)$/i.test(verb) ? 2 : 1)
  })
}

// a path that says what an agent may do, as it stands in a word: what a target nobody can read may come from
const NAMES = /(^|[\\/=])\.opencode([\\/]+((agent|mode)s?([\\/]|$)|opencode\.jsonc?$)|[\\/]*$)|(^|[\\/=])opencode\.jsonc?$|\.config[\\/]+opencode([\\/]|$)|\bOPENCODE_CONFIG(_DIR)?\b|\bXDG_CONFIG_HOME\b/i
// the same of what starts by itself; `[Environment]::GetFolderPath('Startup')` is the word before its bracket and the one in it
const NAMES_SELF = new RegExp(`(^|[\\\\/=])(${RCS.map((f) => `\\${f}`).join("|")})$|${SELF.source}`, "i"), STARTUP = (w) => /getfolderpath\([^)]*startup/i.test(w.v) || /getfolderpath\( \)/i.test(w.v) && (w.inner ?? []).flat().some((x) => /startup$/i.test(x.v ?? ""))
const MY_PROFILE = /\$\{?(?:global:)?profile\b/i  // pwsh's own; where it lies is not asked, so a write to it cannot be read, and is refused
const speaks = (v) => String(v).split(",").some((p) => NAMES.test(p) || NAMES_SELF.test(p)) && (!/\s/.test(v) || /^([a-z]:[\\/]|[~.$/])[^\n;|]*$/i.test(v))
// a path of Git Bash on this computer (`on`: the call runs on another, or in a box), and nobody here can tell which folder it is; `\x` and `\\host\x` are Windows' own, `/tmp/x` and `/dev/x` hold none of these files
const strange = (p) => onDisk(p) === null && /^\/(?!\/[^\\/])/.test(p) && (!/^\/(tmp|dev)([\\/]|$)/.test(p) || /[\\/]\.\.([\\/]|$)/.test(p))
const CDS = /^(cd|chdir|sl|set-location|pushd|push-location)$/
const home = (p) => p.replace(/^~(?=[\\/]|$)/, () => homedir())

function reader() {
  // {read(word, dir), assign(call, dir), from(word), start(word, dir)}: a word's value through `~`, `$HOME`, `$PWD`, the
  // environment, `Join-Path` and what the calls before it assigned; null when it cannot be told: then `from` says whether
  // it comes from such a path, and `start` how far it can be read. `dir`: the folder the call runs in, or null
  const got = Object.create(null), bad = Object.create(null), begun = Object.create(null)
  let pipe = false, last = null, was = false, turn = 0
  const kept = []  // the same three of the text that a call from a variable (`behind`) stands between
  const REF = /\$\{((?:env:)?\w+)\}|\$(?:(?:script|global|local|private):)?((?:env:)?\w+)/gi
  const from = (w) => speaks(w.v) || STARTUP(w) || (!!w.vars && !("profile" in got) && MY_PROFILE.test(w.v)) || (w.inner ?? []).flat().some((x) => x !== SEP && from(x))
    || (!!w.vars && [...String(w.v).matchAll(REF)].some((m) => { const n = (m[1] ?? m[2]).toLowerCase(); return /^(_|psitem)$/.test(n) ? pipe : !!bad[n] }))
  const known = (name, dir) => {
    const n = name.toLowerCase(), env = n.replace(/^env:/, "")
    if (n in got) return got[n]
    if (/^(_|psitem)$/.test(n)) return null  // bash hands on a `_` of its own in the environment
    if (/^(home|userprofile)$/.test(env)) return homedir()
    if (/^(temp|tmp|tmpdir)$/.test(env)) return tmpdir()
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
    if ((s.turn ?? 0) !== turn) {
      kept[turn] = [pipe, last, was];
      [pipe, last, was] = (s.turn ?? 0) < turn ? kept[s.turn ?? 0] ?? [false, null, false] : [false, null, false]
      turn = s.turn ?? 0
    }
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
    const comes = [...given, ...s.filter((w) => w !== ws[0])].some((w) => from(w)), both = s.depth && name in got && got[name] !== value  // in a block: it may not have run
    begun[name] = op === "=" && value === null && !(s.depth && name in got && bad[name]) ? begin(given, dir) : ""
    got[name] = both ? null : value, bad[name] = comes || (both && !!bad[name])
  }
  return { read, assign, from, start }
}

function targets(s) {  // the words a call writes to
  // pwsh's `-Path:<file>`, in one word
  const glued = (...names) => s.args.flatMap((w) => { const [, p, v] = /^(-[a-z]+):(.+)$/is.exec(w.v) ?? []; return p && names.some((n) => isParam(p, n, 2)) ? [{ ...w, v }] : [] })
  const to = [...(s.to ?? []), ...s.flatMap((w) => w.to ?? []), ...netFiles(s), ...(WRITES.test(s.prog) ? glued("path", "literalpath", "filepath", "destination") : COPIES.test(s.prog) ? glued("destination") : [])]
  const paths = s.args.filter((w, k, a) => (w.q || !/^-/.test(w.v)) && !NO_PATH.test(a[k - 1]?.v ?? "") && !(ANSWER.test(w.v) && TROUBLE.test(a[k - 1]?.v ?? "")))
  if (/^(set-content|sc|add-content|ac)$/.test(s.prog))  // the word after the path is what it writes
    return [...to, ...paths.filter((w, k) => !k || /,$/.test(paths[k - 1].v) || /^-(p|lit)/i.test(s.args[s.args.indexOf(w) - 1]?.v ?? ""))]
  if (WRITES.test(s.prog) || (/^(sed|perl)$/.test(s.prog) && s.args.some((w) => /^(-\w*i|--in-place)/.test(w.v)))) return [...to, ...paths]
  if (!COPIES.test(s.prog)) return to
  const named = s.args.findIndex((w) => isParam(String(w.v), "destination", 2) || w.v === "-t")
  return [...to, ...(named >= 0 ? s.args.slice(named + 1, named + 2) : s.prog === "robocopy" ? paths.slice(1, 2) : paths.slice(-1))]
}

const ADDRESS = /^(\w+:\/\/|[\w.-]+@[\w.-]+:)/, alike = (url) => url.replace(/^\w+:\/\//, "").replace(/^[^/@]*@/, "").replace(/^([\w.-]+):(?!\d)/, "$1/").replace(/(\.git)?\/*$/, "").toLowerCase()

function arrives(s, dirs, read, val, root) {  // why this `git fetch`, `pull` or `submodule add` brings in what somebody outside wrote, or null (`strangers`)
  const args = s.args.map((w) => flat((dim(w) ? read(w) : null) ?? String(w.v)))
  for (let i = 0; args[i]?.startsWith("-"); i++) {
    if (/^--(git-dir|work-tree)/.test(args[i])) dirs = null
    if (args[i] === "-C" && dirs) { const f = val(s.args[i + 1]); dirs = f ? goes(dirs, f) : null }
    if (TAKES_NEXT.has(args[i])) i++
  }
  const here = dirs && resolve(...dirs), main = real(mainTree(root)), top = (at) => { try { return rootOf(at) && real(mainTree(rootOf(at))) } catch { return "" } }
  let noted = null
  return strangers(args, (from) => {
    if (/^[$%(]/.test(from) || (here && top(here) !== main)) return true  // a name nobody can read here; another repository, such as a clone in the temp folder
    try { noted ??= readFileSync(join(main, ".git", "config"), "utf8") } catch { noted = "" }
    const all = (rule) => [...noted.matchAll(rule)].map((m) => m[1])
    if (all(/^\s*\[remote\s+"(.+?)"\]/gim).includes(from) || all(/^\s*(?:push)?url\s*=\s*"?(.+?)"?\s*$/gim).some((url) => alike(url) === alike(from))) return true
    if (!here || !noted) return !ADDRESS.test(from)
    const at = resolve(here, home(from))
    return !ADDRESS.test(from) && existsSync(at) && real(rootOf(at) || at) === real(at) && top(at) === main  // a lane of this project
  })
}

function linked(s, dirs, val, kitFile) {  // `git worktree remove <tree>` while one of the project's links stands in it
  let i = 0
  for (; s.args[i] && flat(s.args[i].v).startsWith("-"); i++) {
    if (!TAKES_NEXT.has(flat(s.args[i].v))) continue
    if (s.args[i].v === "-C" && dirs) { const f = val(s.args[i + 1]); dirs = f ? goes(dirs, f) : null }
    i++
  }
  const [sub, verb, ...rest] = s.args.slice(i)
  if (sub?.v !== "worktree" || verb?.v !== "remove") return ""
  const to = rest.find((w) => w.q || !w.v.startsWith("-")), f = to && val(to) !== null ? full(String(val(to)), val) : null
  const tree = f && (f[1] ? f[0] : dirs && resolve(...dirs, f[0]))
  const how = "the coordinator's `kit drop <id>`: it takes the links out first"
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

// --- what the delete guard cannot read ------------------------------------------------------------------------------

const DELETE = /(\.|::)delete\( \)/i, PLAIN_NET = /^\[(system\.)?io\.(file|directory)\]::delete\( \)$/i  // the second one `git_argv.mjs` reads itself
const EACH = /^(%|foreach|foreach-object)$/

function unseen(s, read, here) {  // a text in code, or a .NET delete whose file is not under `.work/` or in the temp folder; or ""
  if (/^(pwsh|powershell)$/.test(s.prog)) {
    const own = typed(s.args), end = own.findIndex((v) => /^[-/](f|fi\w*|c|co\w*)$/i.test(v))  // behind these stand the script's own
    if (own.slice(0, end < 0 ? own.length : end).some((v) => /^[-/](e|ec|en\w*)$/i.test(v)))
      return gate(`\`${s.prog} -EncodedCommand\` hides what it runs`, "write the command out, or put it in a file and run that with `-File`")
  }
  const said = "`Remove-Item <path>`: the delete guard reads its path"
  if ((EACH.test(s.prog) && s.args.some((w) => /^delete$/i.test(w.v))) || s.some((w) => /\.foreach\( \)/i.test(w.v) && w.inner?.flat().some((x) => /^delete$/i.test(x.v ?? ""))))
    return gate("this deletes files whose names cannot be read here", said)
  for (const w of s) {
    const v = String(w.v), at = w.q || !/^[$[({]/.test(v) ? null : DELETE.exec(v)  // `map.delete(x)` is JavaScript
    if (!at || (PLAIN_NET.test(v) && (!s.depth || /\s/.test(s.text)))) continue
    const before = v.slice(0, at.index).replace(/^\$[\w:.]+=/, ""), inner = w.inner ?? []
    const from = at[1] === "::" || /^(\[void\])?\[(system\.)?io\.\w+\]::new\( \)$/i.test(before) ? inner[before.split("( )").length - 1 - (at[1] === "." ? 1 : 0)]?.[0]
      : { v: before, vars: true, inner: inner.slice(0, before.split("( )").length - 1) }
    const path = from ? read(from.v?.includes(",") ? { ...from, v: from.v.split(",")[0] } : from) : null
    const below = path === null ? "" : relative(real(tmpdir()), real(resolve(here ?? "/", path))), inTemp = !!below && !below.startsWith("..") && !isAbsolute(below)  // macOS: `/var` is a link
    if (!inTemp && (path === null || deleteRefusal(`Remove-Item '${resolve(here ?? "/", path).replace(/'/g, "''")}'`, { dirs: here ? [here] : null })))
      return gate(`\`${v.replace(/\( \)/g, "(..)").slice(0, 80)}\` deletes a file that ${path === null ? "cannot be read here" : "is not under `.work/` or in the temp folder"}`, said)
  }
  return ""
}

function fetched(s, read, kitFile) {  // `npx <tool>` and its like: what fetches a program and runs it. `npx_tools` in `.kit/kit.json`: the only ones the project lets run
  const own = s.slice(0, s.length - s.args.length).map((w) => String(read(w) ?? w.v)), all = own.flatMap((v, i) => FETCH.test(called(v)) ? [i] : [])  // `uv run npx a` has two
  if (!all.length) return ""
  let tools
  try { tools = JSON.parse(readFileSync(kitFile, "utf8")).npx_tools } catch (x) {
    if (x.code !== "ENOENT") return gate(`${kitFile} could not be read, so the tools \`npx\` may run are not known`, "the owner puts it right")
  }
  const list = tools === undefined ? null : Array.isArray(tools) && tools.every((x) => typeof x === "string") ? tools : []
  const rest = s.args.map((w) => String(read(w) ?? w.v)), [at, why] = all.map((i) => [i, fetches([...own.slice(i), ...rest], list)]).find((x) => x[1]) ?? []
  if (!why) return ""
  if (/^`\w+ create`/.test(why)) return gate(why, "the owner starts it in their own `build` chat, or a lane writes the files")
  if (/^(uvx?|pipx|deno|go|dotnet|dnx)$/.test(called(own[at]))) return gate(why, "a lane puts the tool into the project's own dependencies; then `uv run <tool>`, or its own command, runs it")
  return gate(why, !list ? "`npx --no <tool>` runs one that is installed; one that is missing goes into the project's own dependencies first, in a lane" : list.length ? `\`npx --no <tool>\` with one of ${list.map((x) => `\`${x}\``).join(", ")}; a new one goes into \`npx_tools\` in \`.kit/kit.json\`, in a lane`
    : "`npx_tools` in `.kit/kit.json` is a list of names, and holds none")
}
const FETCH = /^(npx|pnpx|bunx|npm|pnpm|yarn|bun|uvx?|pipx|deno|go|dotnet|dnx)$/

const RUN_KEY = /currentversion[\\/]+(policies[\\/]+explorer[\\/]+)?run(once(ex)?)?([\\/]|$)/i  // Windows' registry: what starts with the user

function timed(s, read, lead) {  // why this call sets what starts by itself, or "". The kit's own timer lives in OpenCode and needs none of these
  const args = s.args.map((w) => String((dim(w) ? read(w) : null) ?? w.v)), has = (x) => args.some((v) => x.test(v)), first = args.find((v) => !/^-/.test(v)) ?? ""
  const sets = s.prog === "schtasks" ? has(/^[-/]{1,2}(create|change)$/i)
    : s.prog === "crontab" ? !has(/^-\w*l$/)  // `crontab <file>`, `-`, or nothing: from what is piped in
    : s.prog === "launchctl" ? /^(load|bootstrap|submit|enable)$/i.test(first)
    : s.prog === "systemctl" ? /^(enable|link|edit)$/i.test(first)
    : s.prog === "reg" ? /^add$/i.test(first) && has(RUN_KEY)
    : /^((new|set)-item(property)?|ni|si|sp)$/.test(s.prog) ? has(RUN_KEY)
    : [s.prog, s.head?.v ?? ""].some((v) => /(^|\\)((register|set)-scheduledtask|register-scheduledjob)$/i.test(v))  // `ScheduledTasks\Register-..` too
  return sets ? itself([s.prog, ...args].join(" ").slice(0, 80), lead) : ""
}

// --- the kit's commands, and a role's own `deny` --------------------------------------------------------------------

const PY = /^(python[\d.]*w?|py)$/

function kitFile(path) {  // the words `kit` gets when this file of its own runs, before the ones behind it; or null
  const p = path.replace(/\\/g, "/").replace(/^\.\//, "").toLowerCase()
  const [, part, file] = /(?:^|\/)(kit)\.py$/.exec(p) ?? /(?:^|(?:kit|core)\/)(gate|roles)\/(\w+)\.py$/.exec(p) ?? []
  if (part !== "gate") return part === "kit" || file === "cli" ? [] : null
  return /^(cli|gate)$/.test(file) ? ["gate"] : /^(gate_flow|gate_hold|lock)$/.test(file) ? ["gate", file.replace("gate_", "")] : null
}

function kitCall(s, read) {  // the words after `kit`, `<path>/kit.py`, `-m <..>.kit` or a part's own file, or null. `read`: a word's value
  const ws = s.map((w) => String(read(w) ?? w.v)), at = s.length - s.args.length - 1
  if (s.prog && (s.prog === "kit" || base(ws[at]) === "kit")) return ws.slice(at + 1)
  for (let k = 0, py = false; k < ws.length; py ||= PY.test(base(ws[k])), k++) {
    const first = kitFile(py && ws[k - 1] === "-m" ? ws[k].replace(/\./g, "/") + ".py" : ws[k])
    if (first && (py || base(ws[k]) === "kit.py")) return [...first, ...ws.slice(k + (first[0] === "gate" && ws[k + 1] === "gate" ? 2 : 1))]
  }
  return null
}

const READS = /^(git|rg|grep|sed|awk|head|tail|wc|select-string|sls)$/  // `kit.py` is a file there, not a call
const RUNS_FILE = /^(\.|source|node|eval|iex|invoke-expression)$/  // besides Python and the shells

function unread(s, read) {  // what this call runs, when it stands in a variable that nobody can read here; or ""
  const at = s.length - s.args.length - 1, next = s.args[0]
  const run = PY.test(s.prog) || SHELLS.test(s.prog) || RUNS_FILE.test(s.prog) ? s.args.find((w, k) => (w.q || !/^-/.test(w.v)) && !/^-[XW]$/.test(s.args[k - 1]?.v ?? ""))
    : /^[&.]$/.test(s[at - 1]?.v ?? "") || (next && !next.q && /^(?!in$)[a-z][\w-]*$/i.test(next.v)) ? s[at] : null  // else `$x` is a value
  return run && !/\s/.test(run.v) && /\$|\( \)/.test(base(run.v)) && read(run) === null ? String(run.v).slice(0, 80) : ""
}

function looksOnly(s, may, args, read) {  // a role with a list of the `kit` commands it may run: every other one is shut, also one that comes later
  if (!may || READS.test(s.prog) || LISTS.test(s.prog)) return ""
  const [a = "-", b] = args ?? [], list = may.map((c) => `\`kit ${c}\``).join(", "), dark = args ? "" : unread(s, read)
  if (dark) return gate(`what \`${dark}\` runs cannot be read here, and this role only looks (${list})`, "write the program and its path out")
  return a.startsWith("-") || may.includes(a) || may.includes(`${a} ${b}`) ? ""
    : gate(`\`kit ${a}\`: this role only looks (${list})`, "name the command in your answer: the coordinator runs it")
}

// A role that edits nothing and has such a list reads much, and what it reads may fool it into sending that out. So its shell runs these
// programs and the kit's own file, and nothing else; what a call could hide in (a variable, `( )`, `>`, a comment, an odd quote) is refused unread.
const READERS = /^(git( --no-pager| -C \S+)* (log|show|diff|status|blame|ls-files|ls-tree|rev-parse)|rg|grep|ls|dir|gci|cat|gc|type|head|tail|wc|sls|[Gg]et-([Cc]ontent|[Cc]hild[Ii]tem|[Ii]tem)|[Ss]elect-[Ss]tring|([Ss]elect|[Mm]easure|[Ss]ort)-[Oo]bject|select|measure)(\s|$)/  // `git -C` is a folder, `-c` a setting that may run a program
// On Windows a path of another machine (`\\host\x`, `//host/x`) opens a connection, and the name of that machine can carry what was read.
const FAR = /(^|[=,{]|::|^-\w*:?)[\\/]{2,}[^\\/\s]|[\\/]\?\?[\\/]/
function farOff(tool, input) {  // a word of the shell, or what another tool is given; the text that `grep` looks for is no path
  const says = Object.entries(input).filter(([k, v]) => typeof v === "string" && !(tool === "grep" && k === "pattern"))
  const at = says.flatMap(([k, v]) => (k === "command" ? v.replace(/['"]/g, "").split(/[\s;|]+/) : [v])).find((v) => FAR.test(v))
  return at ? gate(`\`${at.slice(0, 80)}\` is a path on another machine, and this role reads this one alone`, "a path of this machine; to look for a text that begins with `//`, the tool `grep`") : ""
}
function readsOnly(text, cwd, root) {
  const bare = text.replace(/\s2>(&1|\$null|\/dev\/null)(?=[\s;|]|$)/g, "").replace(/&&/g, ";").replace(/'[^']*'|"[^"$`]*"/g, "''")
  const own = (part) => { const at = /^(?:python[\d.]*|py) (?:-I |-B |-X utf8 )*(\S+)(?:\s|$)/i.exec(part)?.[1]; return at && ["tools/kit", "core"].some((x) => !relative(join(root, x, "kit.py"), resolve(cwd, at))) }
  const plainly = !/[$`(){}<>#@&]/.test(bare) && !/\\['"]|[\u2018-\u201f]/.test(text) && !/--(pre(?![\w-])|hostname-bin|output)/.test(text.replace(/['"\\]/g, ""))
  return plainly && bare.split(/[;|\r\n]+/).every((x) => !x.trim() || READERS.test(x.trim()) || own(x.trim())) ? ""
    : gate("this role only reads, and its shell runs nothing else", "the tools `read`, `grep` and `glob`, or `git log`, `git show`, `rg`, `ls` and the like, written out with no variable, no `( )` and no `>`; a folder goes into `workdir`")
}

const flagged = (args, name) => args.some((v) => v.length > 3 && name.startsWith(v.split("=")[0]))
// the coordinator's alone, and those that one more role may run; also commands that a later part of the kit brings
const ALONE = new Set(["backup", "drop", "owner", "deploy", "move", "spawn", "send", "tell", "restart", "gate ship", "ask done", "tick mode", "tick resume", "pulls take",
  "pulls close", "rounds done", "jobs add", "jobs drop", "command add", "watch quiet", "roles depth", "night", "settings"])
const ALSO = { "plan word": ["product"], "plan split": ["architect"], "plan answer": ["architect"], "plan freeze": ["architect"], decide: ["product", "architect"] }
const FLAGS = [["merge", "", "--unreviewed"], ["merge", "", "--unread"], ["merge", "", "--words"], ["level", "", "--lower"], ["profile", "machine", "--scope"]]
const SECOND = new Set([...ALONE, ...Object.keys(ALSO), "roles start", "plan checked"].filter((x) => x.includes(" ")))
const ON_WORDS = new Set(["restart", "pulls take", "pulls close", "jobs add", "jobs drop", "command add", "profile machine --scope", "gate ship"])

function listed(args) {  // the command as the lists above have it, or ""
  const [a, b] = args, two = `${a} ${b}`
  const flag = FLAGS.find(([x, y, name]) => a === x && (!y || b === y) && flagged(args, name))
  return flag ? flag.filter(Boolean).join(" ") : [a, two].find((x) => ALONE.has(x) || Object.hasOwn(ALSO, x)) ?? ""
}

function kitCommand(args, agent, role) {
  if (!args) return ""
  const [a, b] = args, his = listed(args)
  // no readable table: nobody is the coordinator, but for the one command that makes `.kit/kit.json` readable again
  const me = role.broken && his !== "settings" ? "" : role.base ?? agent
  const late = String(b).startsWith("-") && args.slice(2).find((w) => SECOND.has(`${a} ${w}`))
  if (late) return gate(`an option before \`${late}\` hides what \`kit ${a}\` does`, `\`kit ${a} ${late} ...\`, the options after it`)
  if (a === "review" && !role.reviews) return gate(`\`kit review\` is the reviewer's`, "`kit ready <id>`: the review starts by itself")
  if (a === "mend") return gate("no mend goes in unread", role.reviews ? "name it in the review" : "say in your report what to mend")
  if (a === "roles" && b === "start") return gate("`kit roles start` is the guard's own", "the tool `subagent`: the guard asks by itself")
  if (a === "plan" && b === "checked") {  // a plan is checked by a fresh reader, never by whoever wrote it
    const who = flagged(args, "--architect") ? "architect" : "plan-review"
    return me === who ? "" : gate(`\`kit plan checked${who === "architect" ? " --architect" : ""}\` is for \`${who}\` alone`, `start \`${who}\` for this pass`)
  }
  if (a === "gate" && args.includes("take-over") && args.includes("--yes")) return gate("`kit gate take-over --yes` says to which computers this code goes, so no agent runs it",
    "show the owner all that `kit gate take-over` prints. Is it theirs, they say in their own `build` chat: " +
    `run ${process.platform === "win32" ? "python" : "python3"} -I -X utf8 tools/kit/kit.py gate take-over --yes`)
  const also = ALSO[his] ?? []
  return his && me !== "coordinator" && !also.includes(me) ? gate(`\`kit ${his}\` is the coordinator's${also.length ? `, or for ${also.map((x) => `\`${x}\``).join(", ")}` : ""}`,
    "say in your report what it should do, or `kit ask`") : ""
}

function asTheOwner(args) {  // without his words such a call counts as typed at his own keyboard, and an agent's shell can look like one
  if (!args?.length || args.some((v) => /^--(help|words)(=|$)/.test(v))) return ""
  if (args[0] === "restart" && args.length === 2 && /^--(dry|off)$/.test(args[1])) return ""  // it names what it would cut, or calls one off
  if (ON_WORDS.has(listed(args))) return gate(`\`kit ${listed(args)}\` needs the owner's own words`, "`--words \"<their words>\"`, letter by letter from a message of theirs; else ask them")
  if (!/^(owner|menu)$/.test(args[0]) || (args[1] === "yes" && args.length === 4 && /^live\./.test(args[2]) && args[3] === "--drop")) return ""  // to take a yes back asks for no words
  if (args[1] === "model") return gate("`kit owner model` says where this project's code goes, so it takes no words and no chat runs it", "give the owner that line, to type in a terminal in the folder of the kit")
  return gate(`\`kit ${args[0]}\` without \`--words\` counts as typed by the owner themselves`, "`kit owner set <key> <value> --words \"<their words>\"`")
}

function denied(s, deny, read) {  // a role's `{"shell": "npm ci", "why": ...}`: the call by what its words stand for, whole and from its program on
  if (!deny.length || !s.length) return ""
  const value = (w) => String((dim(w) ? read(w) : null) ?? w.v), dark = (w) => dim(w) && read(w) === null
  const args = s.args.map(value), whole = [...s.slice(0, s.length - args.length).map(value), ...args]
  const hit = deny.find((ban) => [whole, [s.prog, ...args]].some((ws) => banned(s.adds ? { shell: ban.shell } : ban, ws, s.prog, s.args.map(dark))))
  return hit ? `gate: \`${hit.shell}\`: ${hit.why ?? "this role's table refuses it"}` : ""
}

// --- one tool call --------------------------------------------------------------------------------------------------

// What makes a line another one than it looks: bash and PowerShell cut it in two different ways there, this computer runs a part of it first, or `ssh` or `docker` is given another sense
const ODD = /[^\t\n\x20-\x7e]|[`^$#]|\\(?![\w.])|<[<(]|>\(|@["'(]|\(\s*\)|\b(alias|function)\b|\bdocker[_\s]+(host|context|config)\b|--%/i
const PLAINLY = "for a machine that the owner let you set up: one plain line, `ssh <machine> <command>` or `docker exec <box> <command>`, with no `$`, backtick or `#`, and of ssh's options only `-i -p -l -t -T`. Else "

async function shell(command, role, agent, { root, kit, mine, starts }, cwd, chat) {
  const text = String(command ?? ""), val = literals(text), stack = []
  let dirs = MAYBE_CD.test(text) ? null : [cwd]
  const vars = reader()
  let late = "", lost = false  // the folder the call runs in is not known, and comes from such a path
  const open = (w, v, here, far) => {  // may a target that cannot be read be one of these files
    if (v !== null) return speaks(v) || lost || (!far && strange(v))
    const p = full(vars.start(w, here), val), at = p?.[0] && (p[1] || here) ? resolve(here ?? "", p[0], /[\\/]$/.test(p[0]) ? "." : "..") : ""
    if (at && !guardFile(at, root, mine) && rootOf(at) !== at && !MACHINE.some((d) => !isAbsolute(relative(at, d)) && !relative(at, d).startsWith(".."))) return false
    return vars.from(w)
  }
  const folder = (w, here) => {  // only the file's name cannot be read (`tools/kit/guard/$f`): its folder is judged
    const p = full(vars.start(w, here), val), at = p?.[0] && (p[1] || here) && /[\\/]$/.test(p[0]) ? resolve(here ?? "", p[0]) : ""
    const hit = at && guardFile(at, root, mine)
    return hit && !(hit.soft && basename(at) === ".opencode") ? hit : null
  }
  const asked = {}, own = () => Object.values(networkInterfaces()).flat().map((x) => x.address)
  const lets = async (s, why, plain) => {  // `why`, the refusal of what starts by itself, or "" on a machine that the owner let the coordinator set up
    if (!why || agent !== "coordinator" || role.broken || s.on == null || own().includes(s.on)) return why
    return !s.on || ODD.test(text.replace(/\r\n/g, "\n")) ? plain : asked[s.on] ??= await live(s.on, root, starts)
  }
  const all = segments(text)
  for (let k = 0; k < all.length; k++) {
    const s = all[k], here = dirs && resolve(...dirs)
    vars.assign(s, here)
    all.splice(k + 1, 0, ...behind(s, (w) => vars.read(w, here), text))
    // into a folder: the file it makes there has its source's name; a rename: the new name, beside the old one
    const names = COPIES.test(s.prog) || MOVES.test(s.prog) || RENAMES.test(s.prog) ? plain(s.args).map((v) => basename(flat(v))) : []
    for (const w of targets(s)) {  // a target nobody can read passes, as `kit status` names a changed guard in the next tick; an agent's file is not
      const v = vars.read(w, here), f = full(v ?? String(w.v), val), at = f && (f[1] || dirs) && (s.on != null || !strange(v ?? "")) ? (f[1] ? f[0] : resolve(...dirs, f[0])) : ""
      const into = at && RENAMES.test(s.prog) ? names.map((n) => resolve(at, "..", n)) : at && names.length && existsSync(at) && statSync(at).isDirectory() ? names.map((n) => join(at, n)) : []
      const hit = await patient(() => at ? [at, ...into].map((p) => guardFile(p, root, mine)).find(Boolean)
        : (v === null && folder(w, here)) || (open(w, v, here, s.on != null) ? { why: ([text, ...text.split(/[\s'",;()]+/)].some((x) => NAMES_SELF.test(x)) || /getfolderpath/i.test(text) || MY_PROFILE.test(text) ? itself : rights)(String(w.v).slice(0, 80), "write the full path out if it is another file: this one cannot be read here; "), soft: true } : null))
      const why = hit && (hit.self ? await lets(s, hit.why, hit.why.replace("; fix: ", `; fix: ${PLAINLY}`)) : hit.why)
      if (why && !(hit.soft && await chat())) return why
    }
    const read = (w) => vars.read(w, here), args = kitCall(s, read)
    const found = forges(s, read)
    const always = secrets(s, read, here) || (found?.login ? gate(found.why, found.fix) : "") || (s.prog === "git" && !s.far ? linked(s, dirs, val, kit) : "") || looksOnly(s, role.kit, args, read) || asTheOwner(args) || denied(s, role.deny ?? [], read) || unseen(s, read, here)
    if (always) return always
    const theirs = s.prog === "git" && !s.far ? arrives(s, dirs, read, val, root) : null
    const others = (theirs ? gate(theirs.why, theirs.fix) : "") || await lets(s, timed(s, read), timed(s, read, PLAINLY)) || leaves(s, val, agent === "coordinator" && !role.broken, found) || kitCommand(args, agent, role)
    if (others && !(await chat())) return others  // the owner's own chat (his yes, 2026-12-22): none of these there
    late ||= fetched(s, read, kit)  // said last: what the fetched program would do may be worse, as in `uv run --with twine hf upload`
    if (!s.length) continue
    const into = CDS.test(s.prog) ? s.args.find((w) => w.q || !/^-/.test(w.v)) : null, to = here && into && !s.depth ? vars.read(into, here) : null
    const next = moved(s, dirs, stack, val), at = to ? goes([here], to) : null
    if (into) lost = to ? (s.on == null && strange(to)) || (!at && !/^[\\/]/.test(to)) : to === null && (vars.from(into) || (lost && !isAbsolute(String(into.v))))
    dirs = !to ? next : lost ? null : at ?? [here, to]
  }
  return late && !(await chat()) ? late : ""
}

// what the tool `grep` may not print: a login file by its name or place, or a `.env`, as the agent files' `read` rules name it; in `.ssh` all but what holds no key
const LOGIN_FILE = /(^|[\\/])((\.credentials|auth)\.json|(gh|GitHub CLI)[\\/]hosts\.yml|glab-cli[\\/]config\.yml|\.git-credentials|[._]netrc|\.pypirc|\.pgpass|\.docker[\\/]config\.json|\.kube[\\/]config|\.aws[\\/]credentials|\.ssh([\\/](?!(config|known_hosts[^\\/]*|authorized_keys|[^\\/]*\.pub)$).*)?|(users|home)[\\/][^\\/]+[\\/]\.npmrc|root[\\/]\.npmrc|[^\\/]*\.env(\.(?!example$)[^\\/]*)?|opencode[\\/]opencode[^\\/]*\.jsonc?[^\\/]*|\.config[\\/]opencode[\\/]config\.jsonc?[^\\/]*|opencode\.jsonc?[._~-][^\\/]+)$/i
// where logins lie, from the home folder: a search in a folder above one prints it
const LOGINS = [".ssh/id", ".npmrc", ".docker/config.json", ".kube/config", ".aws/credentials", ".netrc", ".pypirc", ".pgpass", ".git-credentials", ".config/gh/hosts.yml", ".config/glab-cli/config.yml",
  ".claude/.credentials.json", ".codex/auth.json", ".pi/agent/auth.json", ".local/share/opencode/auth.json", ".config/opencode/opencode.jsonc", "AppData/Roaming/GitHub CLI/hosts.yml"]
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
  as = /^file:\/\//i.test(as) ? fileURLToPath(as) : given(as).replace(/^~(?=[\\/]|$)/, () => homedir())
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

export async function judge(table, at, { tool, agent, input, session, dir, chat }) {
  // "" or why this call is refused. `at`: {root: the checkout this guard runs from, kit: its `.kit/kit.json`, starts: what
  // runs instead of the kit's own code, in a test}; `dir`: the session's folder and `chat`: is this a chat of the owner's own, both async
  if (tool === "opencode_worktree_remove") return gate("this tool removes a worktree past every check", "the coordinator's `kit drop <id>`")
  if (tool === "cd" && input?.path !== null)  // OpenCode tells no plugin which folder the chat is in from then on; null: its own again
    return gate("after `cd` a short name is another file than the one the guards check", "the full path, for a shell command its folder as `workdir`; `cd` with `path` null goes back to the chat's own folder")
  const named = !table.broken && Object.hasOwn(table.roles, agent), role = named ? table.roles[agent] : { broken: !!table.broken }
  const own = async () => !!role.chat && !!(await chat())
  const far = role.looks ? farOff(tool, input ?? {}) : ""
  if (far) return far
  const mine = once(() => ({ docs: docsFolder(settings(at.kit)), ...lanes({ root: at.root, role: role.base ?? agent, ownLane: role.ownLane, session }) }))
  try {
    if (tool === "shell" || tool === "bash") {
      const cwd = resolve(await dir(), given(input.workdir ?? "."))
      return (role.looks && readsOnly(String(input.command ?? ""), cwd, at.root)) || await shell(input.command, role, agent, { ...at, mine }, cwd, own)
    }
    if (tool === "subagent" || tool === "task")
      return input.model && !(await own()) ? gate("a `subagent` call names no model", "leave `model` out: the agent's own entry holds")
        : await start(table, { agent, input, session, dir: await dir() }, at.starts)
    if (tool === "grep") {
      const hit = searched(await dir(), input)
      return hit ? gate(...hit) : ""
    }
    if (["edit", "write", "multiedit", "patch", "apply_patch"].includes(tool)) {
      const patch = patched(input.patchText ?? input.patch)
      for (const f of [input.path, input.filePath, ...patch.files].filter(Boolean)) {
        const path = resolve(await dir(), given(home(String(f))))  // OpenCode takes `~/` for the home folder, and `/c/` for a drive
        const hit = await patient(() => guardFile(path, at.root, mine))
        if (hit && !(hit.soft && await own())) return hit.why
      }
      if (/patch$/.test(tool) && (patch.odd || !patch.files.length))
        return gate(`this patch cannot be read: ${patch.odd ? `\`${patch.odd.slice(0, 80)}\` is no header` : "it names no file"}`, "`*** Begin Patch`, for each file `*** Add File: <path>`, `*** Delete File: <path>` or " +
          "`*** Update File: <path>` (a new name right below it: `*** Move to: <path>`), at the end `*** End Patch`")
    }
    return ""
  } catch (x) {
    return gate(`outside.js could not read this call (${x?.message ?? x})`, "split it into plain commands")
  }
}
