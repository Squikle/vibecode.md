// What the plugin `.opencode/plugins/alive-alarm.js` appends to a top-level prompt: `ALERT critical off` lines for a
// system of your own that stopped beating, and the routine miner's `SCRIPT?` lines (`tools/work/mine.py`). A few small
// JSON reads and one stat per system, synchronous: well under 1 ms a turn.
//
// Watched: every job of `tools/jobs/jobs.json` this checkout runs, its max age every + max(60 min, every / 4), then the
// systems of the optional `tools/work/critical.json` = {"systems": [{"name", "max_min", "restart", "os"?: [...]}],
// "jobs"?: overrides of JOBS}; each touches `<main tree>/.work/watch/alive/<name>` when it runs (a beat). The twin of
// `tools/work/alive.py`.
import { mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"

const json = (path) => JSON.parse(readFileSync(path, "utf8"))

export const JOBS = { manifest: "tools/jobs/jobs.json", grace_min: 60, grace_part: 4,
  restart: "python3 -I -X utf8 tools/jobs/jobs.py sync --apply" }
export const PI_RESTART = "open the coordinator's pi chat (`pi \"/coordinator\"`): .pi/extensions/jobs.ts runs the jobs there"
const UNIT = { minute: 1, hour: 60, day: 1440 }

export function minutes(every) {
  const m = /^\s*(\d+)\s*(minute|hour|day)s?\s*$/.exec(every)
  if (!m) throw new Error(`an interval alive.mjs can't read: ${JSON.stringify(every)}`)
  return Number(m[1]) * UNIT[m[2]]
}

function optional(path, none) {
  try {
    return json(path)
  } catch (e) {
    if (e?.code === "ENOENT") return none
    throw e
  }
}

const isFile = (path) => {
  try {
    return statSync(path).isFile()
  } catch {
    return false
  }
}

export function systems(root, platform = process.platform) {
  const here = (s) => !s.os || s.os.includes(platform)
  const reg = optional(join(root, "tools", "work", "critical.json"), {})
  const out = (reg.systems ?? []).filter(here)
  const jobs = { ...JOBS, ...(reg.jobs ?? {}) }
  if (isFile(join(root, ".pi", "extensions", "jobs.ts"))) jobs.restart = PI_RESTART  // a pi seat: no automation
  const man = optional(join(root, jobs.manifest), null)
  for (const j of man === null ? [] : man.jobs) {
    if (!here(j) || !isFile(join(root, j.run[0]))) continue
    const every = minutes(j.every)
    out.push({ name: j.name, max_min: every + Math.max(jobs.grace_min, Math.floor(every / jobs.grace_part)),
      restart: jobs.restart })
  }
  return out
}

const ago = (m) => (m < 120 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`)

// When the alarm first looked (`<work>/watch/alive-since`, ms, written then; alive.py shares it): a job with no beat
// yet is off only once its limit has passed since (review3 N8: a fresh project's jobs are not due yet, not off).
export function since(work, nowMs) {
  const p = join(work, "watch", "alive-since")
  try {
    const t = Number(readFileSync(p, "utf8").trim())
    if (Number.isFinite(t) && t > 0) return t
  } catch {}
  try {
    mkdirSync(join(work, "watch"), { recursive: true })
    writeFileSync(p, `${nowMs}\n`)
  } catch {}
  return nowMs
}

export function alerts(work, nowMs, root, platform = process.platform) {
  let known
  try {
    known = systems(root, platform)
  } catch (e) {
    return [`ALERT critical off: the jobs manifest or tools/work/critical.json can't be read (${e.message})`]
  }
  const out = [], first = since(work, nowMs)
  for (const s of known) {
    let age
    try {
      age = Math.floor((nowMs - statSync(join(work, "watch", "alive", s.name)).mtimeMs) / 60000)
    } catch {
      if (nowMs - first <= s.max_min * 60000) continue
      out.push(`ALERT critical off: ${s.name}, no beat yet; restart: ${s.restart}`)
      continue
    }
    if (age > s.max_min) out.push(`ALERT critical off: ${s.name}, last beat ${ago(age)} ago; restart: ${s.restart}`)
  }
  return out
}

