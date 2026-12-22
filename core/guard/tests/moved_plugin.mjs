// git-guard.js over the role table its moved suite was written for. Each session's folder is the main checkout, and no
// hook is installed there: the suite runs plain git in it.
import { fileURLToPath } from "node:url"
import { plugin } from "../git-guard.js"

const roles = fileURLToPath(new URL("./moved_roles.json", import.meta.url))
export default { setup: (ctx) => plugin({ root: ctx.location?.directory ?? process.cwd(), roles, kit: "", begin: () => "" }).setup(ctx) }
