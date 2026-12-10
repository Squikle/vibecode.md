// pacer's limits panel in the sidebar (sidebar.content): every set-up subscription's limits, by provider, then
// model group, then window (tui-core.js limitLines over `pacer.py limits --json`). Its own file so a JSX failure
// leaves the pop-up and the footer alone (tui.js imports it in a try). lines() is re-read every 5 s.
import { createSignal, onCleanup, For } from "solid-js"

export function mountLimits(context, lines) {
  const base = context.theme?.text?.base
  const muted = context.theme?.text?.muted ?? base
  return context.ui.slot({
    append: "sidebar.content",
    render: () => {
      const [n, setN] = createSignal(0)
      const t = setInterval(() => setN((x) => x + 1), 5000)
      onCleanup(() => clearInterval(t))
      const rows = () => { n(); try { return lines() } catch { return [] } }
      return (
        <box flexDirection="column">
          <For each={rows()}>{(l) => <text wrapMode="none" fg={l.startsWith("    ") ? muted : base}>{l}</text>}</For>
        </box>
      )
    },
  })
}
