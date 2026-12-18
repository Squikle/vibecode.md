// nested-rules (pi): a folder's own AGENTS.md reaches the pi session that works under it. pi loads context files only
// from its working folder and that folder's parents (docs/configuration.md, "Context files"), never a nested one, so
// `docs/AGENTS.md`, `docs/workflow/AGENTS.md`, `tools/AGENTS.md` and `.pi/AGENTS.md` would never load. After a
// `read`, `ls`, `find` or `grep` whose path lies below the session's folder, or in another worktree of the same
// repository, each AGENTS.md between that path and the top (the session's folder, or that worktree's top; the top
// excluded: pi has the root file already) is appended once per session to that call's result, nearest first, as
// OpenCode puts a nested file into its session on a read (.opencode/plugins/nested-rules.js). A failed call, another
// tool or a path outside both adds nothing; an unreadable file is left out; nothing here throws.
import { existsSync, readFileSync, statSync } from "node:fs"
import { dirname, isAbsolute, join, relative, resolve } from "node:path"

const TOOLS = new Set(["read", "ls", "find", "grep"])

const inside = (top: string, p: string) => {
  const r = relative(top, p)
  return !r.startsWith("..") && !isAbsolute(r)
}

// The repository's shared `.git` folder of the checkout at `top` (a worktree's `.git` file names its gitdir, whose
// `commondir` is the main tree's `.git`); "" when `top` has no `.git`.
export function commonDir(top: string): string {
  const dotgit = join(top, ".git")
  try {
    if (statSync(dotgit).isDirectory()) return resolve(dotgit)
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dotgit, "utf8"))
    if (!m) return ""
    const gitdir = resolve(top, m[1])
    return resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim())
  } catch {
    return ""
  }
}

// The top a nested file is looked for below: the session's folder when `dir` is under it, else the top of the
// worktree holding `dir` when it shares the session's repository; "" otherwise.
export function topOf(dir: string, cwd: string): string {
  if (inside(cwd, dir)) return cwd
  const there = gitTop(dir), here = gitTop(cwd)
  return there && here && commonDir(there) && commonDir(there) === commonDir(here) ? there : ""
}

// The nearest folder at or above `d` holding a `.git`; "" when none does.
function gitTop(d: string): string {
  for (; ; d = dirname(d)) {
    if (existsSync(join(d, ".git"))) return d
    if (d === dirname(d)) return ""
  }
}

// The nested rules a call on `path` brings, nearest first, each once per `seen`: [[file, text]].
export function rulesFor(path: string, cwd: string, seen: Set<string>): [string, string][] {
  const abs = resolve(cwd, path || ".")
  let dir = abs
  try {
    if (!statSync(abs).isDirectory()) dir = dirname(abs)
  } catch {
    dir = dirname(abs)
  }
  const top = topOf(dir, resolve(cwd))
  const out: [string, string][] = []
  for (let d = dir; top && d !== top && inside(top, d); d = dirname(d)) {
    const f = join(d, "AGENTS.md")
    if (seen.has(f) || !existsSync(f)) continue
    try {
      out.push([f, readFileSync(f, "utf8")])
      seen.add(f)
    } catch (e: any) {
      console.error(`[nested-rules] ${f} not read: ${e?.code ?? e?.message ?? e}`)
    }
  }
  return out
}

const render = (found: [string, string][]) =>
  found.map(([f, t]) => `Rules of ${f} (nested-rules; the root rules hold too):\n\n${t.trim()}`)

export default function (pi: any) {
  let seen = new Set<string>()
  pi.on("session_start", async () => {
    seen = new Set<string>()
  })
  // claude-sub.ts's PostToolUse hook: Claude Code's own Read, Grep and Glob run inside the CLI, past `tool_result`
  ;(globalThis as any).__piNestedRules = (path: string, cwd: string) => render(rulesFor(path, cwd, seen)).join("\n\n")
  pi.on("tool_result", async (event: any, ctx: any) => {
    try {
      if (event.isError || !TOOLS.has(event.toolName)) return
      const text = render(rulesFor(String(event.input?.path ?? "."), ctx.cwd, seen))
      if (!text.length) return
      return { content: [...(event.content ?? []), ...text.map((t) => ({ type: "text", text: t }))] }
    } catch (e: any) {
      console.error(`[nested-rules] ${e?.message ?? e}`)
    }
  })
}
