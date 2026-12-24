# Digest: motion that is snappy but not cheap (numbers + rules)

> Written for a review, in my own words, from the sources listed at the bottom. Retrieved 2026-11-25.
> Use with `02-emil-review-animations.md` (review procedure + values) and `03-emil-remove-animations.md` (what to cut).

## TL;DR
1. **Decide by frequency first, then size.** Keyboard-driven and 100+/day actions get **no animation**. Occasional surface changes (panels, menus, toasts) get **150–250 ms**. Only rare, large moves go near **300–400 ms**.
2. **Entering = decelerate (ease-out family). Exits are shorter than enters.** No bounce in a work tool. No `linear` except progress/spinners.
3. **"Cheap" comes from missing continuity, not missing flourish.** Things that appear, disappear or move between places (a panel, a popover, a drag target) need a short transition that shows where they came from. Hover states need about 100–150 ms of color change, not 0 ms and not a scale.
4. **"Slow" comes from length + count.** Every animation over 300 ms on a frequent path, every stagger, and every animation that blocks input reads as lag.
5. **Always interruptible, always `prefers-reduced-motion`-aware** (swap movement for a fade or no motion).

## Should it move at all? (shared by Apple HIG, NN/g, Emil)
- **Apple HIG:** add motion on purpose, never for its own sake; in apps, avoid adding motion to interactions that happen often; keep feedback motion brief and precise; let people cancel motion instead of waiting for it; never make motion the only carrier of information.
- **NN/g:** motion is justified as feedback and to prevent disorientation; overused motion is distracting, annoying and an accessibility problem.
- **Emil Kowalski frequency gate:** 100+/day → none; tens/day → remove or reduce; occasional → standard; rare/first-time → delight allowed. Keyboard-triggered → none.

## Durations (desktop UI)

| What moves | Range | Source |
|---|---|---|
| Toggle, checkbox, press feedback | **~100 ms** (100–160) | NN/g; Emil |
| Hover color/opacity | **100–150 ms**, color/opacity only | Emil (reduce table) |
| Tooltip, small popover | **125–200 ms**; first tooltip delayed, later ones instant | Emil; Vercel |
| Menu, dropdown, select | **150–250 ms** | Emil |
| Panel / sidebar / modal into view | **200–300 ms** | NN/g |
| Large move across a big screen | up to **400 ms**; 500 ms "feels like a drag" | NN/g |
| Exit vs enter | exit **shorter** (e.g. enter 300 → exit 200–250) | NN/g |
| Stagger | **20–40 ms/item**, whole cascade **under 200 ms** (never over 500), one curve for all; or none | Emil (remove-animations); lottiefiles |

NN/g's overall band: most UI animation 100–500 ms, typically 100–400 ms. Small changes such as 250 vs 300 ms feel noticeably different, so tune by eye.

### Material 3 duration tokens (verified values)
From the official `material-web` token file (`_md-sys-motion.scss`, v0_192, Apache-2.0):

| Token group | Values |
|---|---|
| short1–4 | 50 / 100 / 150 / 200 ms |
| medium1–4 | 250 / 300 / 350 / 400 ms |
| long1–4 | 450 / 500 / 550 / 600 ms |
| extra-long1–4 | 700 / 800 / 900 / 1000 ms |

How M3 maps them (paraphrase; the M3 page is JS-only, so the exact wording is UNVERIFIED): short for small utility changes (selection controls, small state changes), medium for elements that grow or move across part of the screen, long and extra-long for large, expressive or full-screen transitions. **For an IDE, stay in short + medium.** Long and extra-long are for phone hero transitions, not a work tool.

## Easing

### Material 3 easing tokens (verified values, same file)
| Token | cubic-bezier | Use |
|---|---|---|
| emphasized | (0.2, 0, 0, 1) | default for most transitions |
| emphasized-decelerate | (0.05, 0.7, 0.1, 1) | things **entering** |
| emphasized-accelerate | (0.3, 0, 0.8, 0.15) | things **leaving** for good |
| standard | (0.2, 0, 0, 1) | small utility motion |
| standard-decelerate | (0, 0, 0, 1) | small enters |
| standard-accelerate | (0.3, 0, 1, 1) | small exits |
| legacy (M2) | (0.4, 0, 0.2, 1) | old "standard" curve |

