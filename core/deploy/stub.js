// Written by `kit deploy`: loads the guard named like this file from the kit's copy. No logic belongs here. Without one
// of the two in HARD no shell command is safe, so each is refused until its guard loads.
const HARD = ["git-guard", "outside"]
const name = decodeURIComponent(new URL(import.meta.url).pathname).split("/").pop().replace(/\.js$/, "")
let guard
try {
  guard = (await import(`../../tools/kit/guard/${name}.js`)).default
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
