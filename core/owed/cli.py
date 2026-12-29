"""`kit owe`: what the owner approved or asked for and does not have yet. No command here ticks a box."""
import argparse

import common

HELP = """kit owe: what the owner approved or asked for and does not have yet. Nobody ticks a box: a program does once it sees the proof, or the
owner's own words do (`box 4 done`, `drop box 4`, typed by them in a chat).

  kit owe                      the whole list; --day: the one of the day, for the top of an answer; --log: the numbers of the last days
Only the coordinator:
  kit owe add "<one statement>" --from <number of their message,...> --proof <proof>... [--on <job, row or ask:n>] [--promised] [--again <day>]
  kit owe load <file>          many at once from a .json file, all or none
  kit owe to <n> <job, row or ask:n> [--plan "<what brings it, when>" --price "<what it costs>"] [--again <day>]
  kit owe proof <n> [<proof>...] [--off <proof>] [--words "<theirs>"]
  kit owe words <n> "<theirs>" [--answer <question>]      points to their message that says it is done, or that answers the question
  kit owe cause <n> <row>      the row that mends what let it fall
  kit owe drop <n> --words "<theirs>"
  kit owe restore              the last good state, when the file cannot be read

A proof: `job` (it is merged, in the version they use, and its reviewer saw it), `lines:<file>` (wordings, old and new), `answer:<question>`,
`word` (how it reads, looks or feels: they alone say so). Several: all have to hold.
On a job that is handed in or merged already: its lines hold there, or --seen "<where one sees it>", or --or <another that is open>.
`--words`: a message of the owner newer than the box, letter by letter."""


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit owe --help", 2)


def _parser():
    ap = Args(prog="kit owe", add_help=False, allow_abbrev=False)
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("--day", action="store_true")
    ap.add_argument("--log", action="store_true")
    sub = ap.add_subparsers(dest="verb", parser_class=Args)
    add, load, to, proof, words, cause, drop, _ = (sub.add_parser(x, add_help=False, allow_abbrev=False) for x in ("add", "load", "to", "proof", "words", "cause", "drop", "restore"))
    for p in (to, proof, words, cause, drop):
        p.add_argument("n", type=int)
    add.add_argument("says")
    add.add_argument("--from", dest="of", default="")
    add.add_argument("--proof", nargs="+", default=[])
    add.add_argument("--on")
    add.add_argument("--promised", action="store_true")
    load.add_argument("file")
    to.add_argument("on")
    to.add_argument("--plan")
    to.add_argument("--price")
    for p in (add, to):
        p.add_argument("--seen", default="")
        p.add_argument("--or", dest="other")
        p.add_argument("--again")
    proof.add_argument("proofs", nargs="*")
    proof.add_argument("--off")
    words.add_argument("theirs")
    words.add_argument("--answer", type=int)
    cause.add_argument("row")
    for p in (proof, drop):
        p.add_argument("--words", dest="theirs")
    return ap


def main(argv):
    a = _parser().parse_args(argv[1:])
    if a.help:
        print(HELP)
        return 0
    from owed import book, change, page
    if a.verb is None:
        return _show(a)
    change.coordinator()
    if a.verb == "restore":
        print(f"RESTORED {len(book.restore()['boxes'])} boxes")
        return 0
    if a.verb == "add":
        box, beside = change.add(a.says, [x for x in a.of.replace(",", " ").split() if x], a.proof, a.on, a.seen, a.other, a.promised, a.again)
        print(f"BOX {box['n']}{_on(box)}: {box['says']}")
        for x in beside:
            print(f"  of the same message: box {x['n']}: {x['says']}")
        return 0
    if a.verb == "load":
        boxes = change.load(a.file)
        print(f"LOADED {len(boxes)} boxes, {boxes[0]['n']} to {boxes[-1]['n']}")
        return 0
    if a.verb == "drop" and not a.theirs:
        common.refuse("a box goes off by the owner's words alone", f"kit owe drop {a.n} --words \"<their newer words>\"", 2)
    if a.verb == "proof" and not (a.proofs or a.off):
        common.refuse("no proof is named", "kit owe --help", 2)
    box = {"to": lambda: change.to(a.n, a.on, a.seen, a.other, a.plan, a.price, a.again), "proof": lambda: change.prove(a.n, a.proofs, a.off, a.theirs),
           "words": lambda: change.words_(a.n, a.theirs, a.answer), "cause": lambda: change.cause(a.n, a.row), "drop": lambda: change.drop(a.n, a.theirs)}[a.verb]()
    said = {"to": f"BOX {a.n}{_on(box)}", "proof": f"BOX {a.n} is proved by {', '.join(box['proof'])}", "words": f"BOX {a.n}: their words stand with it, the next look says whether that closes it",
            "cause": f"BOX {a.n}: what let it fall is mended by {box.get('cause')}", "drop": f"BOX {a.n} is off the list, by their words"}[a.verb]
    print(said)
    return 0


def _on(box):
    claim = box.get("claim")
    return (f" is with {box['on']}" if box["on"] else " is with nobody yet") + (f", claimed: {claim['where']}" if claim else "")


def _show(a):
    from owed import book, change, page, stand
    if a.log:
        print(page.log())
        return 0
    if not book.there():
        print("There is no list here yet: nobody wrote down what the owner is owed. kit owe --help")
        return 0
    have, w = book.read(), stand.World()
    print(page.text(w, have, a.day))
    if a.day and _mine(change):
        with book.change() as have:
            page.fetched(w, have)
    return 0


def _mine(change):
    try:
        return bool(change.coordinator())
    except common.Refused:
        return False
