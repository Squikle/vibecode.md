# Known mistakes of a look

What users stumble over in any product, what to do instead, and why. How a thing looks (colour, face, corner, time,
curve, words of the house) is the product's own.

## Place and space

- **Anything touches, overlaps, is clipped, cut or squashed,** in any state or width, round corners too. It reads as
  broken.
- **No shared edge.** One left edge per column for title, text and small line, numbers to the right edge, one step
  further in for each level: the eye follows edges to see what belongs to what.
- **Gaps that differ for no reason.** The same neighbours are the same distance apart, closer inside a group than
  between groups.
- **Crowding, or dead space.** Size to content. When it does not fit, drop something or give it room, never squeeze.
- **Cut in silence.** What does not fit is cut at a whole row and says how many more, with the way to them; otherwise
  users take the part for the whole. Folding lists have "fold all" in sight.
- **A scroller inside a scroller.** One spot, one thing that scrolls: the wheel gets stuck in the inner one, and a
  finger cannot aim between two.
- **Something covers content that can be reached no other way.**
- **Two controls that touch,** or a hit area under 24 px (WCAG 2.5.8): the wrong one gets pressed.

## Movement

- **Something shifts, jumps or teleports.** What is pressed stays under the pointer, a changing label does not widen,
  opening moves only what lies after it, what arrives by itself pushes nothing: a press must not land on something else.
- **A change with a jump in it, or smooth one way only.** Where the product moves things, they move both ways, undo too,
  and can be turned round halfway: the eye keeps the thing it was following.
- **Two movements for one deed,** such as a scroll that glides beside a fold: they drift apart and jitter.
- **Animation on what is done a hundred times a day.** Typing and keys are instant: it only costs.
- **Looks that cost speed,** or feel right on one device only. Offer to cut an effect nobody notices.
- **Motion that ignores "reduce motion".**

## What is seen

- **Nothing leads.** One thing is seen first in each view, and what needs the user stands out and is always on screen: a
  view that says "2 need you" shows which two.
- **A sheet of text.** A row, a card or a tooltip has its steps, name, text, side facts, told apart by weight, size or
  tone: users scan before they read.
- **An element that earns no place.** Rare actions one press below, no second copy that nobody chose: every extra makes
  the needed one harder to find.
- **Colour with no meaning, or two.** Each colour of a state means one thing, the conventional one, the same everywhere,
  and never stands alone: a sign or a word says it too. The normal never looks like an alarm, or the alarm is no longer
  believed.
- **Grey on grey, or too loud.** Surfaces, sections and states are told apart, contrast measured, each see-through
  colour too: text 4.5:1, signs 3:1 (WCAG AA).
- **What nobody chose:** a browser default, a stock part or a colour of its own where the product has one. It looks
  cheap and foreign.

## Controls and words

- **Rest, hover, press, focus and open look alike.** The lit area is exactly what the press reaches; hover shifts
  nothing beside it.
- **It looks pressable and is not, or the reverse.** What only leads elsewhere looks different from what acts; a sign
  such as `x` keeps the one meaning it has, a mode switch has no on/off look: users press by the look.
- **The same thing done two ways.** One part, one look, one behaviour, one wording; take the product's part before
  drawing a new one. Several versions: the one in their written system, else the one with the fewest faults, and say
  which. Has it a fault itself: add what is missing at your use, and offer the mend of the shared part in one line. What
  works in one place or direction works in the others: what is learned once holds.
- **Useless, vague or hidden controls.** The word says what happens, and to what. An icon alone only for a common
  action, with a name; a thing the user looks for keeps its words. What has to be discovered shows itself where it is
  needed, at the first use.
- **Cute or unclear words.** Short, plain, the known term, one word per thing; a number says of what, a sign or bar what
  it means. A sentence says what happens, then what to do. What has to be explained is worded or drawn anew.
- **Two labels with the same name close together.**
- **A tooltip that is a wall of text,** slow, under something, or gone before it is reached. What appears on hover stays
  while the pointer goes to it, and can be reached by key; one thing has one tooltip, gone when its menu opens.
- **It opens far from the press.** What a press or hover opens stands at that place, unless the product uses a dialog or
  a panel for it.
- **A press that shows nothing.** An answer within 100 ms, where it was pressed, even while the work still runs: later
  no longer feels like one's own doing, and they press again. A second press never makes a second one.

## Where the user is

- **Lost:** the view does not say at its top what it is and what it belongs to, the open item is not marked, there is no
  way back, a press changed a place it did not name, or a filter taken off does not bring back what was there.
- **A warning that leads nowhere.** One press to the very thing, in sight, not folded or filtered away; it says what is
  wrong, who is on it and what the user can do.
- **What could be undone and is not.** Undo beats a question before: a question is clicked away out of habit. It returns
  all of it, place and clock too, by the system's undo key too, and how long it works is seen. Where the product asks
  first, ask as it does.
- **What cannot be undone goes without a word.** It asks first, and says what is lost; one that harms nobody if it goes
  wrong, a message say, may wait some seconds in sight instead.
- **An action that ends work can be hit by accident.**
- **Something waits in silence.** It says when it goes on by itself, or that it waits for the user; no fold, filter or
  age hides that.
- **A list that fills by itself and has no way to empty it.**
- **A start value that is not the good one,** or a setting that does not say which value is recommended, what another
  one costs and how to go back.
- **A pointer-only or keyboard-only action,** a shortcut that is not shown on it, is not the common one or is the
  browser's own, text that cannot be marked and copied, one gesture that does two things, a helper layer that blocks the
  work under it.
- **A stale or made-up state:** a number that is not real, a "loading" that does not move, words no longer true.
- **A notice for what the user sees anyway,** or over their work. One per deed; it waits while pointed at.
