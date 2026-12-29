# Digest: dense pro-tool / IDE UI with restraint

> In my own words. Main sources: the VS Code UX Guidelines (Microsoft's own do/don't rules for anything placed inside an IDE workbench), NN/g, Apple HIG, and the restraint parts of Anthropic's `frontend-design` skill. Retrieved 2026-11-25.
> Companion file: `08-impeccable-product-restraint.md` (Operate-mode rules).

## TL;DR
- **Familiar beats clever.** Put things where IDE users already look: explorer on the left, actions in the view's title bar, rarely used actions in an overflow "…" menu, context actions on right-click, global status at the bottom left, file-scoped status at the bottom right.
- **Few, consistent controls.** At most about 3 inline actions per row or view, unless more are in steady use, as in a formatting toolbar. Everything else goes in overflow or a context menu. One icon set, no custom colours, no emoji.
- **Interrupt rarely.** One notification at a time, only when needed, never repeated. No modals for messages that need no decision.
- **Density is fine if it is ordered.** Tight rows are OK when alignment, grouping and hierarchy are strict: one primary action per view, quiet everything else.
- **Modern ≠ decorated.** No glow, gradient washes, card-in-card, or animation on every hover. Spend boldness in one place.

## VS Code UX rules worth copying (paraphrased do/don't)
**Views / tree**
- Reuse existing icons. Give each view an icon. Keep the number of views small: **3–5 per sidebar is a comfortable maximum**.
- Tree items give context through descriptive labels and **type icons**. Don't use tree rows as buttons that fire commands.
- **Avoid deep nesting.** A few levels is the right balance.
- **No more than three actions on one item.**
- Welcome/empty views: only when needed, with buttons only for primary actions, and few buttons.

**Toolbars / editor actions (→ editor header)**
- Show actions **only when contextually relevant**. Use icons from the product's icon library, and put **rarely used actions in the overflow menu**.
- Don't add several icons for one contribution, custom colours, or emoji.

**Context menus**
- Show actions only when they fit the context, **group similar actions** with separators, and move **large groups into a submenu**.
- Don't show file-specific actions on every file regardless of context.

**Status bar**
- Short text labels. Icons only for clear metaphors and only when needed. Global items on the **left**, contextual items on the **right**.
- No custom colours, and no more than one icon or item per feature unless necessary.

**Notifications**
- Send one only when truly necessary, one at a time, and offer "Don't show again". Never send the same one repeatedly.
- Don't leave progress notifications running. For progress, prefer the status bar or an in-view indicator.
- No modal dialogs for messages that need no action.

**Sidebars / containers**
- Group related views and use clear, descriptive names.
- Don't put something in the sidebar that could just be a command (command palette entry).

## Restraint rules from other respected sources
- **Progressive disclosure (NN/g; paraphrased from memory, page title verified):** show the few options most people need first and move advanced or rare ones one step away (overflow, panel, setting). Keep the second level to one step, because deep nesting hides features.
- **Apple HIG:** no motion on frequent interactions; motion must be purposeful and cancellable.
- **Anthropic `frontend-design`, restraint section (paraphrased):**
  - put boldness in one place and keep everything around it quiet and disciplined.
  - before finishing, remove one ornament, never a control ("remove one accessory", Chanel).
  - meet the quality floor silently: visible focus, reduced motion, contrast.
  - generic tells to avoid: identical rounded cards with the same soft grey shadow on everything; decorative gradient washes; fade-and-slide-up on every section; hover transitions on every card; ALL-CAPS eyebrow labels; arrows appended to button text.
  - more AI-default looks, merged here once (impeccable; claude-video-2; motion-lab): glow; purple-to-blue gradients; cream + serif + terracotta; near-black + one neon + glow. The motion ones (everything at once, scale from 0, text moving while read) are in `09`.
- **Impeccable Operate (see `08`):** every interactive component has default, hover, focus, active, disabled, loading and error states. The accent colour is only for primary action, selection and state. Use skeletons, not spinners, mid-content. Don't use a modal as the first idea.

## Rules kept from the 2026-11-30 reads (sources in `README.md` credits)
- **An icon beside text is trimmed to the text:** `text-box: trim-both cap alphabetic` on the pair, so the icon centres on the capitals, not the line box (impeccable).
- **One filled button per view;** every other action is quiet, never a third style (taste-skill).
- **A disabled control gets no tooltip** (it takes no focus and is not announced): say why next to it or elsewhere (rauno, ideas only).
- **Weight never changes on hover or selection:** it shifts the layout (rauno; impeccable).
- **Feedback within 200 ms, next to what caused it:** a copy shows a check at its button, not a toast (ui-skills; rauno).
- **A loader waits, then stays:** none for the first 150–300 ms; once shown, 300–500 ms at least, so it never flickers (vercel).
- **On a zooming canvas, overlays keep screen size:** selection lines, handles and labels are counter-scaled by 1/zoom (claude-video-2; UNVERIFIED, an audit check).

## Review heuristics
| Goal | Question to ask every surface |
|---|---|
| Fewer clicks, more knowing | Can the user see the state (what's open, modified, selected, filtered) without opening anything? Is the most common action one click or one key? |
| No button clutter | Are there more than ~3 always-visible actions? Which ones fire < 1×/session (move them to overflow or a command)? |
| Menus where expected | Right-click on a thing shows actions *for that thing*. The view title bar shows actions *for the view*. Same order and same labels in every pane. |
| Consistent styling | Do all menus and submenus share one row height, icon column, shortcut column, separator style and padding? Do rows share one left edge? |
| Icons for generic actions | Do generic verbs (close, split, search, collapse, refresh, more) use one icon set at one size with tooltips? Do domain-specific actions have text labels? |
| Nothing annoying pops up | Does anything appear the user didn't cause? Is anything modal that could be inline? Is the same toast repeated? |
| A tree that looks stylish | Does it rely on alignment, indent guides, type icons and quiet selection rather than decoration? |

## Sources
- VS Code UX Guidelines: https://code.visualstudio.com/api/ux-guidelines/overview, with sub-pages /views, /context-menus, /editor-actions, /status-bar, /notifications and /sidebars under https://code.visualstudio.com/api/ux-guidelines/
- NN/g, Progressive Disclosure: https://www.nngroup.com/articles/progressive-disclosure/
- Apple HIG, Motion: https://developer.apple.com/design/human-interface-guidelines/motion
- Anthropic skills, frontend-design (Apache-2.0 per its LICENSE.txt): https://github.com/anthropics/skills/tree/HEAD/skills/frontend-design
- Impeccable (Apache-2.0): https://github.com/pbakaus/impeccable
- Read 2026-11-30: Leonxlnx/taste-skill (MIT), ibelick/ui-skills (MIT), vercel-labs/web-interface-guidelines (MIT), ItsssssJack/claude-video-2 (MIT), NovusEdge/motion-lab (MIT); raunofreiberg/interfaces has no licence: ideas only.
