// The name OpenCode looks for in a plugin's folder: the `vibecode` command hands it this one. Without the sign nothing is said.
let sign = { id: "vibecode.mark", setup() {} }
try {
  sign = (await import("./sign.tsx")).default
} catch {}
export default sign
