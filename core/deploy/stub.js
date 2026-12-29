// Written by `kit deploy`, which puts the guard's name for GUARD: loads it from the kit's copy. No logic belongs here.
// Without one of those in HARD no command and no edit is safe, so each is refused until its guard stands. Without
// `model-there` a chat of the kit's roles may go to any provider, so none of them sends. The path must
// stand in the import as plain text: OpenCode then loads a changed guard at once, a computed path only at its next start.
const HARD = ["git-guard", "outside", "key-wall"]
const SHUT = ["shell", "bash", "write", "edit", "patch"] // `patch`: what a GPT model gets for the two before it
const name = "GUARD"
const top = decodeURIComponent(new URL("../..", import.meta.url).pathname).replace(/^\/(?=\w:)/, "").replace(/\/$/, "")
const text = (e) => `gate: ${name} did not load: ${e?.message ?? e}; fix: no chat of this project can mend it. The owner opens OpenCode in a folder without vibecode, as the home folder, and says there: run git -C "${top}" checkout HEAD -- tools/kit/guard`
let guard, broken
try {
  guard = (await import("../../tools/kit/guard/GUARD.js")).default
  if (guard?.id !== name || typeof guard.setup !== "function") throw new Error(`it exports no guard ${name}`)
} catch (e) {
  broken = text(e)
}

async function refuse(ctx, why) {
  console.error(why)
  if (name === "model-there") return ctx.session.hook("experimental.model.resolve", async (e) => {
    const chat = await ctx.session.get({ sessionID: e.sessionID }).catch(() => null), all = await ctx.agent.list()
    const agents = all?.data ?? all, at = e.kind === "primary" ? e.agent : (chat?.data ?? chat)?.agent ?? agents[0]?.id
    if (agents.some((a) => a.id === at && `${a.description}: `.startsWith(`The ${at} of the kit: `))) throw new Error(`Nothing was sent: ${why}`)
  })
  if (!HARD.includes(name)) return
  if (name === "key-wall") await ctx.tool.hook("execute.after", (call) => { // its results can hold a key: none is shown
    if (call?.status === "completed") call.result = { content: [{ type: "text", text: why }], metadata: {} }
    else if (call?.error) call.error = Object.assign(Object.create(Object.getPrototypeOf(call.error)), { message: why })
  })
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
      if (![...HARD, "model-there"].includes(name)) throw e
      await refuse(ctx, text(e))
      // A plugin that throws here loses its hooks, and its id was read before: only this command shows it as refusing.
      await ctx.command.transform((all) => all.add({ name: `${name}-refusing`, description: text(e), execute() { throw e } }))
    }
  },
}
