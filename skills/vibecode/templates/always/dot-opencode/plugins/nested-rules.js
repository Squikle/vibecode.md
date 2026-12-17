// nested-rules: a folder's own AGENTS.md reaches a session that works in another worktree of the same repository.
// OpenCode loads a nested AGENTS.md when a read or a listing targets a file under it, but only below the folder the
// session started in (measured on 2.4.1: a read of `<repo>-wt/<lane>/tools/x.py` from a session started in the main
// tree loads none of that lane's nested files). So after a `read`, `list` or `glob` whose path lies in another worktree
// of this repository, each AGENTS.md between that path and its worktree's top (the top excluded: the session has the
// root file already) is put once into the session's instructions, nearest first, as OpenCode does below the start
// folder. A path below the session's start folder, in no worktree or in another repository is left to OpenCode. A
// crash adds nothing, an unreadable file is left out; both say so on stderr.
import { createHash } from "node:crypto"
import { existsSync, readFileSync, realpathSync, statSync } from "node:fs"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"

export const TOOLS = new Set(["read", "list", "glob"])
const RULES = "AGENTS.md"

// A path with its nearest existing folder's links resolved: git writes a worktree's real path, a session may name a
// linked one (macOS's /var is /private/var; a junction on Windows).
const real = (p) => {
  for (let d = resolve(p), rest = ""; ; rest = join(basename(d), rest), d = dirname(d)) {
    try {
      return join(realpathSync.native(d), rest)
    } catch {
      if (dirname(d) === d) return resolve(p)
    }
  }
}
const norm = (p) => (process.platform === "win32" ? real(p).toLowerCase() : real(p))
const inside = (p, top) => {
  const r = relative(norm(top), norm(p))
  return r === "" || (!!r && !r.startsWith("..") && !isAbsolute(r))
}

// The folder holding `.git` at or above `p` (a worktree's top), or "".
export function topOf(p) {
  for (let d = p; ; d = dirname(d)) {
    if (existsSync(join(d, ".git"))) return d
    if (dirname(d) === d) return ""
  }
}

// The repository's shared git folder of a worktree's top: `.git` itself, or the parent of the parent of the folder a
// `.git` file names (`gitdir: <repo>/.git/worktrees/<name>`).
export function commonOf(top) {
  const dot = join(top, ".git")
  try {
    if (statSync(dot).isDirectory()) return norm(dot)
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dot, "utf8"))
    if (!m) return ""
    const gitdir = resolve(top, m[1])
    return norm(existsSync(join(gitdir, "commondir")) ? resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim()) : gitdir)
  } catch {
    return ""
  }
}

// [[absolute path, text], ...] of the nested AGENTS.md files a target in another worktree brings, nearest first; a
// file in `skip` (normalized paths: already put) is not read again, an unreadable one is left out and said on stderr.
export function rulesFor(target, start, skip = new Set()) {
  if (!target || !start) return []
  const path = resolve(start, String(target))
  if (inside(path, start)) return []
  let d = existsSync(path) && statSync(path).isDirectory() ? path : dirname(path)
  const top = topOf(d)
  const common = top && commonOf(top)
  if (!common || common !== commonOf(topOf(resolve(start)) || start)) return []
  const out = []
  for (; inside(d, top) && norm(d) !== norm(top); d = dirname(d)) {
    const file = join(d, RULES)
    if (skip.has(norm(file)) || !existsSync(file)) continue
    try {
      out.push([file, readFileSync(file, "utf8")])
    } catch (x) {
      console.error(`[nested-rules] ${file}: ${x?.message ?? x}`)
    }
  }
  return out
}

// An entry's key must match ^[a-z0-9][a-z0-9._-]*$ (OpenCode 2.4.1 refuses a path): the path's sha1, 16 hex digits.
export const keyOf = (file) => `nested-rules.${createHash("sha1").update(norm(file)).digest("hex").slice(0, 16)}`

const targetOf = (input) => input?.path ?? input?.filePath ?? input?.file_path ?? ""

// The folder a session started in: its own, as git-guard reads it (one server serves sessions of several folders).
async function startOf(ctx, sessionID) {
  try {
    const s = await ctx.session.get({ sessionID })
    const info = s?.data ?? s
    return info?.location?.directory ?? info?.directory ?? ctx.location?.directory ?? process.cwd()
  } catch {
    return ctx.location?.directory ?? process.cwd()
  }
}

export default {
  id: "nested-rules",
  async setup(ctx) {
    const put = new Map() // sessionID -> {start, done: Set of files already put}
    await ctx.tool.hook("execute.after", async (e) => {
      try {
        if (e?.status !== "completed" || !TOOLS.has(e?.tool) || !e.sessionID) return
        if (!put.has(e.sessionID)) put.set(e.sessionID, { start: await startOf(ctx, e.sessionID), done: new Set() })
        const { start, done } = put.get(e.sessionID)
        for (const [file, text] of rulesFor(targetOf(e.input), start, done)) {
          await ctx.session.instructions.entry.put({ sessionID: e.sessionID, key: keyOf(file), value: `Instructions from: ${file}\n${text}` })
          done.add(norm(file))
        }
      } catch (x) {
        console.error(`[nested-rules] ${x?.message ?? x}`)
      }
    })
  },
}