Note: in this token file, `emphasized` and `standard` have the same cubic value. My understanding (from memory, UNVERIFIED): native M3 draws "emphasized" as a 2-segment path that a single CSS cubic-bezier cannot express, so the web tokens collapse it to the standard curve.

### Emil's curves (from `02`)
`--ease-out: cubic-bezier(0.23, 1, 0.32, 1)` for UI enters and exits, `--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)` for on-screen moves, and `ease` for hover/color.

### Conflict to resolve: easing on exits
- NN/g and M3 use an **accelerate** curve (ease-in) for objects leaving the screen.
- Emil: **never `ease-in` on UI**, because it delays the moment the user is watching.
- **Recommendation:** popovers, menus and tooltips closing → short (~100–150 ms) **ease-out/fade**, or instant. Use accelerate only for a large panel that leaves the screen for good, and keep it short. Pick one rule and write it into the project's design doc.

## "Snappy like Android, expressive like Apple" in practice
- **Android/M3 snappy** = fast start (decelerate curves), short tokens (100–250 ms), one container transforming instead of several things moving.
- **Apple expressive, done right** (WWDC18 "Designing Fluid Interfaces", digested in emilkowalski/skills `apple-design`):
  - **interruptible:** a new input retargets the motion from where it is now.
  - **follows the pointer 1:1 during drag**, then settles with a spring that keeps the release velocity.
  - **spatially consistent:** a thing leaves the way it came and grows from its trigger (`transform-origin` at the button).
  - **springs with little or no bounce** (bounce ≈ 0–0.2) for UI; bigger bounce only for playful gestures.
- **Never silly:** no bounce/elastic, no `scale(0)` starts (start at 0.95–0.97 + opacity 0), no motion on data the user is reading, no looping glow or pulse on persistent chrome.

## Starting points by surface (my recommendation; tune by eye)
| Surface | Treatment |
|---|---|
| Tree expand/collapse | instant, or ≤150 ms height/opacity; **none when driven by arrow keys** |
| A toggle between views of a list | 150–200 ms ease-out on position/width, so state change is visible |
| A floating control group | appear 150 ms fade + 2–4 px translate from its anchor; disappear ~100 ms; no delay on show if it was just visible |
| A view opened from an item | 200–250 ms decelerate from the clicked node's position (shows where it came from); instant when opened via keyboard |
| Context menu / submenu | menu ≤150 ms fade/scale 0.97→1 from the cursor; **submenus instant** |
| Toasts / notifications | 200–300 ms in, shorter out; none for things the user did not cause |
| Drag-resize splitters | no easing during drag (1:1); settle snap 150–200 ms |

## Reduced motion
`@media (prefers-reduced-motion: reduce)`: remove translate, scale and parallax. Keep opacity fades of ≤150 ms or switch instantly. Never hide state changes that only motion revealed: add a static cue instead. WCAG 2.3.3 (AAA) asks that interaction-triggered motion can be turned off. Apple HIG: make motion optional.
The reduced path, per motion (lottiefiles): no spatial move, opacity kept, no spring, duration halved or less, no loop. Every motion time goes to `0ms` in one place.

## Rules kept from the 2026-11-30 reads (sources and licences at the bottom)

**How motion reads as sleek, not cheap**
- **Overlap, never a stop between moves:** with 3 or more elements, at most a third move at once; the next starts when the previous is 30–50 % done (lottiefiles; motion-lab).
- **Secondary moves travel 50–70 % of the main one's distance** (motion-lab).
- **Opacity is shorter than the move it rides** (~60 % of its time), ease-out, so the thing shows fast (tutorials; lottiefiles).
- **Every motion has a cause:** a click, a hover, an arrival; a child starts when its parent arrives. The audit asks "what caused this?" (tutorials).
- **One motion per change.** Ambient motion only for a live status: 10–20 % of a main move's amplitude, a 2–4 s sine (lottiefiles).
- **Parts that move as one share a curve and a duration** (Emil).
- **Distances:** a card 2 px, an arrow 3 px, a menu 6 px; a press 1 px down plus scale 0.985 (taste-skill).

**Effects, flashes, crossfades**
- **Effects never overshoot:** opacity above 1 or a colour past its target reads as a glitch; where a canvas's physics overshoots a position, opacity and colour still clamp (motion-lab, after Material 3's spatial and effects springs).
- **No flash:** nothing appears and vanishes inside 300 ms; a flash is one onset, then a hold or a fade of 300 ms or more; at most 3 flashes a second (WCAG 2.3.1; motion-lab).
- **A crossfade's ends draw one layer:** both layers at progress 0 or 1 double the antialiased edges, an edge pop (motion-lab).
- **A theme swap runs no transition;** a loop pauses off-screen or after 5 s (rauno, ideas only; impeccable; taste-skill).