// The routine miner's nag: the top `n` of `<work>/flow/candidates.json`'s `nag` whose text in `<work>/flow/known.json`
// (keyed by routine or short id) is still the run's `known` (a new one settled, or a `growing` one settled anew, drops
// at once), as `SCRIPT? <id> <routine> <calls>/<sessions> <k chars>`. The twin of `tools/work/mine.py`'s `shown`;
// nothing when the miner has not run.
export function scripts(work, n = 3) {
  let nag, known
  try {
    nag = json(join(work, "flow", "candidates.json")).nag ?? []
  } catch {
    return []
  }
  try {
    known = json(join(work, "flow", "known.json"))
  } catch {
    known = {}
  }
  const said = (c) => {
    const got = known[c.routine] ?? known[c.id]
    return got == null ? null : String(got)
  }
  return nag.filter((c) => said(c) === (c.known ?? null)).slice(0, n).map((c) => c.line)
}

// The plugin speaks on change: of `lines`, what session `sessionID` has not been shown. An ALERT (keyed by its text
// without the age, so a growing age is no change) when new, or again after REPEAT_MS unchanged; one gone and back is
// new. The SCRIPT? lines, keyed by their id set, all of them when the set changed and the last show is SCRIPT_MS old.
// State: `<work>/watch/alive-shown.json`, per session (a line seen in one is new to another), a session quiet KEEP_MS
// dropped; written only when it changed.
export const REPEAT_MS = 2 * 3600e3
export const SCRIPT_MS = 24 * 3600e3
export const KEEP_MS = 2 * 24 * 3600e3
const SCRIPT = "SCRIPT? "
const alertKey = (line) => line.replace(/last beat .+? ago/, "last beat")

export function due(work, sessionID, lines, nowMs) {
  const path = join(work, "watch", "alive-shown.json")
  let all
  try {
    all = json(path)
  } catch {
    all = {} // none yet, or torn: each line is said once more
  }
  const was = all[sessionID] ?? { alerts: {}, scripts: [], scriptsAt: 0 }
  const now = { alerts: {}, scripts: was.scripts, scriptsAt: was.scriptsAt }
  const out = []
  for (const line of lines.filter((l) => !l.startsWith(SCRIPT))) {
    const key = alertKey(line)
    const at = was.alerts[key]
    const say = at == null || nowMs - at >= REPEAT_MS
    now.alerts[key] = say ? nowMs : at
    if (say) out.push(line)
  }
  const scripts = lines.filter((l) => l.startsWith(SCRIPT))
  const ids = scripts.map((l) => l.split(" ")[1]).sort()
  if (ids.length && ids.join(" ") !== was.scripts.join(" ") && nowMs - was.scriptsAt >= SCRIPT_MS) {
    out.push(...scripts)
    Object.assign(now, { scripts: ids, scriptsAt: nowMs })
  }
  const next = { ...all, [sessionID]: { ...now, at: was.at } }
  if (out.length || JSON.stringify(now.alerts) !== JSON.stringify(was.alerts)) next[sessionID].at = nowMs
  for (const [s, v] of Object.entries(next)) if (!(nowMs - (v.at ?? 0) < KEEP_MS)) delete next[s]
  if (JSON.stringify(next) !== JSON.stringify(all)) {
    mkdirSync(dirname(path), { recursive: true })
    writeFileSync(`${path}.${process.pid}`, JSON.stringify(next))
    renameSync(`${path}.${process.pid}`, path) // whole or not at all: a reader never sees half a file
  }
  return out
}

// `<main tree>/.work` for a checkout: a worktree's `.git` file names its gitdir, whose `commondir` leads to the main
// tree's `.git`.
export function mainWork(root) {
  const dotgit = join(root, ".git")
  let common = dotgit
  try {
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dotgit, "utf8"))
    if (m) {
      const gitdir = resolve(root, m[1])
      common = resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim())
    }
  } catch {
    // a folder `.git` (the main tree itself) or no git: this checkout's own `.work`
  }
  return join(dirname(common), ".work")
}
