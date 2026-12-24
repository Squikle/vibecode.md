/** @jsxImportSource @opentui/solid */
// The small sign before the folder's path under the input box: this chat's folder is a project on the kit. OpenCode draws
// it in every tab, whichever project it came from, so it asks for the folder of the chat that is shown.
import { useTerminalDimensions } from "@opentui/solid"
import { createMemo, Show } from "solid-js"
import { onCore } from "./on_core.js"

const PINK = "#FF22BC" // of the start picture: the one that reads well on a dark and on a light ground
const WIDE = 100 // columns: with fewer the path needs the room of the word

export default {
  id: "vibecode.mark",
  setup(context) {
    function Mark(props) {
      const size = useTerminalDimensions()
      const folder = createMemo(() => {
        try {
          const chat = props.input?.sessionID
          return (chat ? context.data.session.get(chat)?.location : context.location ?? context.data.location.default())?.directory
        } catch {}
      })
      const on = createMemo(() => {
        try {
          return onCore(folder())
        } catch {}
      })
      return (
        <Show when={on()}>
          <text flexShrink={0} wrapMode="none" fg={context.theme?.text?.muted}>
            <span style={{ fg: PINK }}>◆</span>
            {size().width < WIDE ? "" : " vibecode"}
          </text>
        </Show>
      )
    }
    try {
      return context.ui.slot({ prepend: "prompt.footer.status", render: (input) => <Mark input={input} /> })
    } catch {} // a version without this place: no sign, and nothing else is missing
  },
}
