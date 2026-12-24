// lane: whose tree a path lies in. The owner's yes of 2026-12-21: a builder undoes and deletes files inside its own
// lane; the main checkout and every other lane stay closed, also when they lie in the temp folder, and so does what a
// link inside the lane points at. Paths are compared by their real path. Read at each call: a lane comes and goes.
import { createHash } from "node:crypto"
import { lstatSync, readdirSync, readFileSync, realpathSync, statSync } from "node:fs"
import { tmpdir } from "node:os"
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path"
import { runSync } from "./program.mjs"
import { branchOf, hostOf, mainTree, root as rootOf } from "./root.mjs"

export const real = (p) => {  // links resolved; a missing tail kept as is
  try { return realpathSync.native(p) } catch { return dirname(p) === p ? p : join(real(dirname(p)), basename(p)) }
}
const self = (p) => (dirname(p) === p ? p : join(real(dirname(p)), basename(p)))  // a link's own place, not its target
export const inside = (p, dir) => {  // `p` is `dir` or under it (path.relative is case-blind on Windows)
  const r = relative(dir, p)
  return r !== ".." && !r.startsWith(".." + sep) && !isAbsolute(r)
}
const isLink = (p) => { try { return lstatSync(p).isSymbolicLink() } catch { return false } }  // a junction too

function batches(work) {  // [{id, tree}] of every batch whose lane stands
  let names = []
  try { names = readdirSync(work) } catch { return [] }
  return names.flatMap((n) => {
    try {
      const b = JSON.parse(readFileSync(join(work, n, "batch.json"), "utf8"))
      return b.tree ? [{ id: b.id, tree: resolve(b.tree) }] : []
    } catch { return [] }
  })
}

export function sessionIds(root, role, batch) {  // the engine's `session_id`, with the checkout as git and as Windows spell it
  return [...new Set([root.replace(/\\/g, "/"), root])]
    .map((r) => "ses_kit" + createHash("sha256").update(`${r}|${role}|${batch}`).digest("hex").slice(0, 24))
}

function linkedOut(dir, top) {  // a link in `dir` or under it that leaves `top`
  let list
  try { list = readdirSync(dir, { withFileTypes: true }) } catch { return false }
  return list.some((e) => {
    const p = join(dir, e.name)
    return e.isSymbolicLink() ? !inside(real(p), top) : e.isDirectory() && linkedOut(p, top)
  })
}

function matches(path) {  // the paths a wildcard names; after its first folder level only that folder is known
  const at = path.search(/[*?[]/)
  if (at < 0) return [path]
  const dir = resolve(path.slice(0, at).replace(/[^\\/]*$/, "") || "."), tail = path.slice(path.slice(0, at).search(/[^\\/]*$/))
  if (/[\\/]./.test(tail)) return [dir]
  const like = new RegExp("^" + tail.replace(/[\\/]$/, "")
    .split(/\[[^\]]*\]|[*?[]/).map((x) => x.replace(/[.+^${}()|\]\\]/g, "\\$&")).join(".*") + "$", "i")
  let named = []
  try { named = readdirSync(dir).filter((n) => like.test(n)) } catch { return [dir] }
  return named.length ? named.map((n) => join(dir, n)) : [join(dir, "none")]  // nothing there: judged by its folder
}

const firstTree = (root) => { try { return mainTree(root) } catch { return root } }  // no repository: nothing is a lane
// the guards' own files and the records, in a project and in the kit
const GUARDS = /^(\.git|\.kit|\.opencode|\.work|tools[\\/]kit|core[\\/](guard|roles)|opencode\.jsonc?)([\\/]|$)/i
const ID = /^[a-z0-9][a-z0-9._-]{0,59}$/  // a batch id

function trees(first) {  // the real path of every tree `git worktree list` names; null: git failed
  try {
    return runSync("git", ["-C", first, "worktree", "list", "--porcelain"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 })
      .split("\n").filter((l) => l.startsWith("worktree ")).map((l) => real(l.slice(9).trim()))
  } catch { return null }
}

