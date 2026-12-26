// What the pop-up shows beside OpenCode's own chats: what a project's kit wrote down (`.work/kit/now.json`, its fields
// stand in core/view/README.md) and the links that stand in replies. Reads files and nothing else; no model is asked.
import { execFileSync } from "node:child_process"
import { existsSync, lstatSync, readFileSync, readlinkSync, realpathSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, extname, join, parse, resolve } from "node:path"
import { fileURLToPath } from "node:url"

export const ROWS = 5
const FORM = 1, DAY = 24 * 3600e3, FILE = ".work/kit/now.json"
// what opens as it is; any other file is only shown in its folder, as a program in a link would run
const PAGES = new Set([".md", ".html", ".htm", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".json", ".csv", ".log"])

export const line = (x, most = 160) => {
  const s = String(x ?? "").replace(/[\p{Cc}\p{Cf}]+/gu, " ").replace(/\s+/g, " ").trim()
  return s.length > most ? `${s.slice(0, most - 1)}…` : s
}
const two = (n) => String(n).padStart(2, "0")
export function clock(t, now) {
  if (!t) return "?"
  const d = new Date(t), time = `${two(d.getHours())}:${two(d.getMinutes())}`
  return d.toDateString() === new Date(now).toDateString() ? time : `${two(d.getMonth() + 1)}-${two(d.getDate())} ${time}`
}

// OpenCode cuts a row of its list at 61 signs, a window of 80 columns earlier: a long text goes on in further rows
const WIDE = 56, LONG = 480
export function tall(row, lead = "", next = "   ") {
  const n = WIDE - Math.max(lead.length, next.length)
  const parts = row.title.match(new RegExp(`\\S.{0,${n - 1}}(?= |$)|\\S{${n}}`, "gu")) ?? [""]
  return parts.map((part, i) => ({ ...row, key: i ? `${row.key}:${i}` : row.key, title: (i ? next : lead) + part, footer: i ? "" : row.footer }))
}

// ---- the kit

export function kitOf(dir) { // the folder of the kit whose project holds `dir`, or ""
  for (let d = dir ? resolve(dir) : ""; d; d = dirname(d)) {
    const at = [join(d, ".vibecode"), d].find((x) => existsSync(join(x, FILE)))
    if (at || dirname(d) === d) return at ?? ""
  }
  return ""
}

// Was this hidden folder made on this computer (`mine` in core/deploy/look.py)? One that came with somebody's project
// is read, but no program in it is started.
export function ours(kit, home = homedir()) {
  try {
    const git = join(kit, ".git"), at = join(git, "vibecode-mine")
    if ([kit, git, at].some((x) => lstatSync(x).isSymbolicLink())) return false
    const word = readFileSync(at, "utf8").trim()
    return !!word && readFileSync(join(home, ".vibecode-yes"), "utf8").split(/\r?\n/).includes(`made ${word}`)
  } catch { return false }
}

export function facts(kit) { // { at, whole, waits, questions, jobs }, or null: no kit, or a file nobody can read
  try {
    const f = JSON.parse(readFileSync(join(kit, FILE), "utf8"))
    const list = (x) => (Array.isArray(x) ? x.filter((y) => y && typeof y === "object") : [])
    return f.form === FORM ? { at: Date.parse(f.at), whole: f.whole === true, waits: list(f.waits), questions: list(f.questions), jobs: list(f.jobs) } : null
  } catch { return null }
}

// the footer's label: how many wait on him by the kit's file, always as wide; "?": it has a record that it cannot read
export function footerText(f) {
  const n = f?.waits.length ?? 0
  return n || f && !f.whole ? `${String(n || "?").padStart(2)} on you` : ""
}

// What waits on him, like `waiting` each a block of rows: a question with its link, what each answer does, what waits for it and
// what to type; one from before these were wanted has its answers alone. A row: { key, title, footer, chat | open | says }
export function onYou(f, now, base) {
  const asked = new Map(f.questions.filter((q) => q.stands === "open").map((q) => [`question:${q.n}`, q]))
  return f.waits.map(({ key, text }) => {
    const q = asked.get(key)
    if (!q) return tall({ key, title: line(text, LONG), chat: "" })
    const chat = q.by ?? "", undone = q.pick === "not done", to = q.open && near(place(q.open, base))
    const answers = [...(undone ? [] : [`${line(q.pick, LONG)} (taken so far)`]), ...(q.others ?? []).map((x) => line(x, LONG))]
    const by = q.until ? `answer by ${clock(Date.parse(q.until), now)}` : "", whole = Array.isArray(q.answers) && q.answers.length > 0
    const type = (Array.isArray(q.say) ? q.say : []).map((x) => `"${line(x, 40)}"`)
    const held = (footer) => tall({ key: `${key}:holds`, title: `Waits for it: ${q.holds === "none" ? "nothing" : line(q.holds, LONG) || "?"}`, footer, chat }, "    ", "      ")
    return [
      ...tall({ key, title: `${q.n}. ${line(q.ask, LONG)}`, footer: whole && q.asked ? `asked ${clock(Date.parse(q.asked), now)}` : by, chat }),
      ...(to ? [{ key: `${key}:open`, title: `    Open: ${line(to.web ?? to.path.split(/[\\/]/).pop(), 70)}`, open: to }] : []),
      ...(whole ? [
        ...q.answers.flatMap((a, i) => tall({ key: `${key}:a${i}`, title: `${line(a?.answer, LONG)}${a?.answer === q.pick ? " (our pick)" : ""} = ${line(a?.does, LONG)}`, chat }, "    ", "      ")),
        ...held(by),
        ...tall({ key: `${key}:say`, title: `Say ${[type.slice(0, -1).join(", "), type.at(-1)].filter(Boolean).join(" or ")}`, chat }, "    ", "      "),
      ] : [...tall({ key: `${key}:say`, title: answers.join(" | ") || "Nothing is done until you answer", footer: `say "${q.n}${undone ? " and your words" : " ok"}"`, chat }, "    ", "    "), ...(q.holds ? held("") : [])]),
    ]
  })
}

