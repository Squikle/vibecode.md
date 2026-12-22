// Written by `kit deploy`, which puts the guard's name for GUARD: loads it from the kit's copy. No logic belongs here.
// Without one of the two in HARD no shell command is safe, so each is refused until its guard loads. The path must stand
// in the import as plain text: OpenCode then loads a changed guard at once, a computed path only at its next start.
const HARD = ["git-guard", "outside"]
const name = "GUARD"
let guard
try {
  guard = (await import("../../tools/kit/guard/GUARD.js")).default
  if (guard?.id !== name || typeof guard.setup !== "function") throw new Error(`it exports no guard ${name}`)
} catch (e) {
  const why = `gate: ${name} did not load: ${e?.message ?? e}; fix: the owner runs in a terminal: git checkout HEAD -- tools/kit/guard`
  guard = {
    id: `${name}-refusing`,
    async setup(ctx) {
      console.error(why)
      if (!HARD.includes(name)) return
      await ctx.tool.hook("execute.before", async (call) => {
        if (call?.tool === "shell" || call?.tool === "bash") throw new Error(why)
      })
    },
  }
}
export default guard
