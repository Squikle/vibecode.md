# {title} (`{id}`)

Status: {status} <!-- once it is planned: ready to build | starts with a reproduction | starts with a measurement | starts with a spike -->
Depends on: {waits}
Same files as: {same}
Tech: light | heavy (heavy gets the architect's "How to build" before it is built; light a `Fit:` line under `Tech:`, above `Links:`)
Links: <type> `<id>` · <type> `<id>` (why), or "none". Types: depends-on, applied-by, applies, shares-ui, supersedes, conflicts, part-of (`mod:<module>`), not (`mod:<module>`: unrelated, though it looks close)

## Preview

At most 15 plain lines, what they will see and do, stills or mocks of a look, or one line on what it changes. Below these lines, what they answer: each rule that is ours, each difference from their words, anything in the feature that will need work again and again, and about how often, each quick solution, with the long-term one, the open calls with our pick. Nothing of this is built before you say yes.

## What it is for

{words}

## What is there now

- **<Part>:** what the code does today, with `path/file.ts:42`. Measured numbers where they matter. UNVERIFIED where it is a reading.

## What must be true

1. **<Rule in one bold line>.** Then the detail a builder needs: values, words on screen, edge cases.
2. ...

**Ours, until they approve:** none, or the rest of the rules; the numbers run on.

**Edges:** each one this wish can realistically meet is answered in a rule above or, only where it does no harm or the owner said that it may wait, marked `not this batch`, before the spec is `ready`. Kinds to look for, as examples and no list to fill in: on a screen a narrow window, no room, mid-flight (an action while one runs), a split or second view, a reload, a panel open by default; in the data none of it, very much of it, old or half-written data, how long it is kept; around it the same thing twice at once, somebody else's change in between, a stop halfway, no connection; for a docs rule, who reads it. Each rule here needs a test that fails before the change, and one test may hold several; a rule that no test can hold says why.

## Try it

1. Steps they can follow to see it work.

## Not in this batch

- What is left out, and which spec has it.

## How to build

(The architect's, for a heavy spec: where it goes, what to reuse, refactor first or not, contracts, weak spots, tests. Delete for a light one.)

## Checks

- **Unit:** which rules, as one parameterized table; the tests already there stay as they are.
- **Browser/e2e:** one file, which cases.
- **Performance:** which budget, measured where.

## Open calls

1. **<Question>.** Our pick: <the choice>. Until they answer: not done.
