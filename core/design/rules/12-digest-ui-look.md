# Digest: the look of a calm, dense, dark pro tool

> In our own words, from the sources read on 2026-11-30 (credits and licences in `README.md`). Nothing copied.
> A source's number is a start; the project's own token wins, but not below the floors in `10` (`kit design how`).

## Surfaces and depth
- **One depth strategy, kept everywhere:** borders only, subtle shadows, layered shadows, or surface steps. Mixing them is the commonest tell (interface-design).
- **Dark UI rises by lightness, not by shadow:** a few percent per step (base, +7 %, +9 %, +12 % lightness), or white at 6 / 8 / 12 % over the base (interface-design; ui-craft).
- **Nothing at rest has a shadow;** one soft ambient shadow for what floats (a menu, a toast, a dialog) (ui-craft).
- **A kept shadow has two layers,** a tight one for the edge and a wide soft one, in a transparent dark, never grey (refactoring-ui; Comeau).
- **No glass on a tool:** no decorative gradient, mesh, noise or glass panel; blur, glow and stacked shadows go first when a surface is loud (ui-craft; impeccable).
- **Sidebars and docked panels share the canvas colour plus a hairline,** not a colour of their own.
- **An input is a little darker than its surface** (inset), never lighter.

## Borders and lines
- **A border vanishes when not looked for and is found when looked for:** a low alpha, never a solid grey hex.
- **Borders earn their place:** remove them in the mind; where structure still reads by surface and space, the border goes (interface-design).
- **Border jobs by step** (Radix): a quiet edge on what is not interactive, a stronger one on a control, the strongest for a focus ring.

## Colour
- **90 % or more neutral;** one accent, only for the main action, the selection and focus; a semantic colour only for meaning (ui-craft).
- **Neutrals lean toward one hue** (a cool `oklch(L 0.005-0.01 250)`), never pure grey; never pure `#000` or `#fff` on a large area.
- **Write colours in OKLCH:** equal L steps look equal; hold the hue, move L and chroma (Evil Martians; ui-craft).
- **State is an overlay, not a colour per component:** one hover fill and one press fill over any surface.
- **Hover, press and focus raise the contrast over rest,** never lower it.
- **Hierarchy by text tiers, not opacity:** default, secondary, tertiary as tokens; opacity on a solid colour is not tuned per theme (ui-skills' design-md examples).
- **Three inputs make every colour** (Linear's 2024 method): a base, an accent and a contrast generate each surface, text and border; the contrast knob gives a high-contrast theme for free.
- **Contrast:** text 4.5:1, UI parts 3:1 (`10`); ui-craft prefers APCA, Radix's text steps hold Lc 60 and Lc 90.

## Type
- **One family, 3 to 4 sizes, 2 to 3 weights** (impeccable).
- **A scale is a ratio,** about 1.2 for a dense calm UI; weight beats size for hierarchy (interface-design).
- **Ship the UI font,** unless the project uses the system's on purpose.
- **Inter's features:** `tnum` on every changing number, `zero` on ids and hashes; `cv11` and `ss01` are taste options for the owner to pick (rsms.me).
- **Root `-webkit-font-smoothing: antialiased`;** `text-wrap: balance` on titles.
- **Mono only for code, ids, hashes and times,** never a label (anthropic).
- **No `A · B · C` meta string** (anthropic); ALL-CAPS labels and arrows on buttons: `11`'s generic tells.

## Space and alignment
- **One base unit, multiples only;** never 5, 7, 9 or 10 (ui-craft).
- **Inside a group is tighter than between groups** (refactoring-ui).
- **Optical alignment:** the icon side gets 2 px less padding than the text side; centre by eye, not by the box (interface-design; more in `06`).
- **Concentric radii:** an inner radius is the outer one less the gap, never under the smallest radius.
- **A narrow radius scale; small things get small radii.**
- **Hit area:** a source asks 40 px minimum, 44 preferred, with 24 px the floor (`01`, WCAG 2.5.8 in `10`). Above that floor the project's number wins.

## Minimalism
- **Every element justifies itself;** the rest is one step away (impeccable).
- **One focal point per view;** everything else is demoted on purpose (interface-design).
- **Space and weight before lines and colour;** combine levers, never stack them: large OR bold OR bright (refactoring-ui).
- **Remove one ornament before it ships:** `11`.
- **Quiet is not generic:** grey text, one weight and identical cards is quiet failing (impeccable).

## Seven review tests (a look review runs them on stills; findings by `../how.md`, the look review)
| Test | How | Source |
|---|---|---|
| Squint | blur the still (8 px): the hierarchy still reads, nothing jumps | interface-design; refactoring-ui |
| Grayscale | desaturate: the hierarchy still reads without colour | refactoring-ui |
| Borders-off | hide every border: structure reads by surface and space | interface-design |
| Swap | put a default font and layout in: where nothing changes, no choice was made | interface-design |
| Census | count distinct values per property (font sizes, paddings, gaps, radii, alphas, shadows) from computed styles: each value off the scale is a finding | ours |
| Remove-one | per element: what breaks if it goes, or hides until hover or need | anthropic; impeccable |
| States | rest, hover, press, focus-visible, disabled, selected, loading, empty, error: each present or a reason | refactoring-ui; `01` |
