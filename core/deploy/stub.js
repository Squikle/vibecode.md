// Written by `kit deploy`, which puts the guard's name for GUARD: loads it from the kit's copy. No logic belongs here.
// Without one of the two in HARD no command and no edit is safe, so each is refused until its guard stands. The path must
// stand in the import as plain text: OpenCode then loads a changed guard at once, a computed path only at its next start.
const HARD = ["git-guard", "outside"]
const SHUT = ["shell", "bash", "write", "edit", "patch"] // `patch`: what a GPT model gets for the two before it
const name = "GUARD"
const text = (e) => `gate: ${name} did not load: ${e?.message ?? e}; fix: the owner runs in a terminal: git checkout HEAD -- tools/kit/guard`
let guard, broken
try {
  guard = (await import("../../tools/kit/guard/GUARD.js")).default
  if (guard?.id !== name || typeof guard.setup !== "function") throw new Error(`it exports no guard ${name}`)
} catch (e) {
  broken = text(e)
}

async function refuse(ctx, why) {
  console.error(why)
  if (!HARD.includes(name)) return
  await ctx.tool.hook("execute.before", async (call) => {
    if (SHUT.includes(call?.tool)) throw new Error(why)
  })
}

export default {
  id: broken ? `${name}-refusing` : name,
  async setup(ctx) {
    if (broken) return refuse(ctx, broken)
    try {
      return await guard.setup(ctx)
    } catch (e) {
      if (!HARD.includes(name)) throw e
      await refuse(ctx, text(e))
      // A plugin that throws here loses its hooks, and its id was read before: only this command shows it as refusing.
      await ctx.command.transform((all) => all.add({ name: `${name}-refusing`, description: text(e), execute() { throw e } }))
    }
  },
}
