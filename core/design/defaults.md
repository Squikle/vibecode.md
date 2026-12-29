# Starts, and how each line of `mistakes.md` is proven

## Starts, only where the product leaves it open

Each is a recommendation; what the product does wins.

| Open point | Start |
|---|---|
| a change of place, size or state | it glides, eased, 150 to 250 ms, one shared set of times |
| pages, tabs, keys | at once |
| hover | one small step of ground: something, not much |
| taking back | at the thing itself, 3 seconds, plus the system's undo key; on touch, where there is no such key, an entry in a menu or a bin |
| what a button opens | grows out of that button |
| state colours | the conventional green, yellow, orange, red |
| a notice | one fixed place, apart from other notices; it waits while pointed at, a press leads to the thing |

## How each line is proven

For "What must be true" in a look spec, and for a look review. Take the rows the surface touches; what code can check,
code checks, the rest is one look at a picture.

**Walk first:** every page, row, card and control through: rest, hover, press, focus, open, busy, done, taken back,
error; with the usual, empty and far too much data, a long name and a two-digit count; at each width where the layout
changes, in each theme the product has, and with text at 200 %. Most of the rows below only fail there.

| What must hold | How it is proven | The usual miss |
|---|---|---|
| Nothing touches, overlaps or is cut | boxes compared by code in every state above | looked at once, at rest |
| Shared edges, even gaps | left edges in one column differ by 0 px; the gaps between the same neighbours too; count the distinct gaps against the product's scale | the small line under a title starts elsewhere |
| A level deeper stands further in | the child's text starts one step after its head's, the same step in every list | mended in one list, back in the next: the step belongs in the shared part |
| Cut lists say so | shown + "more" = all; a press shows them all | the count goes when a filter is on |
| One scroller per spot | open everything with too much data: nothing that scrolls lies in another that scrolls the same way | a pop-up with a list in it |
| The pressed thing stays | its box moves 0 px over the whole change; what lies before it and the scroll too | at the end of a long page, where folding makes the page shorter |
| No jump, there and back | where the product moves things, film the change: it moves both ways, in the product's times; the end state never shows before the movement has run; the element after it is the one before | undo puts it back in one frame |
| Little motion | the same walk with "reduce motion" on: every end state is right and nothing moves | an end state that only the animation set |
| A press answers | first change within 100 ms, at the thing itself, with the server slowed to 5 s | only the button answers, the entry stands still |
| It acts once | five fast presses: one deed, one notice | five notices |
| Undo returns all | state before = state after "do, undo", field by field: clocks, buttons, counts, place, scroll; "do, undo, redo" = "do"; again with the undo in the middle of the movement | the entry is back and its clock stands still |
| What waits is seen | each waiting thing is in one of two states, goes on at a time or needs the user, after every press, fold, filter and restart, and is in sight or counted in sight | lost between the two |
| What hover brings can be reached | move from the thing into it, slowly, and by key: it stays, a press lands in it; open the menu: no tooltip is left | it goes while the pointer is on its way |
| What cannot be undone asks | press every deed: it can be taken back, or it said before what is lost, or it waits in sight | the one deed the undo does not know |
| A warning leads to its cure | from each place that shows it, one press: the very thing in sight, marked, not folded or filtered away; back returns to the start | a filter from before still hides it |
| No second copy that nobody chose | in every state of the page: an entry with buttons drawn twice is meant so | the second copy appears only when folded or filtered |
| The lit area is the press area | compare the two boxes | the row lights up and only its words can be pressed |
| Colour is not alone | a grey picture still tells every state; with all well no alarm colour is on the page | two reds with two meanings |
| It explains itself | somebody who never saw it, 2 seconds with the picture: what is this, what counts, what does a press do? A wrong answer is a finding | the one who drew it is asked |
| What it can do is found | somebody who never used it gets a task that needs the hidden part, a selection or a gesture, say: they do it without help | it works, and nobody knows it is there |
| It fits its neighbours | the picture between two neighbouring screens: a stranger does not pick it out; what it took over does not fail the user, however often it stands there | a part drawn new although the product had one; a fault copied from next door |

## While measuring

- A rebuilt copy: take your own old one down first and check that its log says it was built.
- Frame times only from a real graphics card: software rendering drops frames.
- Text drawn on a canvas has no computed colour: measure its contrast from a crop.
- A font stack is a plan until the face per character is measured; a missing glyph draws nothing or an empty box, so
  every character of a fixed string has one in each font file that draws it.
- A check of something drawn must fail when its draw call is deleted: a layout record proves layout, not pixels.
- To catch a state on real frames, scan first and log where it flips; build the case on a flip you saw.
- An audit of controls at rest misses motion.
