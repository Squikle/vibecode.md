// What the pop-up's plug-in draws, in a file of its own: if it does not load, /whatsup still opens.
import { createSignal, onCleanup } from "solid-js"

// a row in the theme's colour for a warning, for facts that are old
export const amber = (context) => (text) => () => <span style={{ fg: context.theme?.text?.feedback?.warning?.base ?? "#e69500" }}>{text}</span>

// the count in the footer, read every 5 s; a left click opens the pop-up
export function count(context, read, open) {
  context.ui.slot({ append: "prompt.footer.status", render: () => {
    const [text, set] = createSignal(read()), timer = setInterval(() => set(read()), 5000)
    onCleanup(() => clearInterval(timer))
    return <box flexShrink={0} onMouseUp={(ev) => { if (!ev?.button) open() }}><text wrapMode="none" fg={context.theme?.text?.muted}>{text()}</text></box>
  } })
}