export const waiting = (f) => f.jobs.filter((j) => !j.merged_at && (j.wait || j.why))
  .map((j) => tall({ key: `job:${j.id}`, title: `${line(j.title, 60)}: ${line(j.wait || j.why, LONG)}`, chat: "" }))

export const toTry = (f, now) => f.jobs.filter((j) => j.try && now - Date.parse(j.merged_at) < DAY)
  .map((j) => ({ key: `try:${j.id}`, at: Date.parse(j.merged_at), title: `Try ${line(j.title, 70)}`, about: "Try it", says: line(j.try, 2000) }))

// ---- links

export function linksIn(text) { // [{ name, to }] in the order of the text
  return [...String(text ?? "").matchAll(/\[([^\]\n]+)\]\(<?([^)\s>]+)>?\)/g)].map(([, name, to]) => ({ name: line(name.replace(/[`*]/g, ""), 70), to }))
}

// Where a link leads: { folder, web } or { folder, path }, or null. No file of another computer: to look at one tells it who asks.
export function place(to, base = "") {
  try {
    if (/^https?:/i.test(to)) {
      const u = new URL(to)
      return { folder: u.origin + u.pathname.replace(/[^/]*$/, ""), web: u.href }
    }
    if (/^[a-z][a-z\d+.-]+:/i.test(to) && !/^file:/i.test(to)) return null
    const plain = /^file:/i.test(to) ? fileURLToPath(to) : decodeURIComponent(to.replace(/#.*$/, "").replace(/(:\d+){1,2}$/, ""))
    if (/^[\\/]{2}/.test(plain) || !plain) return null
    const path = resolve(base, plain)
    return /^[\\/]{2}/.test(path) ? null : { folder: dirname(path), path }
  } catch { return null }
}

// The place, or null where a link of the file system on the way to it leads to another computer. Each step is looked at by
// itself, on this disk: `stat` and `realpath` would follow the link and so ask that computer
export function near(open, hops = 0) {
  if (!open?.path) return open
  const { root } = parse(open.path), steps = open.path.slice(root.length).split(/[\\/]/)
  for (let i = 0, at = root; i < steps.length; i++) {
    at = join(at, steps[i])
    try {
      if (!lstatSync(at, { throwIfNoEntry: false })?.isSymbolicLink()) continue
      const to = readlinkSync(at)
      if (hops > 30 || /^[\\/]{2}/.test(to)) return null
      return near({ path: resolve(dirname(at), to, ...steps.slice(i + 1)) }, hops + 1) && open
    } catch { return null }
  }
  return open
}

// the names under which a page counts as one: its own; of an `.html` file also its name without one of its numbers, as `r30` and `r31` are one draft
function same(open) {
  if (open.web) return [open.web.replace(/#.*$/, "")]
  const name = basename(open.path), at = (n) => join(open.folder, n)
  return [open.path, ...(/\.html$/i.test(name) ? [...name.matchAll(/\d+/g)].map((m) => at(`${name.slice(0, m.index)}<n>${name.slice(m.index + m[0].length)}`)) : [])]
}

// `given`: [{ name, to, at, base }]. One row a page, of the link given last; no file, no row.
export function toOpen(given, now, stat = statSync) {
  const rows = [], seen = new Set()
  for (const { name, to, at, base } of [...given].sort((a, b) => b.at - a.at)) {
    const open = place(to, base)
    const names = open ? same(open) : []
    if (!open || names.some((n) => seen.has(n)) || !near(open)) continue
    let changed = 0
    if (open.path) { try { changed = stat(open.path).mtimeMs } catch { continue } }
    const later = changed > at + 60e3 ? `, changed ${clock(changed, now)}` : ""
    for (const n of names) seen.add(n)
    rows.push({ key: `open:${open.web ?? open.path}`, at, title: name, footer: `given ${clock(at, now)}${later}`, open })
  }
  return rows
}

// a page by its own name and by the name of what it leads to. On macOS a file can carry a mark beside its text that
// `open` obeys before the name: it is an alias of a program, or this one file opens with a program of its own
function isPage(path) {
  try {
    if (![path, realpathSync(path)].every((p) => PAGES.has(extname(p).toLowerCase())) || !statSync(path).isFile()) return false
    return process.platform !== "darwin" || !/com\.apple\.(FinderInfo|ResourceFork|LaunchServices\.OpenWith)/.test(execFileSync("/usr/bin/xattr", [realpathSync(path)], { encoding: "utf8", timeout: 2000 }))
  } catch { return false }
}

// [program, arguments, how to start it] that shows it. What is no page is shown selected in its folder, never opened:
// macOS starts a folder that is an app, and Windows starts `docs.bat` when it is asked for the folder `docs` beside it
export function shows(open, system = process.platform, env = process.env) {
  const what = open.web ?? open.path, page = !!open.web || isPage(open.path)
  if (system === "win32") {
    const root = env.SystemRoot ?? "C:\\Windows"
    if (open.web) return [join(root, "System32", "rundll32.exe"), ["url.dll,FileProtocolHandler", what]]
    const quoted = `"${what.replaceAll('"', "")}"` // no file name holds one; left in, it would begin another argument
    return [join(root, "explorer.exe"), [page ? quoted : `/select,${quoted}`], { windowsHide: false, windowsVerbatimArguments: true }]
  }
  if (system === "darwin") return ["/usr/bin/open", page ? [what] : ["-R", what]]
  return ["xdg-open", [page ? what : dirname(what)]]
}
