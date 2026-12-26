// push: may the coordinator's plain `git push` go out? The owner's words, the tests and the reviews are read by the kit's own code,
// `branch/asked.py`; this hands the call over and gives back {command}, what runs in its place, or {why}. One that cannot be looked at
// is refused.
import { fileURLToPath } from "node:url"
import { launch } from "./program.mjs"

const ASKED = fileURLToPath(new URL("../branch/asked.py", import.meta.url)), LIMIT_MS = 240000  // it asks the server first

export const asked = (root, call, { python = process.platform === "win32" ? "python" : "python3" } = {}) => new Promise((done) => {
  let said = "", out = ""
  const no = (why) => done({ why: `git-guard: this push could not be looked at (${why}); fix: try again, else tell the owner; nothing went out` })
  const child = launch(python, ["-I", "-X", "utf8", ASKED], { cwd: root, timeout: LIMIT_MS, stdio: ["pipe", "pipe", "pipe"] })
  child.on("error", (x) => no(x.message))
  child.stderr.setEncoding("utf8").on("data", (x) => { said += x })
  child.stdout.setEncoding("utf8").on("data", (x) => { out += x })
  child.stdin.on("error", () => {})  // it ended before it read: `close` tells
  child.on("close", (code) => {
    if (code === 0) try {
      const { command } = JSON.parse(out)
      if (/^git -C '[^']+' push /.test(command)) return done({ command })
    } catch { /* said below */ }
    const lines = said.split("\n").map((x) => x.trim()).filter(Boolean), why = lines.findLast((x) => x.startsWith("gate: "))
    return code && why ? done({ why: why.replace(/^gate: /, "git-guard: nothing went out: ") }) : no((lines.at(-1) ?? `it ended with ${code}`).slice(0, 300))
  })
  child.stdin.end(JSON.stringify(call))
})
