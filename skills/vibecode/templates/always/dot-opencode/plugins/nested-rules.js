// nested-rules: a folder's own AGENTS.md reaches a session that works in another worktree of the same repository.
// OpenCode loads a nested AGENTS.md when a read or a listing targets a file under it, but only below the folder the
// session started in (measured on 2.4.1: a read of `<repo>-wt/<lane>/tools/x.py` from a session started in the main
// tree loads none of that lane's nested files). So after a `read`, `list` or `glob` whose path lies in another worktree
// of this repository, each AGENTS.md between that path and its worktree's top (the top excluded: the session has the
// root file already) is put once into the session's instructions, nearest first, as OpenCode does below the start
// folder. A path below the start folder, in no worktree or in another repository is left to OpenCode. A crash or an
// unreadable file adds nothing and says so on stderr.
import { createHash } from "node:crypto"
import { existsSync, readFileSync, statSync } from "node:fs"
import { dirname, isAbsolute, join, relative, resolve } from "node:path"

export const TOOLS = new Set(["read", "list", "glob"])
const RULES = "AGENTS.md"

const norm = (p) => (process.platform === "win32" ? resolve(p).toLowerCase() : resolve(p))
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

// [[absolute path, text], ...] of the nested AGENTS.md files a target in another worktree brings, nearest first.
export function rulesFor(target, start) {
  if (!target || !start) return []
  const path = resolve(start, String(target))
  if (inside(path, start)) return []
  const top = topOf(existsSync(path) && statSync(path).isDirectory() ? path : dirname(path))
  if (!top || commonOf(top) === "" || commonOf(top) !== commonOf(topOf(resolve(start)) || start)) return []
  const out = []
  let d = existsSync(path) && statSync(path).isDirectory() ? path : dirname(path)
  for (; inside(d, top) && norm(d) !== norm(top); d = dirname(d)) {
    const file = join(d, RULES)
    if (existsSync(file)) out.push([file, readFileSync(file, "utf8")])
  }
  return out
}

// An entry's key must match ^[a-z0-9][a-z0-9._-]*$ (OpenCode 2.4.1 refuses a path): the path's sha1, 16 hex digits.
export const keyOf = (file) => `nested-rules.${createHash("sha1").update(norm(file)).digest("hex").slice(0, 16)}`

const targetOf = (input) => input?.path ?? input?.filePath ?? input?.file_path ?? ""

export default {
  id: "nested-rules",
  async setup(ctx) {
    const start = ctx.location?.directory ?? process.cwd()
    const put = new Map() // sessionID -> Set of files already put
    await ctx.tool.hook("execute.after", async (e) => {
      try {
        if (e?.status !== "completed" || !TOOLS.has(e?.tool) || !e.sessionID) return
        const done = put.get(e.sessionID) ?? put.set(e.sessionID, new Set()).get(e.sessionID)
        for (const [file, text] of rulesFor(targetOf(e.input), start)) {
          if (done.has(norm(file))) continue
          await ctx.session.instructions.entry.put({ sessionID: e.sessionID, key: keyOf(file), value: `Instructions from: ${file}\n${text}` })
          done.add(norm(file))
        }
      } catch (x) {
        console.error(`[nested-rules] ${x?.message ?? x}`)
      }
    })
  },
}
