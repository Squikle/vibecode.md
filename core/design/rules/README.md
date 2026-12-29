# Design rule sets: when to read which

Read only the set a job needs. 01-08 are trimmed copies of published rule sets with their licence header (some wording is vibecode's own); 09-12 are our
own digests with their sources. Picked for restraint over decoration. `kit design <number or word>` reads this table.
They are opinions with a source and fill only what the product leaves open; `06`, `08`, `09`, `11` and `12` describe one kind of look, a calm, dense, often dark tool.

| File | Read it when | Licence |
|---|---|---|
| `01-vercel-web-interface-guidelines.md` | any spec or review: the MUST/SHOULD/NEVER checklist (keys and keyboard, focus, targets, feedback, forms, loading, tooltips, dark theme) | MIT |
| `02-emil-review-animations.md` | a motion review: frequency gate, easing, durations and timing, interruptible | MIT |
| `03-emil-remove-animations.md` | motion feels slow or busy: what to cut, what to keep | MIT |
| `04-jakub-better-accessibility.md` | a widget's keys and keyboard, focus ring, hit area, names, form errors, reduced motion | MIT |
| `05-jakub-better-layout.md` | grouping, spacing, shared edges, one primary action, room to grow | MIT |
| `06-jakub-better-ui-and-icons.md` | radius, shadow vs border, hover styles, icon stroke/size/states | MIT |
| `07-jakub-better-writing.md` | labels, buttons, form errors, empty states, errors (copy) | MIT |
| `08-impeccable-product-restraint.md` | a new control or panel: every state named (hover, loading, disabled), accent only for state, colour/color, font and typography, density, cut to the core | Apache-2.0 |
| `09-digest-motion-numbers.md` | picking a time or curve (timing of hover, tooltip, menu, panel): Material/Apple/NN/g numbers side by side | own digest |
| `10-digest-wcag22-aa-interactive.md` | contrast and the AA pass list per widget (tree, menu, dialog, tooltip, keyboard) | own digest |
| `11-digest-dense-pro-tool-ui.md` | a dense tool surface: density, IDE conventions, progressive disclosure, loading and feedback | own digest |
| `12-digest-ui-look.md` | a look spec or review: dark surfaces, borders, colour/color, font and typography, spacing, hover, minimalism; the seven review tests | own digest |

Which number wins, and which set where two differ: `kit design how`, "Read, in this order", point 4.

## Credits of the digests (read 2026-11-30)

Ideas and numbers only, rewritten in our words; nothing copied. A licence not read stays UNVERIFIED; a source whose
page states none is left out, unless it was only ever an idea (last row).

| Source | Licence | What was taken, into |
|---|---|---|
| `Dammyjay93/interface-design` (SKILL.md, design-review.md) | MIT | one depth strategy, lightness steps, borders-off, swap, squint, one focal point: `12` |
| `educlopez/ui-craft` (dense-dashboard, minimal, color.md) | MIT (its `LICENSE`, read 2026-12-23) | 90 % neutral, OKLCH, state overlays, the 4 px unit, no glass: `12` |
| `pbakaus/impeccable` (quieter.md, distill.md; Operate) | Apache-2.0 | quieting, one family 3-4 sizes, remove-one, quiet is not generic, icon-text trim: `09`, `11`, `12` |
| `anthropics/skills` frontend-design | Apache-2.0 per its LICENSE.txt; the repo has no SPDX id | AI-default list, mono only for code, remove one accessory: `11`, `12` |
| `wondelai/skills` refactoring-ui | MIT | grayscale first, group spacing, combine levers, two-layer shadow: `12` |
| linear.app "How we redesigned the Linear UI" | article | three inputs make every colour: `12` |
| radix-ui.com colors | MIT (Radix) | border and text jobs per step: `12` |
| joshwcomeau.com "Designing shadows" | article | the one kept shadow: `12` |
| evilmartians.com "OKLCH in CSS" | article | colours in OKLCH: `12` |
| rsms.me/inter | OFL | `tnum`, `zero`, `cv11`, `ss01`: `12` |
| `lottiefiles/motion-design-skill` | MIT | 1/3 overlap, stagger budget, reduced-motion path, personality: `09` |
| `NovusEdge/motion-lab` | MIT | words to numbers, effects never overshoot, no flash, edge pop, damping ratio, review note: `09` |
| `ItsssssJack/claude-video-2` | MIT | counter-scale by 1/zoom, linear vs eased by spacing, AI defaults; rejected: ease-in exits, 4 % overshoot, scores 1 to 10: `09`, `11` |
| `artemnovitckii/claude-animation-skills` | MIT | the motion strip: `../how.md`; a fixed clock and sway only as decoration: `09` |
| `ibelick/ui-skills` (create-canvas, fixing-motion-performance, design-md examples) | MIT | canvas gestures, one animation system, rAF stop, feedback under 200 ms, text tiers: `09`, `11`, `12` |
| `Leonxlnx/taste-skill` | MIT | distances, one filled button, loops pause: `09`, `11` |
| `vercel-labs/web-interface-guidelines` | MIT | a loader waits then stays: `11` |
| `remotion-dev/skills`; `raunofreiberg/interfaces`; Charlie Hills' guides; 9 After Effects tutorials on YouTube | none: ideas only | a value worked out from the time passed, theme swap without transition, no tooltip on disabled, no weight swap, inline check; timings table first; cause, overlap, opacity shorter: `09`, `11` |

## Licence texts of the copies

- `08` and the Apache-2.0 sources: `LICENSE-APACHE-2.0.txt` beside this file. `08`: Copyright 2025 Paul Bakaus; changed: trimmed, two files joined, some wording.
- `01` to `07` are MIT. Copyright (c) 2025 Vercel Labs (`01`); (c) 2026 Emil Kowalski (`02`, `03`); (c) 2026 Jakub
  Krehel (`04` to `07`). The notice their licence asks every copy to carry:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
> documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
> rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
> persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
> Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
> WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
> COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
> OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
