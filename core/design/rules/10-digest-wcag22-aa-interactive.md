# Digest: WCAG 2.2 AA essentials for a dense interactive app

> In my own words, written for reviewing a dense app (tree explorer, editor, split panes, menus, toolbars). The criterion levels were checked against the W3C Recommendation on 2026-11-25.
> Fixes and code patterns are in `04-jakub-better-accessibility.md`. This page is the checklist.

## TL;DR
- **Keyboard:** every action works by keyboard, focus is always visible and never hidden under sticky chrome, and focus never gets trapped by accident.
- **Contrast:** text 4.5:1. Icons that carry meaning, focus rings, the border or fill of a text field, and what alone shows a control or its state 3:1.
- **Targets:** at least **24×24 CSS px**, or enough spacing around them. This hits icon-only toolbars hardest.
- **Names:** every icon button has an accessible name, and the visible label is part of that name.
- **Popups:** tooltips and hover cards can be dismissed with Esc, can be hovered, and stay open until the pointer or focus leaves, they are dismissed, or what they say no longer holds.
- **Drag:** every drag (splitter resize, tab reorder, node move) has a way by click or tap without dragging; the keyboard is a further way and does not replace it.
- **Single-key shortcuts** can be turned off or remapped, or fire only while the relevant widget has focus.

## Checklist (level, what to check in the app)

| SC | Level | Check |
|---|---|---|
| 1.4.3 Contrast (Minimum) | AA | Body/label text ≥ 4.5:1, large text ≥ 3:1. Dimmed "secondary" labels in the explorer and status areas are the usual failures. |
| 1.4.11 Non-text Contrast | AA | Icons that carry meaning, a text field's border or fill (a label does not replace it), a button's border only where nothing else shows the button, selected-row indicators and focus rings ≥ 3:1 against neighbours. |
| 1.4.13 Content on Hover or Focus | AA | Tooltips/previews: **dismissible** (Esc) without moving the pointer, **hoverable** (pointer can move onto them), **persistent** until dismissed or no longer relevant. |
| 1.4.10 Reflow / 1.4.4 Resize Text | AA | At 200% zoom and at 320 px width, panels still work; nothing clips or overlaps unusably. |
| 2.1.1 Keyboard | A | Every mouse action has a keyboard path: tree nav, open file, split, close, menus, toggles. |
| 2.1.2 No Keyboard Trap | A | The code editor can capture Tab, but it must document an escape (e.g. Esc then Tab, or a "Tab moves focus" toggle). |
| 2.1.4 Character Key Shortcuts | A | Single-letter shortcuts: user can turn off or remap, or they only fire while the widget has focus. |
| 2.4.3 Focus Order | A | Focus order follows the visual order of the panes. When a popover closes, focus returns to its trigger. |
| 2.4.7 Focus Visible | AA | A visible focus ring on every focusable element (`:focus-visible`). No `outline: none` without a replacement. |
| 2.4.11 Focus Not Obscured (Minimum) | AA (new in 2.2) | A focused item is never fully hidden behind sticky headers, floating bars or toasts. |
| 2.4.13 Focus Appearance | AAA | Not required. Good target anyway: ring ≥ 2 px with 3:1 contrast. |
| 2.5.3 Label in Name | A | The accessible name contains the visible text ("Split right" button ≠ `aria-label="Divide"`). |
| 2.5.7 Dragging Movements | AA (new) | Splitter resize, tab/node drag: a single-pointer alternative by click or tap (buttons, a menu); arrow keys on the splitter do not count as one. |
| 2.5.8 Target Size (Minimum) | AA (new) | Targets ≥ 24×24 px, **or** a 24 px circle centred on each target doesn't overlap another target or its circle. Inline text links are exempt. |
| 2.2.2 Pause, Stop, Hide | A | Anything that by itself moves or blinks for > 5 s alongside other content can be paused or hidden; what updates by itself can be too, however short, or lets people set how often. Not where the movement or the update is essential to the task. |
| 2.3.3 Animation from Interactions | AAA | Not required, but honour `prefers-reduced-motion` (Vercel MUST, Apple HIG). |
| 3.2.1 On Focus / 3.2.2 On Input | A | Focusing or changing a control doesn't switch context unexpectedly (e.g. arrowing through the tree must not open files unless that is the documented "preview" behaviour). |
| 3.2.3 Consistent Navigation / 3.2.4 Consistent Identification | AA | The same function has the same icon and label everywhere; menus sit in the same place in every pane. |
| 4.1.2 Name, Role, Value | A | Custom widgets expose role + state: tree items `aria-expanded`/`aria-selected`, toggles `aria-pressed`, splitters `aria-valuenow`. |
| 4.1.3 Status Messages | AA | "Saved", "3 results", errors are announced via `role="status"`/`aria-live="polite"` without moving focus. |

## ARIA patterns to copy (W3C APG), not invent
| Part | APG pattern |
|---|---|
| File/code explorer | Tree View: https://www.w3.org/WAI/ARIA/apg/patterns/treeview/ |
| Pane split handles | Window Splitter: https://www.w3.org/WAI/ARIA/apg/patterns/windowsplitter/ |
| Editor tabs | Tabs: https://www.w3.org/WAI/ARIA/apg/patterns/tabs/ |
| Icon button rows / floating group | Toolbar (one Tab stop, arrows inside): https://www.w3.org/WAI/ARIA/apg/patterns/toolbar/ |
| Context menus, "…" overflow | Menu Button and Menu/Menubar: https://www.w3.org/WAI/ARIA/apg/patterns/menu-button/ and https://www.w3.org/WAI/ARIA/apg/patterns/menubar/ |
| Dialogs | Dialog (Modal): https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/ |

## Practical traps in IDE-like UIs
- **Hover-only actions** on tree rows (the icons that appear on hover) must also show on `:focus-within` and be reachable by keyboard.
- **Icon-only buttons need a name and a tooltip.** The tooltip helps sighted users but is not the accessible name: set `aria-label` or visually hidden text.
- **Colour-only state** (modified file = orange dot) needs a second cue: a shape or a text badge.
- **Roving tabindex** in trees, toolbars and tab lists: one Tab stop per widget, arrow keys inside. Tabbing through 300 tree rows fails usability even where it technically passes.

## Sources
- WCAG 2.2 (W3C Recommendation): https://www.w3.org/TR/WCAG22/
- Understanding 2.5.8 Target Size (Minimum): https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html
- WAI-ARIA Authoring Practices (APG) patterns: https://www.w3.org/WAI/ARIA/apg/patterns/
