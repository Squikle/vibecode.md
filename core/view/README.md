# view: what the owner sees and where he answers

`Now.md` answers four questions without a model: where are we, what waits on me, what can I try, why is nothing running.

| File | Holds |
|---|---|
| `cli.py` | the commands `kit view`, `kit menu`, `kit ask` |
| `now.py` | `facts(...)`: what the records say. `page(facts)`: the text. `save(...)`: writes only what is new |
| `tests/busy_day.py` | a busy day as an example; run it to print its page |

- **See the page:** `python -I -X utf8 core/view/tests/busy_day.py`
- **A new state of a batch** gets its sentence in `MOVING`; one that depends on more gets it in `moving` or `in_line`.
- **A row says what happens next and who does it.** No id, sha, branch or test name: he reads titles.
- **At most 5 rows a section.** The others go under "The rest", so nothing is lost and the top stays on one screen.
- **The date line** is why a dead tick shows: nobody renews it. With no other news it is renewed at most every 5 minutes.
- **"Today" starts at 06:00,** as work goes on past midnight.
