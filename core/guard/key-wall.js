// key-wall: a secret of this computer does not get into an agent's chat. One file, the same in three places: OpenCode's
// global `plugins/`, a project's `.opencode/plugins/`, the core's `guard/`. Loaded twice it does the work twice, no harm.
//  1. A shell gets no secret variable (`shell` hook `create.before`). OpenCode's own process keeps them. One command gets
//     one by its last words: `hf download x # needs HF_TOKEN`.
//  2. Every tool's result has the known values (the environment's, the registry's, those in the owner's OpenCode settings
//     and their copies) and whatever looks like a key replaced by `[hidden: NAME]` (`execute.after`). A background shell's end and a subagent's answer pass no hook: they are caught where OpenCode
//     writes them, in `bun:sqlite` (`wallStore`), and once more on the way to the model (`context`).
//     OpenCode's `shell/*.out` files are cleaned in place when the command ends; `tool-output/` is written after the hook.
//  3. A login file is not opened by `read` or a plain reader in the shell. A fence, not the wall: 2 is the wall.
// It fails shut: what cannot be checked is not shown. No value is ever logged, thrown or written.
import { createHash } from "node:crypto"
import { existsSync, promises as files, readdirSync, readFileSync, realpathSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { runSync } from "./program.mjs"

// --- which variable is a secret ---------------------------------------------------------------------------------------
const WORDS = new Set(("KEY KEYS APIKEY TOKEN TOKENS SECRET SECRETS PASS PASSWD PASSWORD PASSWORDS PASSPHRASE PASSCODE PWD PW CRED CREDS CREDENTIAL " +
  "CREDENTIALS AUTH OAUTH BEARER PAT JWT COOKIE COOKIES DSN WEBHOOK PIN OTP SALT").split(" "))
const GLUED = /(?:API|ACCESS|PRIVATE|SECRET|AUTH|ENCRYPTION|SIGNING|MASTER|LICENSE)KEYS?$|TOKEN$|SECRET$|PASSWORD|PASSWD|PASSPHRASE|CREDENTIAL|APIKEY/
const NEVER = /^(?:OLD)?PWD$|_SOCK$|^GIT_CONFIG_KEY_\d+$/i  // the shell's own folder; the agent's socket that `git` over ssh needs; a setting's name, without which git stops
const PLAIN = /^(?:\d{0,7}|true|false|yes|no|on|off|none|null|undefined)$/i  // `MAX_TOKENS=64000` is no secret

export const secretName = (name) => !NEVER.test(name) && name.replace(/([a-z\d])([A-Z])/g, "$1_$2").toUpperCase().split(/[^A-Z]+/)
  .some((w) => WORDS.has(w) || GLUED.test(w))
const LOOKS = 200  // so many paths of one text are looked for on the disk; one more counts as a secret
const isPath = (v, looks) => /^(?:[a-z]:[\\/]|\/(?![\\/])|~[\\/])/i.test(v) && v.length < 260 &&  // never \\host\.. or /\host\..: looking there leaves this computer, and a web page can name one
  !(looks && ++looks.n > LOOKS) && existsSync(v.replace(/^~/, homedir()))
export const isSecret = (name, value) => typeof value === "string" && !PLAIN.test(value.trim()) && !isPath(value)
  && !NEVER.test(name) && (secretName(name) || shapes(value).length > 0)  // `DATABASE_URL=postgres://u:pw@h` by its value

// --- the known values, in each spelling -------------------------------------------------------------------------------
const GRAM = 8, RUN = 11, SHORT = 6  // a piece of 11 letters is found wherever a value was cut; a value under 6 is not looked for
const ONE = /^[\w.~+/=-]+$/  // one long login, not many short keys in one value
const DROP = /[\s"'`,\\]/  // left out before looking: wrapped lines, a list of letters, JSON's backslashes

function parts(value) {  // of an address only what is secret: not the host
  const m = /^\w[\w+.-]*:\/\/(?:([^/@]*)@)?[^/]*(\/.*)?$/s.exec(value.trim())
  return m ? [m[1]?.split(":").pop(), m[2]].filter((x) => x && x.length >= SHORT) : [value.trim()]
}

function base64(bytes) {  // where a value stands inside a longer text its base64 has one of three forms; the unsure ends go
  return [0, 1, 2].map((n) => {
    const all = Buffer.concat([Buffer.alloc(n), bytes]).toString("base64").replace(/=+$/, "")
    return all.slice(n ? n + 1 : 0, bytes.length + n - Math.floor((bytes.length + n) / 3) * 3 ? -1 : undefined)
  })
}

function spellings(value) {
  const utf8 = Buffer.from(value), b64 = [...base64(utf8), ...base64(Buffer.from(value, "utf16le"))], hex = utf8.toString("hex")
  const json = (up) => value.replace(/[^\w.~-]/g, (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")[up ? "toUpperCase" : "toString"]())
  const url = encodeURIComponent(value)
  return [value, ...b64, ...b64.map((x) => x.replace(/\+/g, "-").replace(/\//g, "_")), hex, hex.toUpperCase(), url,
    url.replace(/%../g, (c) => c.toLowerCase()), json(false), json(true), [...value].reverse().join("")]
}

export function build(vars) {  // {NAME: value}, or a list of such pairs -> what `known` looks with
  const wall = { grams: new Map(), short: [], values: [], clean: new Set() }, seen = new Set()
  for (const [name, whole] of Array.isArray(vars) ? vars : Object.entries(vars)) for (const value of parts(whole)) {
    if (value.length < SHORT) continue
    wall.values.push({ name, value })
    for (const form of value.length < RUN ? [value, ...spellings(value).filter((x) => x.length >= RUN)] : spellings(value)) {
      const text = form.replace(new RegExp(DROP, "g"), "")
      if (seen.has(text)) continue
      seen.add(text)
      if (text.length < RUN) { wall.short.push({ name, text: form }); continue }
      for (let i = 0, step = text.length > 400 && ONE.test(value) ? 5 : 1; i + GRAM <= text.length; i += step) {  // a long login at each 5th place: a piece of 28 letters is found, and it costs a fifth
        const gram = text.slice(i, i + GRAM), at = wall.grams.get(gram) ?? []
        if (new Set(gram).size < 4 || at.length > 15) continue  // `--------` says nothing
        at.push({ name, text, i })
        wall.grams.set(gram, at)
      }
    }
  }
  return wall
}

const word = (c) => c !== undefined && /[A-Za-z0-9]/.test(c)

function known(text, wall) {  // [start, end, name] of each known value, or a piece of one
  const out = []
  if (text.length >= SHORT) for (const { name, text: t } of wall.short)
    for (let i = text.indexOf(t); i >= 0; i = text.indexOf(t, i + t.length))
      if (!word(text[i - 1]) && !word(text[i + t.length])) out.push([i, i + t.length, name])
  if (!wall.grams.size || text.length < RUN) return out
  const at = new Int32Array(text.length)
  let tight = "", from = 0
  for (let i = 0, n = 0; i <= text.length; i++) {
    const c = i < text.length ? text.charCodeAt(i) : 32
    if (c <= 32 || c === 34 || c === 39 || c === 96 || c === 44 || c === 92 || c === 160) {
      if (i > from) tight += text.slice(from, i)
      from = i + 1
    } else at[n++] = i
  }
  for (let i = 0; i + GRAM <= tight.length; i += RUN - GRAM + 1) {
    let best = null
    for (const { name, text: t, i: k } of wall.grams.get(tight.slice(i, i + GRAM)) ?? []) {
      let a = i, b = i + GRAM, x = k, y = k + GRAM
      while (a > 0 && x > 0 && tight[a - 1] === t[x - 1]) { a--; x-- }
      while (b < tight.length && y < t.length && tight[b] === t[y]) { b++; y++ }
      if (b - a >= RUN && (!best || b - a > best[1] - best[0])) best = [a, b, name]
    }
    if (!best) continue
    out.push([at[best[0]], at[best[1] - 1] + 1, best[2]])
    i = Math.max(i, best[1] - (RUN - GRAM + 1))
  }
  return out
}

const CUT = /\n{0,4}\[[^\[\]\n]{0,80}\bcut\b[^\]\n]{0,400}\]\n{0,4}|\.\.\.|\u2026/g  // OpenCode's own line where it cut an output, a table's dots

function edges(text, wall) {  // the few letters of a value that a cut left on either side
  const out = []
  if (wall.values.length) for (const m of text.matchAll(CUT)) for (const { name, value } of wall.values)
    for (let n = Math.min(RUN - 1, value.length - 1); n >= 4; n--) {
      const end = m.index + m[0].length
      if (text.startsWith(value.slice(0, n), m.index - n)) out.push([m.index - n, m.index, name])
      else if (text.startsWith(value.slice(-n), end)) out.push([end, end + n, name])
      else continue
      break
    }
  return out
}

// --- what looks like a key (the forms of the core's `find/mask.py`, less greedy: an agent has to read code) -----------
const SURE = /\b(?:sk-[\w-]{16,}|[sr]k_(?:live|test)_\w{10,}|whsec_[\w+/]{16,}|GOCSPX-[\w-]{16,}|ya29\.[\w-]{10,}|hf_\w{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|pypi-[\w-]{16,}|A[KS]IA[A-Z0-9]{16}|xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,}|AIza[\w-]{30,}|SG\.[\w-]{16,100}\.[\w-]{16,}|gsk_\w{20,}|xai-\w{20,}|tvly-[\w-]{16,}|eyJ[\w-]{6,2000}\.[\w-]{6,}\.[\w-]*|\d{8,10}:[\w-]{35}(?![\w-]))/g
const PEM = /-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?=[\s\S]{0,400}?[A-Za-z0-9+/=]{30})(?:(?:[^-]|-(?!----BEGIN)){0,20000}?-----END[A-Z0-9 ]{0,60}-----|(?:[^\n]{0,20}[A-Za-z0-9+/=]{16,}[^\n]{0,20}|\s){1,400})/g
const HEADS = /\b(?:bearer|basic)\s{1,20}(?=[\w.~+/=-]{0,200}?[\d=])([\w.~+/=-]{16,})/gi
const IN_URL = /:\/\/[^\s:/@"'<>]{0,100}:(?!\d{2,5}(?:[/\s]|$))([^\s"'<>`@/]{1,200})(?=@[\w.-])/g
const PAIR = /(?<![A-Za-z0-9])(?!env:)([A-Za-z][\w.-]{0,60})(\\?["'`]?(?:\s{0,3}|[^\S\n]{4,40}(?=: ))(?::=?|=>?)\s{0,3})(?:"([^"\n]{6,400})"|'([^'\n]{6,400})'|\\"([^"\\\n]{6,400})\\"|([^\s"'`,;]{6,400}))/g  // `\"key\": \"..\"`: JSON inside JSON; `key       : ..`: PowerShell's list
const OPTION = /(?<![\w-])(?:(?:-u|--user)\s{1,3}["']?[^\s:"'/]{1,60}:|--?([A-Za-z][\w-]{0,60})\s{1,3})(?:"([^"\n]{6,400})"|'([^'\n]{6,400})'|([^\s"'`,;|-][^\s"'`,;|]{5,399}))/g  // `--api-key x`, `curl -u bob:x`
const REG = /^[^\S\n\r\u2028\u2029]*([\w.-]{1,80})[^\S\n\r\u2028\u2029]+REG_(?:EXPAND_)?SZ[^\S\n\r\u2028\u2029]+(\S(?:[^\n]*\S)?)[^\S\n\r\u2028\u2029]*\r?$/gm
const EMPTY = /^(?:[$<{%(*]|\[hidden|\.\.\.|(?:your|my|the|some|example|dummy|test|fake|change|replace|insert|x{3,}|string|password|passwd|secret|token|boolean|required|optional|process\.env|os\.environ|import\.meta)(?![a-z]*\d))/i
const TURN = /(?<=[a-z])[A-Z0-9]|(?<=[A-Z])\d|(?<=\d)[A-Za-z]|(?<=[A-Z]{2})[a-z]/g
const PASSWORD = /pass(?:w(?:or)?d|phrase|code)?$|pwd$|(?:^|_)pw$/i

function random(v) {  // no word of a language: it turns often from one kind of letter to another
  const bare = v.replace(/[^A-Za-z0-9]/g, "")
  return bare.length >= 16 && /[A-Za-z]/.test(bare) && (/^[0-9a-f]{32,}$/i.test(bare) || (bare.match(TURN)?.length ?? 0) >= bare.length * 0.25)
}

function valued(name, value, sure, looks) {  // is what stands behind this name a secret? `sure`: a line `NAME=value`
  if (value.length < SHORT || EMPTY.test(value) || PLAIN.test(value)) return false
  if (/^pwd$/i.test(name)) return !/^(?:[a-z]:|[\\/~.$%])/i.test(value) && /\d/.test(value) && /[a-z]/i.test(value)  // `Uid=bob;Pwd=..`; the shell's own PWD is a path
  if (!secretName(name)) return /^(?:access|refresh|identitytoken)$/i.test(name) && random(value)  // `auth.json`
  if ((/\s/.test(value) && !sure) || isPath(value, looks)) return false
  if (sure) return true
  if (PASSWORD.test(name)) return /\d/.test(value) && /[a-z]/i.test(value)
  return random(value)
}

const NETRC = /\b(?:machine|login)\s{1,20}\S{1,255}[^\n]{0,100}?\s{1,20}password\s{1,20}(\S+)|^[^\S\n\r\u2028\u2029]*password[^\S\n\r\u2028\u2029]+(\S{6,})[^\S\n\r\u2028\u2029]*\r?$/gm
const PGPASS = /^[^\s:|"'{}\\/]+:(?:\d{4,5}|\*):[^\s:|"'{}\\/]+:[^\s:|"'{}\\/]+:([^\s|]+)$/gm  // not `pins:12:node:26@sha256:..` of a search
const BODY = /^[^\S\n\r\u2028\u2029]*(?:(?:Line )?\d+: ?)?([A-Za-z0-9+/]{60,76}={0,2})\s*$/gm  // one line of a private key, without its first
const LONG = 1000  // letters: no path is longer, and to look through one takes the square of its length
const LISTED = /^(\S[^:]*):(?:\d+:)?(.*)$/, NEAR = /^(\S.*?)-\d+-(.*)$/  // `path-12-line`: what `rg -A` prints beside a hit
const logged = (path) => path.length <= LONG && LOGIN_FILE.test(path) && !/(?:process|meta|Deno)\.env$/.test(path)  // a path, not a line of code
  && !(/^(?:[a-z][:\u0001])?[\\/]/i.test(path) ? /["|<>]/ : /["'`|()=<>{};,]/).test(path)

function loginLines(text, put) {  // what a search found in a login file: `path:` and its lines below, or `path:12:line`, in Select-String's list behind `> ` or two blanks
  if (!/env|auth|credential|rc\b|pgpass|config|hosts|\.ssh|opencode/i.test(text)) return
  let at = 0, under = false
  for (const line of text.split("\n")) {
    const bare = line.trimEnd(), row = bare.replace(/^(?:> |  (?=\S))/, "").replace(/^([a-z]):/i, "$1\u0001")
    const one = [LISTED, NEAR].map((x) => x.exec(row)).find((m) => m?.[2] && logged(m[1]))
    if (/^\S/.test(bare)) under = bare.endsWith(":") && logged(bare.slice(0, -1))
    const from = under && /^\s/.test(bare) ? /^\s+(?:Line )?\d+[^:]{0,60}: ?|^\s+/.exec(bare)[0].length : one ? bare.length - one[2].length : -1
    if (from >= 0 && from < bare.length) put(at + from, at + bare.length)
    at += line.length + 1
  }
}

export function shapes(text) {  // [start, end, name]
  const out = [], looks = { n: 0 }, put = (m, group, name) => { const i = m.index + m[0].lastIndexOf(group); out.push([i, i + group.length, name]) }
  for (const m of text.matchAll(SURE)) put(m, m[0], "a key")
  loginLines(text, (a, b) => out.push([a, b, "a login"]))
  if (/password/.test(text)) for (const m of text.matchAll(NETRC)) if (!EMPTY.test(m[1] ?? m[2])) put(m, m[1] ?? m[2], "a password")
  for (const m of text.matchAll(PGPASS)) put(m, m[1], "a password")
  for (const m of text.matchAll(BODY)) if (random(m[1]) && /[A-Z]/.test(m[1]) && !/^[0-9A-F]+$/i.test(m[1])) put(m, m[1], "a private key")
  if (text.includes("PRIVATE KEY")) for (const m of text.matchAll(PEM)) put(m, m[0], "a private key")
  if (/bearer|basic/i.test(text)) for (const m of text.matchAll(HEADS)) put(m, m[1], "a login")
  if (text.includes("://")) for (const m of text.matchAll(IN_URL)) if (!EMPTY.test(m[1]) && m[1] !== "pass") put(m, m[1], "a password")
  if (text.includes("REG_")) for (const m of text.matchAll(REG)) if (valued(m[1], m[2], true, looks)) put(m, m[2], m[1])
  if (/key|token|secret|pass|pwd|cred|auth|access|refresh/i.test(text)) for (let m, next = 0; (PAIR.lastIndex = next, m = PAIR.exec(text));) {
    next = m.index + m[1].length + m[2].length  // no secret: look on inside its value, `app.ini:12:DB_PASSWORD=x` is a pair in a pair
    const value = m[3] ?? m[4] ?? m[5] ?? m[6], bare = m[6] !== undefined
    if (bare && /^PASS(?:ED)?$/.test(m[1]) && m[2][0] === ":") continue  // a test's line: `PASS: tests/test_x2.py`
    const line = bare && /^[A-Z][A-Z0-9_]*$/.test(m[1]) && m[2] === "="  // `.env`
    const alone = bare && PASSWORD.test(m[1]) && !/_|pass/i.test(value) && /(?:^|\n)[^\S\n]*(?:(?:Line )?\d+: ?)?[^\S\n]*$/.test(text.slice(Math.max(0, m.index - 40), m.index))
      && /^[^\S\n]*(?:\r?\n|$)/.test(text.slice(m.index + m[0].length, m.index + m[0].length + 9))  // a settings file: `password = correcthorse`
    const quoted = !bare && PASSWORD.test(m[1]) && !/\s/.test(value)  // `"password": "correcthorse"`
    if (bare && !line && /[(){}[\]]|^[\w$]+(?:\.[\w$]+)+$/.test(value)) continue  // code: `password = ask(1)`, `cfg.pass1`
    if (valued(m[1].split(/[.]/).pop(), value, line || quoted || alone, looks)) { put(m, value, PASSWORD.test(m[1]) ? "a password" : "a key"); next = m.index + m[0].length }
  }
  if (/(?:^|\s)-/.test(text)) for (const m of text.matchAll(OPTION)) {
    const value = m[2] ?? m[3] ?? m[4]
    if (!(m[4] && /[(){}[\]]/.test(value)) && valued(m[1] ?? "password", value, false, looks)) put(m, value, !m[1] || PASSWORD.test(m[1]) ? "a password" : "a key")
  }
  return out
}

// --- hiding -----------------------------------------------------------------------------------------------------------
function joined(found) {
  const out = []
  for (const [a, b, name] of found.sort((x, y) => x[0] - y[0] || y[1] - x[1])) {
    const last = out.at(-1)
    if (last && (a < last[1] || (a - last[1] < 4 && name === last[2]))) last[1] = Math.max(last[1], b)
    else out.push([a, b, name])
  }
  return out
}

function rests(text) {  // letters joined to a mark: the end or the beginning of what it hides
  const out = [], of = (c) => c !== undefined && /[\w+/-]/.test(c)
  for (const m of text.matchAll(/\[hidden: ([^\]\n]{1,80})\]/g)) {
    const from = m.index, to = from + m[0].length
    let a = from, b = to
    while (of(text[a - 1])) a--
    while (of(text[b])) b++
    if (from - a > 3 || b - to > 3) out.push([from - a > 3 ? a : from, b - to > 3 ? b : to, m[1]])
  }
  return out
}

function find(text, wall, all = true) {
  const look = () => joined([...known(text, wall), ...edges(text, wall), ...(all ? [...rests(text), ...shapes(text)] : [])])  // a chat's own words: known values only, all else stays as it was typed
  if (text.length < 400) return look()
  const id = createHash("sha1").update(text).digest("base64") + all  // a chat goes to the model whole each time: what was clean once is not looked through again
  if (wall.clean.has(id)) return []
  const found = look()
  if (!found.length) {
    if (wall.clean.size > 50000) wall.clean.clear()
    wall.clean.add(id)
  }
  return found
}

export function hide(text, wall, all = true) {
  if (all && text.includes("\x1b[")) text = text.replace(/\x1b\[[\d;]*[mK]/g, "")  // a colour inside a name or a key parts it; `K` is what `grep` adds to each
  let out = "", at = 0
  for (const [a, b, name] of find(text, wall, all)) { out += text.slice(at, a) + `[hidden: ${name}]`; at = b }
  return at ? out + text.slice(at) : text
}

export function deep(value, wall, all = true, name = "", depth = 0) {  // the same value back when nothing was hidden
  if (typeof value === "string") {
    if (all && name && valued(name, value, PASSWORD.test(name) && !/\s/.test(value))) return `[hidden: ${name}]`
    return hide(value, wall, all)
  }
  if (!value || typeof value !== "object" || ArrayBuffer.isView(value)) return value
  if (all && typeof value.entry?.path === "string" && typeof value.text === "string" && (value.entry.path.length > LONG || LOGIN_FILE.test(value.entry.path))) return { ...value, text: "[hidden: a login]", submatches: [] }
  if (depth > 40) throw new Error("it is nested too deep to be checked")
  let copy
  for (const [k, v] of Object.entries(value)) {
    const to = deep(v, wall, all, Array.isArray(value) ? "" : k, depth + 1), key = Array.isArray(value) ? k : hide(k, wall, false)
    if (to === v && key === k) continue
    copy ??= Array.isArray(value) ? [...value] : Object.assign(Object.create(Object.getPrototypeOf(value)), value)
    if (key !== k) delete copy[k]
    copy[key] = to
  }
  return copy ?? value
}

// --- the owner's OpenCode settings: a star, a copy or a program opens them all the same, so their keys are known by value --
const SETTINGS = /^(?:opencode|config|service)\.jsonc?/i  // and the copies beside them: an old key may still be right
const PIECE = /"((?:[^"\\\n]|\\.)*)(?:"|$)|[{}[\]]/gm
const MILD = /^(?:accept|content|cache|user-agent|origin|referer|host$|connection$)/i  // a header that is no login
const NONE = /^(?:sk-)?(?:no|not|none|local|unused|ollama|lm-?studio|llama|vllm|any(?:thing)?|empty|public|anonymous|placeholder)(?:[-_ ]|$)|^(?:<leader>|ctrl|alt|shift|super)\b/i  // what a model on this computer gets for a key; a key of the keyboard

const odd = (v) => (v.match(/[A-Za-z0-9]{16,}/g) ?? []).some((x) => random(x) || /^(?:[a-z]{24,}|[A-Z]{24,})$/.test(x)) || /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(v)

const dull = (v) => v.length < SHORT || PLAIN.test(v) || ((EMPTY.test(v) || NONE.test(v)) && !odd(v))  // `test_` before random letters is a key
const standIn = (v) => dull(v) || (v.length < 16 && /^(?:[a-z]+(?:[-_. ][a-z]+)*|\d+)$/i.test(v))  // what is typed in where no key is needed: `api-key`, `12345678`

export function keysIn(text, file = () => "") {  // null: this is no text of settings. `file`: what stands in the file of a `{file:..}`. Read by its quotes and not parsed: a broken file and a line behind `//` hold keys too
  const out = new Set(), inside = [], tells = (n) => /^[\w.-]+$/.test(n) && (secretName(n) || /authorization$/i.test(n))
  const put = (v, name) => {
    v = v.trim().replace(/^(?:bearer|basic|token)\s+/i, "")
    v = v.replace(/^\{file:(.+)\}$/, (_, path) => file(path.trim()) || (path.split(/[\\/]/).find(odd) ?? "")).trim()  // no such file: the key itself may stand there
    if (dull(v) || isPath(v)) return
    if (!PASSWORD.test(name) && /^(?:[a-z]{1,10}|[a-z]+(?:[-_.][a-z]+)+)$/i.test(v)) return  // `"auth": "api_key"`: a word that all code holds
    out.add(v)
  }
  const look = (v, name, header) => {
    if (/^\w[\w+.-]*:\/\//.test(v)) put(/^[^/]*\/\/[^/@]*:([^/@]*)@/.exec(v)?.[1] ?? "", "password")
    else if (tells(name) || (header && !MILD.test(name))) return put(v, name)
    for (const m of v.matchAll(/(?:^|[?&\s])-{0,2}([\w.-]{1,60})(?:=|:(?!\/)\s{0,3})([^&\s]{1,400}(?:\s[^&\s]{1,400})?)/g)) if (tells(m[1])) put(/^(?:bearer|basic|token)\s/i.test(m[2]) ? m[2] : m[2].split(/\s/)[0], m[1])  // `?key=x`, `--api-key=x`, `-H "Authorization: Bearer x"`
    for (const x of v.split(/[\s/\\:=?&,;"'<>@#]+/)) if (odd(x)) put(x, name)
  }
  let name = "", option = "", any = false
  for (const m of text.matchAll(PIECE)) {
    if (m[1] === undefined) {
      if (/[{[]/.test(m[0])) inside.push(name)
      else inside.pop()
      if (m[0] !== "[") name = ""
      option = ""
      continue
    }
    any = true
    let v = m[1]
    try { v = JSON.parse(`"${v}"`) } catch {}
    if (/^\s*:/.test(text.slice(m.index + m[0].length, m.index + m[0].length + 20))) { name = v; option = ""; continue }
    look(v, option || name, /headers$/i.test(inside.at(-1) ?? ""))
    option = /^--?[A-Za-z][\w-]*$/.test(v) ? v.replace(/^-+/, "") : ""  // `["npx", "x", "--api-key", ".."]`
  }
  return any || /^[\s{}\ufeff]*$/.test(text) ? [...out] : null
}

function readSettings() {  // what was once a key here stays known; a file that cannot be read is told, for "nothing to hide" would be a guess
  const unread = []
  const from = (dir) => (path) => {  // the key in a file of its own; one that is not there is no key
    const at = resolve(dir, path.replace(/^~(?=[\\/])/, () => homedir()))
    try { return readFileSync(at, "utf8") } catch (x) { if (!/^(?:ENOENT|ENOTDIR|ENAMETOOLONG)$/.test(x.code)) unread.push(at); return "" }  // such a path may be the key itself, put in the wrong place
  }
  for (const dir of new Set([process.env.XDG_CONFIG_HOME, join(homedir(), ".config")].filter((x) => x && isAbsolute(x)).map((x) => join(x, "opencode")))) {
    let some = []
    try { some = readdirSync(dir).filter((x) => SETTINGS.test(x)) } catch (x) { if (x.code !== "ENOENT") unread.push(dir) }
    for (const file of some.map((x) => join(dir, x))) try {
      const { size, mtimeMs } = statSync(file), stamp = `${size} ${mtimeMs}`
      if (me.settings.get(file) === stamp) continue
      const bytes = readFileSync(file), text = bytes.toString(bytes[0] === 0xff && bytes[1] === 0xfe ? "utf16le" : "utf8"), found = keysIn(text, from(dir))
      if (!found) throw new Error()
      for (const v of found) me.keys.add(v)
      if (!text.includes("{file:")) me.settings.set(file, stamp)  // the file it names may change without it
    } catch (x) { if (x.code !== "ENOENT") unread.push(file) }
  }
  if (unread.join() !== me.unread.join()) for (const file of unread) console.error(`key-wall: ${file} could not be read`)
  me.unread = unread
}

// --- what this process knows, one for all copies of this file ----------------------------------------------------------
const me = (globalThis[Symbol.for("key-wall/3")] ??= { wall: null, env: "", user: {}, read: 0, files: new Map(), writes: 0, stored: false, settings: new Map(), keys: new Set(), typed: new Map(), heard: new Set(), deaf: [], unread: [] })  // another number when it holds more: an older copy beside this one has its own
const REGISTRY = process.env.KEY_WALL_REGISTRY?.split(";") ?? ["HKCU\\Environment", "HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment"]
const ASKS_REGISTRY = /\breg(?:\.exe)?\b|HKCU|HKLM|HKEY_|Registry|EnvironmentVariable|\bsetx\b|\\Environment\b/i

function registry(text) {
  const out = {}
  for (const m of text.matchAll(/^ {4}(.+?) {4}REG_(?:EXPAND_)?SZ {4}(.*?)\r?$/gm)) if (isSecret(m[1], m[2])) out[m[1]] = m[2]
  return out
}

function readRegistry() {  // a key changed after OpenCode started stands only here; false: it could not be read
  if (process.platform !== "win32") return true
  try {
    const all = REGISTRY.map((k) => registry(runSync("reg.exe", ["query", k], { encoding: "utf8", timeout: 8000, stdio: ["ignore", "pipe", "ignore"] })))
    me.user = Object.assign({}, ...all.reverse())
    me.read = Date.now()
    me.wall = null
    return true
  } catch {  // the error holds what was read: it goes no further
    return false
  }
}

function secrets() {  // {NAME: value}
  const out = {}
  for (const [k, v] of Object.entries(process.env)) if (isSecret(k, v)) out[k] = v
  return { ...me.user, ...out }
}

function wall() {
  if (me.wall && Date.now() - me.at < 2000) return me.wall
  me.at = Date.now()
  readSettings()
  const vars = secrets(), env = JSON.stringify([vars, me.user, me.keys.size])
  if (me.wall && me.env === env) return me.wall
  const all = build([...Object.entries(vars), ...Object.entries(me.user), ...[...me.keys, ...[...me.typed.values()].flat()].map((v) => ["a key of OpenCode's settings", v])])  // one name can have an old value here and a new one there
  me.env = env
  return (me.wall = all)
}

// --- 1: the shell -----------------------------------------------------------------------------------------------------
const NEEDS = /\s#\s*needs:?\s+([A-Z_][A-Z0-9_]*(?:\s*,\s*[A-Z_][A-Z0-9_]*)*)\s*$/  // big letters: `# needs care` is a remark
const PRINTS = /^(?:&\s*)?["']?(?:\S*[\\/])?(?:pwsh|powershell|cmd|bash|sh|zsh|dash|fish|env|printenv|echo|printf|set|export|declare|write-\w+|out-\w+|get-\w+|gci|ls|dir|cat|tee)(?:\.exe)?["']?(?:\s|$)/i
const INLINE = /^\S*(?:python[\d.]*|py|node|bun|deno|ruby|perl|php)(?:\.exe)?["']?\s(?:.*\s)?(?:-\w*[cepr]|--eval|--print|eval)(?:\s|=|$)/i

export function needs(command) {  // [names, why not]
  const m = NEEDS.exec(command)
  if (!m) return [[], ""]
  const names = m[1].split(/\s*,\s*/), rest = command.slice(0, m.index).trim()
  const bare = names.reduce((t, n) => t.replace(new RegExp(`\\$(?:\\{(?:env:)?${n}\\}|(?:env:)?${n}\\b)`, "gi"), "x"), rest)
    .replace(/\$(?:env:(?:TEMP|TMP|USERPROFILE|LOCALAPPDATA|APPDATA|HOME)|HOME)\b/gi, "x")  // a folder's name
    .replace(/'[^'\n]*'/g, "x").replace(/"(?:[^"`$\n]|\$(?![({\w]))*"/g, "x").replace(/^&\s*/, "")
  const why = /[;|&<>`\r\n]|\$/.test(bare) ? "it holds more than one plain command" : PRINTS.test(rest) || INLINE.test(rest) ? "it prints or runs any text" : ""
  return [names, why]
}

function strip(e) {
  const [names, why] = needs(String(e.command ?? "")), give = why ? [] : names.map((n) => n.toUpperCase()), have = secrets()
  for (const [k, v] of Object.entries(e.env)) if (isSecret(k, v) && !give.includes(k.toUpperCase())) delete e.env[k]
  for (const [k, v] of Object.entries(have)) if (give.includes(k.toUpperCase())) e.env[k] = v
}

// --- 3: login files ---------------------------------------------------------------------------------------------------
// From here to the end of `searched` it is `git-guard.js`'s own text (`test_key_wall.py` compares the lists); only `disk` knows one form more.
const real = (p) => { try { return realpathSync.native(p) } catch { return dirname(p) === p ? p : join(real(dirname(p)), basename(p)) } }  // links resolved; a missing tail kept as is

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
const disk = (p) => (process.platform === "win32" ? p.replace(/^\\\\[?.]\\([a-z]:)(?:\\|$)/i, "$1\\").replace(/^\\\\(?:[?.]\\UNC\\)?[^\\]+\\([a-z])\$(?:\\|$)/i, "$1:\\") : p)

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
// the end of that text

const READERS = /(?:^|[\s;|&({=$])(?:cat|bat|type|gc|get-content|more|less|head|tail|nl|tac|od|xxd|strings|base64|certutil|format-hex|fhx|rg|grep|egrep|findstr|sls|select-string|awk|sed|rtk\s+(?:read|smart|json|log)|jq|yq|sort|import-csv|convertfrom-\w+|source|git\s+show|git\s+diff)(?:\.exe)?(?=\s)|\bReadAll|\bReadLines|\bOpenText|\bopen\(|readFile|read_text|read_bytes|(?:^|\s)<\s*\S/i
const HOW = "a program that needs the login reads it by itself; for the names in a `.env` read `.env.example`; else ask the owner"
const TEXT = "; only text and no file? Give the folder as `workdir`, not by `cd` or `git -C`, and write a script with the `write` tool"

const bare = (p) => p.replace(/::?\$DATA$/i, "").replace(/[. ]+$/, "")  // Windows opens the same file with these behind its name

export function login(path, dir) {
  if (String(path).length > LONG) return true  // not looked through, so not opened
  const typed = atHome(path)
  try {
    const home = me.home ??= LOGINS.map((x) => join(homedir(), x)).flatMap((p) => [p, disk(real(p))]).map((p) => p.toLowerCase())  // `~/.npmrc` of a home that is not under `/Users` or `/home`
    return places(dir || ".", typed).map(bare).some((p) => LOGIN_FILE.test(p) || home.includes(p.toLowerCase()))
  } catch {
    return true  // an address that cannot be read is not opened
  }
}

const atHome = (path) => String(path).replace(/^(?:\$home|\$\{home\}|\$env:(?:userprofile|home)|\$\{env:userprofile\}|%userprofile%)(?=[\\/])/i, "~")

// Another computer's path as `\\host\share\..`, or "". Only its letters are read: Windows looks 2.7 s for a computer nobody has, all chats wait, and `'\\bword\\b'` of a pattern is such an address
function away(path, dir) {
  const full = (p) => resolve(p).replace(/^\\\\[?.]\\UNC\\/i, "\\\\").replace(/^\\\\[?.]\\(?=[a-z]:|Volume\{)/i, "")
  const typed = atHome(path).replace(/^@/, "").replace(/^[\\/]{3,}/, "\\\\"), host = (p) => /^\\\\[^\\]+/.exec(p)?.[0].toLowerCase()
  const p = full(resolve(dir || ".", /^file:\/\//i.test(typed) ? fileURLToPath(typed) : typed))
  return host(p) && host(p) !== host(full(dir || ".")) ? p : ""  // the project's own computer answers
}
const FAR_FILE = /^\\\\[^\\+^[\]{}]+\\[^\\]+\\./  // a computer's name has none of these marks, and a file there stands in a share

export function opens(command, dir) {  // the login file a plain reader in this command names, or ""
  if (!READERS.test(command)) return ""
  const moves = /\b(?:cd|chdir|pushd|sl|set-location|push-location)\b|\s-C\s/i.test(command)  // then a name is not where it seems
  const there = (w) => moves || places(dir || ".", atHome(w)).some((p) => existsSync(p))  // `rg process.env` names no file
  const words = [...new Set(command.split(/[\s"'`;|&<>(),=]+/).map((w) => w.replace(/[*?]+$/, "")))].filter((w) => /[\\/.~]|^id_/.test(w) && w.length < 400 && !/[*?]|^(?:process|import\.meta|Deno)\.env\b/.test(w.replace(/^@?[\\/]{2}\?(?=[\\/])/, "")))
  return words.find((w, i) => {
    if (moves && /^opencode\.jsonc?$/i.test(w) && /config[\\/]+opencode(?![\w.-])/i.test(command)) return true  // `cd ~/.config/opencode; cat opencode.jsonc`; a project's own lies in `.opencode`
    if (i >= 500) return LOGIN_FILE.test(bare(w))  // a long script: the disk is asked for its first 500 only
    let far
    try { far = away(w, dir) } catch { return LOGIN_FILE.test(bare(w)) }  // `file:///usr/x` is no file of Windows
    if (far && FAR_FILE.test(far) && LOGIN_FILE.test(bare(far))) return true
    return (!far || disk(far) !== far) && login(w, dir) && there(w)  // `\\host\C$\` may be this computer's own disk
  }) ?? ""
}

// --- 2: the store and the files OpenCode writes by itself ---------------------------------------------------------------
const TABLES = /^\s*(?:with\b[\s\S]*?)?\b(?:(?:insert|replace)(?:\s+or\s+\w+)?\s+into|update(?:\s+or\s+\w+)?)\s+["`]?(?:session|event|job|instruction|automation|permission|codemode|message|part|todo)\w*/i  // never `credential`, `account`, `env_secret`: those are the logins themselves
const JOBS = /^[^(]{0,80}\bjob\b/i
const NOTICE = "background-result"

export function forStore(p, job = false) {  // one value on its way into the store; job: a background shell's output waits there
  if (typeof p !== "string" || p.length < SHORT) return p
  const all = job || p.includes(NOTICE)
  if (!/^\s*[[{]/.test(p)) return hide(p, wall(), all)
  if (!find(p, wall(), all).length) return p
  try {
    return JSON.stringify(deep(JSON.parse(p), wall(), all))
  } catch {
    return hide(p, wall(), all)
  }
}

const KEPT = 2  // the values a login had before, beside all it has now: each costs the wall time

// what `metadata` keeps beside a login: the secret a client got at an MCP server, an id token. No address and no joined words in small letters (`client_secret_post`)
const beside = (x) => Object.entries(x && typeof x === "object" ? x : {}).flatMap(([n, v]) => (typeof v !== "string" ? beside(v) : secretName(n) && !/:\/\/|^[a-z]+(?:[-_. ][a-z]+)+$/.test(v) ? [v] : []))

// A row of OpenCode's own table of typed keys, as OpenCode reads it: they stand in no variable and no setting, and its api hands them to any shell. Heard here, a value is known before it can be printed.
function hear(row) {
  const cells = Object.values(row ?? {}), id = cells.find((x) => /^cred_/.test(x)) ?? ""
  for (const cell of cells) if (typeof cell === "string" && /^\s*\{/.test(cell)) try {
    const got = JSON.parse(cell), found = ["key", "access", "refresh", "token"].map((n) => got[n]).filter((v) => typeof v === "string")
    if (found.length || got.type === "external") me.heard.add(id)
    const now = [...found, ...beside(got.metadata)].filter((v) => !standIn(v)), old = me.typed.get(id) ?? []
    me.typed.set(id, [...old.filter((v) => !now.includes(v)).slice(-KEPT), ...now])
    if (now.some((v) => !old.includes(v))) me.wall = null
  } catch {}  // `learn` tells what was not heard
}

async function wallStore() {
  if (me.stored) return
  const { Database } = await import("bun:sqlite")
  const done = new WeakSet()
  for (const how of ["query", "prepare"]) {
    const before = Database.prototype[how]
    Database.prototype[how] = function (sql, ...rest) {
      const s = before.call(this, sql, ...rest)
      if (done.has(s) || typeof sql !== "string") return s
      if (/\bfrom\s+["`]?credential\b/i.test(sql)) {
        done.add(s)
        for (const run of ["all", "values", "get"]) {
          const was = s[run]
          if (typeof was === "function") s[run] = function (...params) {
            const got = was.apply(this, params)
            for (const row of run === "get" ? [got] : got ?? []) hear(row)
            return got
          }
        }
        return s
      }
      if (!TABLES.test(sql)) return s
      done.add(s)
      const job = JOBS.test(sql)
      for (const run of ["all", "values", "run", "get"]) {
        const was = s[run]
        if (typeof was === "function") s[run] = function (...params) {
          me.writes++
          let safe
          try {
            safe = params.map((p) => forStore(p, job))
          } catch {
            throw new Error("key-wall: this could not be checked for secrets, so it was not stored")
          }
          return was.apply(this, safe)
        }
      }
      return s
    }
  }
  me.stored = true
}

const STEP = 1 << 20, LAP = 1 << 15

export async function clean(file) {  // in place and of the same length: OpenCode reads these files by position
  const f = await files.open(file, "r+")
  try {
    const { size } = await f.stat()
    for (let at = 0; at < size; at += STEP) {
      const bytes = Buffer.alloc(Math.min(STEP + LAP, size - at))
      await f.read(bytes, 0, bytes.length, at)
      for (const [a, b, name] of find(bytes.toString("latin1"), wall()))
        await f.write(Buffer.from(`[hidden: ${name}]`.slice(0, b - a).padEnd(b - a, "*"), "latin1"), 0, b - a, at + a)
      await new Promise((r) => setTimeout(r, 5))
    }
  } finally {
    await f.close()
  }
}

const data = () => join(process.env.XDG_DATA_HOME && isAbsolute(process.env.XDG_DATA_HOME) ? process.env.XDG_DATA_HOME : join(homedir(), ".local", "share"), "opencode", "shell")

const LIST = "the list of keys typed in by hand", LATE = 10e3
let answers = 0
function told(deaf) {
  if (deaf.join() !== me.deaf.join()) for (const x of deaf) console.error(`key-wall: ${x} could not be read`)
  me.deaf = deaf
}

async function learn(ctx) {  // the list makes OpenCode read its table, and `hear` hears it; what was not heard is told in each result
  const deaf = [], before = answers
  setTimeout(() => { if (answers === before) told([LIST]) }, LATE).unref?.()  // it may never answer
  try {
    const all = (await ctx.integration.list())?.data
    if (!Array.isArray(all)) throw new TypeError()
    for (const { id, connections } of all) if ((connections ?? []).some((c) => c.type === "credential" && !me.heard.has(c.id))) deaf.push(`the key typed in for ${id}`)
  } catch { deaf.push(LIST) }
  answers++
  told(deaf)
}

async function follow(ctx) {
  let soon = null
  const ask = () => { soon = null; learn(ctx) }
  ask()
  for await (const e of ctx.event.subscribe()) {
    if (/^(?:credential|integration)\.|^shell\.created$/.test(e?.type)) soon ??= setTimeout(ask, 50)  // a login renews without an event, so each command asks
    const at = e?.data ?? e?.properties ?? {}
    if (e?.type === "shell.created" && at.info?.file) me.files.set(at.info.id, at.info.file)
    if (e?.type !== "shell.exited" || !me.files.has(at.id)) continue
    const file = me.files.get(at.id)
    me.files.delete(at.id)
    await clean(file).catch((x) => console.error(`key-wall: ${file} was not cleaned (${x?.code ?? "error"})`))
  }
}

async function sweep() {  // a command that ended while no OpenCode ran: the last hour's files
  for (const dir of await files.readdir(data()).catch(() => [])) for (const name of await files.readdir(join(data(), dir)).catch(() => [])) {
    const file = join(data(), dir, name), s = await files.stat(file).catch(() => null)
    if (s?.isFile() && name.endsWith(".out") && Date.now() - s.mtimeMs < 3600e3) await clean(file).catch(() => {})
  }
}

// --- the plug-in ------------------------------------------------------------------------------------------------------
const stop = (why, fix) => { throw new Error(`key-wall: ${why}; fix: ${fix}`) }
const dark = (why) => [{ type: "text", text: `key-wall: this result is not shown: ${why}` }]
const say = (x) => String(x?.code ?? x?.name ?? "error")  // never the message: it can hold what was read

export default {
  id: import.meta.url.includes("/opencode/plugins/") ? "key-wall-global" : "key-wall",  // OpenCode takes an id once: a project's copy stands beside the global one
  async setup(ctx) {
    let broken = ""
    await ctx.tool.hook("execute.after", async (e) => {  // first: whatever fails below, nothing unchecked is shown
      try {
        if (broken) throw Object.assign(new Error(), { code: broken })
        if (ASKS_REGISTRY.test(JSON.stringify(e.input ?? "")) && !readRegistry()) throw Object.assign(new Error(), { code: "the registry could not be read" })
        if (e.status === "completed") {
          e.result = deep(e.result, wall())
          const unread = [...me.unread, ...me.deaf]
          if (unread.length) e.result = { ...e.result, content: [{ type: "text", text: `key-wall: ${unread.join(", ")} could not be read, so a key in it is hidden by its form only: tell the owner` }, ...(e.result?.content ?? [])] }
          return
        }
        const message = hide(String(e.error?.message ?? ""), wall()), metadata = deep(e.error?.metadata, wall())
        if (message !== e.error?.message || metadata !== e.error?.metadata || e.error?.error)  // its cause can hold the value too
          e.error = new e.error.constructor({ message, ...(metadata === undefined ? {} : { metadata }) })
      } catch (x) {
        if (e.status === "completed") e.result = { content: dark(say(x)), metadata: {} }
        else e.error = Object.assign(Object.create(Object.getPrototypeOf(e.error ?? new Error())), { message: dark(say(x))[0].text })
      }
    })
    await ctx.tool.hook("execute.before", async (e) => {
      const input = e.input ?? {}, tool = String(e.tool)
      if (tool === "shell" || tool === "bash") {
        const command = String(input.command ?? ""), [names, why] = needs(command)
        if (broken) stop(`it does not stand (${broken}), so no shell runs`, "the owner restarts OpenCode or takes the plug-in out")
        if (input.background && !(me.stored && me.writes)) stop("a background shell's end cannot be checked in this OpenCode", "run it in the foreground")
        if (why) stop(`\`# needs\` gives a key to one plain command only: ${why}`, "`<program> <arguments> # needs NAME`, alone in the call")
        const none = names.find((n) => !Object.keys(secrets()).some((k) => k.toUpperCase() === n.toUpperCase()))
        if (none) stop(`there is no secret variable \`${none}\``, "ask the owner to set it, then restart OpenCode")
        const file = opens(command, places(ctx.location?.directory ?? ".", input.workdir || ".")[2])  // the folder as OpenCode takes it
        if (file) stop(`\`${file}\` holds a login`, HOW + TEXT)
      } else if (tool === "grep") {
        const hit = searched(ctx.location?.directory ?? ".", input)
        if (hit) stop(...hit)
      } else if (tool === "read" && login(input.path ?? input.filePath ?? "", ctx.location?.directory)) stop(`\`${input.path ?? input.filePath}\` holds a login`, HOW)
      else if (/^(?:edit|write|patch|apply_patch|multiedit)$/.test(tool) && /\[hidden: (?!NAME\])[^\]\n]{1,80}\]/.test(JSON.stringify(input)))
        stop("this text holds `[hidden: ..]`, which would overwrite the real value", "edit only the lines around it")
    })
    await ctx.shell.hook("create.before", (e) => {
      try {
        strip(e)
      } catch {
        for (const k of Object.keys(e.env)) if (!/^(?:path|pathext|systemroot|comspec|temp|tmp|home|userprofile)$/i.test(k)) delete e.env[k]
      }
    })
    await ctx.session.hook("context", (e) => {  // what an older chat still holds
      e.messages.forEach((m, i) => { const to = deep(m, wall(), m.role === "tool"); if (to !== m) e.messages[i] = to })
    })
    try {
      if (!me.read) readRegistry()
      wall()
      await wallStore()
    } catch (x) {
      broken = say(x)
      console.error(`key-wall: it does not stand: ${broken}`)
    }
    follow(ctx).catch((x) => console.error(`key-wall: shell files are not cleaned (${say(x)})`))
    if (me.stored && !me.swept) { me.swept = true; sweep().catch(() => {}) }
  },
}