export function lanes({ root, role, ownLane, session }) {
  // {lane: its own lane or "", id: the job of this session, or undefined; own(dirs): may this role undo in that tree; tree(dirs, name): does git read `name` as a closed worktree's last
  // folders; plain(dirs, path, absolute): does it lie in this checkout, in no worktree nested there, and is no guard's
  // own file; place(dirs, path, absolute, deep): "own" (its lane, the temp folder), "closed" or "" for a delete}. The own
  // lane follows from the session id alone: `jobs/<id>` of the hidden folder (`<main>-wt/<id>` without one) where the id hashes to it, and only when git lists that
  // folder as a worktree; no file an agent writes opens one
  const top = real(root), first = real(firstTree(root)), work = join(first, ".work"), host = hostOf(first) && real(hostOf(first))
  const wt = host ? join(first, "jobs") : first + "-wt", his = host ? trees(host) : [], ours = trees(first)
  const read = his && ours && [...ours, ...his], listed = read ?? [], same = (a, b) => relative(a, b) === ""
  let names = []
  try { names = readdirSync(wt).filter((n) => ID.test(n)) } catch { /* no lanes */ }
  const id = session ? names.find((n) => [...new Set([root, first])]
    .some((r) => sessionIds(r, role, n).includes(session))) : undefined
  const at = id && ownLane ? real(join(wt, id)) : ""  // a lane folder that is itself a link leads to another tree: no lane
  let lane = at && same(at, join(real(wt), id)) && listed.some((t) => same(t, at)) ? at : ""
  const others = [...batches(work).map((b) => real(b.tree)), ...listed.filter((t) => inside(t, real(wt)))]
    .filter((t) => !lane || !same(t, lane))
  const around = host ? [top, first, host] : []  // these hold the lanes
  const closed = [top, first, ...(host ? [host] : []), ...others, ...(read ? [] : [real(wt)])]  // not known which trees stand there: all
  if (lane && closed.some((c) => (inside(lane, c) && !around.some((a) => same(a, c))) || inside(c, lane))) lane = ""  // never main, never around another tree
  const temp = real(tmpdir())

  const standing = (dirs) => {  // the folder after each `cd`, "" when one is not there: that `cd` fails, the next call still runs
    let at = ""
    for (const d of dirs ?? []) {
      at = resolve(at || ".", d)
      try { if (!statSync(at).isDirectory()) return "" } catch { return "" }
    }
    return at
  }
  const own = (dirs) => {
    const at = standing(dirs), tree = at && rootOf(real(at))
    if (!tree) return false
    if (lane && inside(tree, lane)) return true
    return inside(tree, temp) && tree !== temp && !closed.some((c) => inside(tree, c)) && branchOf(tree) !== "main"
  }
  const one = (p, deep) => {
    const spots = [p, self(p)]  // as named, and where it really lies
    const kit = join(work, "kit")
    if (spots.some((s) => inside(s, kit) || inside(kit, s))) return "closed"
    if (lane && spots.some((s) => inside(s, lane) || inside(lane, s))) {
      const r = spots[1], rest = relative(lane, r)
      if (!rest || !inside(r, lane) || /^\.git([\\/]|$)/i.test(rest)) return "closed"
      if (isLink(r)) return inside(real(r), lane) ? "own" : "closed"
      return linkedOut(r, lane) ? "closed" : "own"
    }
    const records = inside(spots[1], work) && spots[1] !== work  // `work` is a real path: the typed one may come by a link
    if (!records && spots.some((s) => closed.some((c) => inside(s, c) || inside(c, s)))) return "closed"
    return inside(spots[1], temp) && spots[1] !== temp ? "own" : ""
  }
  const place = (dirs, path, absolute, deep) => {
    const at = absolute ? "" : standing(dirs)
    if (!absolute && !at) return ""
    const p = resolve(at || ".", path), wild = /[*?[]/.test(path)
    const named = wild ? matches(p) : [p]
    const all = wild && deep ? [...named, resolve(p.slice(0, p.search(/[*?[]/)).replace(/[^\\/]*$/, "") || ".")] : named
    const got = all.map((x) => one(x))
    return got.includes("closed") ? "closed" : got.length && got.every((g) => g === "own") ? "own" : ""
  }
  const tree = (dirs, name) => {  // git takes such a name before it looks for a folder; the own lane is not asked here
    try { const its = real(mainTree(rootOf(standing(dirs)))); if (!same(its, first) && !(host && same(its, host))) return false } catch { /* folder not read: ask */ }
    const slashed = (p) => "/" + p.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase()
    return [first, ...listed, ...others].some((t) => slashed(t).endsWith(slashed(name)) && !(lane && same(t, lane))
      && one(t) !== "own")
  }
  const plain = (dirs, path, absolute) => {
    if (!read) return false  // a worktree may lie nested there
    const at = absolute ? "" : standing(dirs)
    if (!absolute && !at) return false
    const p = resolve(at || ".", path)
    return (/[*?[]/.test(path) ? matches(p) : [p]).map(self).every((s) => inside(s, top) && !same(s, top)
      && !GUARDS.test(relative(top, s)) && ![...closed, ...listed].some((c) => !same(c, top) && inside(s, c)))
  }
  return { lane, id, own, place, tree, plain }
}