**Cost**
- **One animation system per element:** a canvas ticker, a script library or CSS, never two on one thing (ui-skills).
- **No rAF loop without a stop condition;** a per-frame value is written to the element, never through React state (ui-skills; Emil).

**A pan/zoom canvas**
- Zoom keeps the point under the pointer; one transform write per frame; cancel, blur and a hidden tab clear a held gesture; fit runs after the layout settles (ui-skills `create-canvas`).
- Its by-eye values change only from 2–3 variants the owner picks (`../how.md`).

**Method and words**
- **The timings table first** (element, property, from, to, ms, delay, curve token), reviewed before any code; fix the table, not the render (Charlie Hills; `../how.md`, the look spec).
- **Numbers, not adjectives:** "smooth" becomes a token from the project's motion file; never an inline cubic-bezier.
- **The owner's words to numbers:** "it drags" = cut each hold a step; "too busy" = one main move, the rest 150 ms later at 60 % travel, or 30 % of the motion cut. The designer turns them into 2–3 variants with UI numbers from this file, not video ones (motion-lab).
- **One personality:** a work tool is Operate, 150–250 ms, 0 % overshoot on controls and menus (lottiefiles' Corporate is 200–400 ms with up to 3 %).
- **Work out each value from the time passed:** outside the move's own span it rests at its first or last value, so any moment
  can be drawn without playing the ones before it.
- **The same frames on every run:** a check steps the clock by hand and seeds anything random (artemnovitckii).
- **Linear against eased, seen:** evenly spaced positions frame to frame = linear; bunched at the ends = eased (claude-video-2).
- **A review note:** `frame N: <what is wrong>: <the number that changes>`, 1–2 per round; look at the frames either side before touching code (motion-lab; claude-video-2).
- **Springs as one number:** damping ratio = damping / (2 √(stiffness × mass)); 1.0 = no bounce, 0.7–0.85 = one small settle; "bouncy" is not a value (motion-lab).
- A decaying sway after a grow (`sin(2.4t)·0.045·e^(-0.6t)`) is decoration: never on UI (artemnovitckii `dan-koe`).

**Rejected, by name**
- **Ease-in exits at 40–50 % of the entrance** (claude-video-2, motion-lab): ease-in delays what the user watches (Emil). Small exits stay ease-out at ~60–80 % of the entrance; only a whole panel that leaves for good takes an accelerate curve (above).
- **A 4 % overshoot** (`back.out(1.2)`, claude-video-2): controls and menus never overshoot.
- **Self-scoring stills 1 to 10** (claude-video-2): proof is frames and numbers; the owner picks A or B.
- Video-only: beat grids, sound sync, masked text reveals, grain, vignette, 417–917 ms moves.

## Sources
- Material 3 motion tokens: https://github.com/material-components/material-web/blob/main/tokens/versions/v0_192/_md-sys-motion.scss (Apache-2.0). Guidance page: https://m3.material.io/styles/motion/easing-and-duration/applying-easing-and-duration
- Apple HIG, Motion: https://developer.apple.com/design/human-interface-guidelines/motion
- Apple WWDC18 "Designing Fluid Interfaces": https://developer.apple.com/videos/play/wwdc2018/803/
- NN/g, "Executing UX Animations: Duration and Motion Characteristics" (P. Laubheimer, 2020): https://www.nngroup.com/articles/animation-duration/
- Emil Kowalski skills (MIT): https://github.com/emilkowalski/skills (review-animations, remove-animations, apple-design)
- Read 2026-11-30 (what each gave: `README.md` credits): lottiefiles/motion-design-skill (MIT), NovusEdge/motion-lab (MIT), ItsssssJack/claude-video-2 (MIT), artemnovitckii/claude-animation-skills (MIT), ibelick/ui-skills (MIT), Leonxlnx/taste-skill (MIT), pbakaus/impeccable (Apache-2.0), remotion-dev/skills, raunofreiberg/interfaces, Charlie Hills' guides and 9 After Effects tutorials on YouTube have no licence: ideas only.
