"""`kit plan` and `kit decide`: arguments and answers. What they do stands in the files beside this one."""
import argparse
import os
from pathlib import Path

import common

LONG = 40


def _parser(command):
    ap = argparse.ArgumentParser(prog=f"kit {command}", allow_abbrev=False)
    if command == "decide":
        ap.add_argument("text", help="what holds from now on, in one sentence")
        ap.add_argument("--words", default="", help="the owner's words, as they said them")
        ap.add_argument("--why", default="", help="the reason, when it is not the owner's word, or more than that")
        ap.add_argument("--binds", default="", help="the files and jobs it holds for, in backticks: `kit plan for` finds it by them")
        ap.add_argument("--under", default="", help="the heading, when the file has several tables (default: the last one)")
        return ap
    sub = ap.add_subparsers(dest="verb", required=True)

    def verb(name, says):
        return sub.add_parser(name, help=says, description=says, allow_abbrev=False)

    def place(p):
        where = p.add_mutually_exclusive_group()
        where.add_argument("--top", action="store_true")
        where.add_argument("--after", metavar="ID")
        where.add_argument("--before", metavar="ID")
        return where

    p = verb("list", "the rows in order, each with its state and what it waits for")
    p.add_argument("--ready", action="store_true", help="only those that may start now")
    p.add_argument("--all", action="store_true", help=f"also those behind the first {LONG}")
    p = verb("add", "a new row")
    p.add_argument("id"), p.add_argument("title")
    p.add_argument("--spec", action="store_true", help="with a spec from the form")
    p.add_argument("--words", default="", help="the owner's words; they go into the spec")
    p.add_argument("--pass", dest="plan", metavar="PASS", help="hold it until `kit plan checked <pass>`")
    p.add_argument("--status", default="", help="default: needs grooming; with --pass: ready")
    p.add_argument("--waits", default="", help="rows it waits for, in backticks")
    p.add_argument("--same", default="", help="rows on the same files, in backticks")
    p.add_argument("--set", action="append", default=[], metavar="COLUMN=TEXT", help="any other column of the table")
    p.add_argument("--by", default="", help="who adds it (default: this session)")
    place(p)
    p = verb("word", "the owner's word on the order; their words are kept")
    p.add_argument("words")
    p.add_argument("--rows", required=True, help="<id>[,<id>...], in the order they shall have")
    where = place(p)
    where.add_argument("--hold", action="store_true")
    where.add_argument("--drop", action="store_true")
    p.add_argument("--needs", default="", help='hold it for somebody: "<role>: <what>"')
    p.add_argument("--status", default="", help='its new status; `--status ready` lifts a hold')
    p.add_argument("--by", choices=("owner", "coordinator"), default="owner", help="coordinator: its own move, refused against the owner's word and for a row on hold for their yes")
    p.add_argument("--dry-run", action="store_true", help="show it, write nothing")
    verb("next", "the first row that may start, and why those before it may not")
    verb("done", "the row leaves the table, its spec goes to specs/done/").add_argument("id")
    p = verb("check", "what in the plan does not hold; exit 1 when something is wrong")
    p.add_argument("--days", type=int, default=7, help="how long a wish may stand without a plan (7)")
    p = verb("checked", "a review of a planning pass: a yes opens its rows")
    p.add_argument("plan", metavar="pass")
    p.add_argument("--verdict", required=True, metavar="FILE")
    p.add_argument("--architect", action="store_true", help="the architect decides, after two reviews")
    p = verb("pass", "puts rows that are there into a planning pass: they wait for its review")
    p.add_argument("plan", metavar="pass")
    p.add_argument("--rows", default="", help="<id>[,<id>...]")
    p.add_argument("--more", metavar="WHY", help="one more review than the usual two, and why")
    p = verb("for", "the spec and each decision that a job must obey")
    p.add_argument("id")
    p.add_argument("--touch", default="", help="<path>[,<path>...] it will change")
    p = verb("question", "a question that is left open, with what holds until the owner answers")
    p.add_argument("text")
    p.add_argument("--choice", required=True, help="what is taken until then")
    p.add_argument("--where", default="", help="where to change it")
    verb("docs", "which of the project's docs are there")
    return ap


def _split(text):
    return [x.strip().strip("`") for x in text.split(",") if x.strip()]


def _place(a):
    return next(((x, getattr(a, x)) for x in ("after", "before") if getattr(a, x)), ("top", None) if a.top else ("end", None))


def _list(a):
    from plan import rows
    book = rows.Backlog().need()
    now = rows.Now(book)
    shown = [f"{row.get('#') or '-':>4}  {row.id or '?'}  {row.title[:70]}  | " + (why[:140] or "READY")
             for row in book.rows if not (why := now.why(row)) or not a.ready]
    print("\n".join(shown if a.all else shown[:LONG]))
    if len(shown) > LONG and not a.all:
        print(f"and {len(shown) - LONG} more: kit plan list{' --ready' * a.ready} --all")
    print(f"{len(shown)} of {len(book.rows)} rows" + (" may start now" if a.ready else ""))


def _add(a):
    from plan import rows, yes
    more = [x.partition("=") for x in a.set]
    if bad := [x for x in more if not x[1]]:
        common.refuse(f"--set {bad[0][0]!r} has no `=`", '--set "What=<text>"', 2)
    by = a.by or os.environ.get("OPENCODE_SESSION_ID") or "by hand"
    found = yes.need(a.words, "; or leave --words out, and say in the row or its spec where they wrote it") if a.words.strip() else None
    number, status, files, said = rows.add(a.id, a.title, by, found=found, spec=a.spec, plan=a.plan, status=a.status, waits=a.waits,
                                           same=a.same, more=[(k.strip(), v) for k, _, v in more], place=_place(a))
    print(f"ADDED {number} `{a.id}`: {', '.join(files)}")
    if a.plan:
        print(f"it waits for the review of the plan {a.plan}: a fresh `plan-review`, once the whole pass is written and the architect has been through it")
    elif status == rows.RAW:
        print(f'it does not start before it is planned; then the coordinator runs: kit plan word "<why>" --by coordinator --rows {a.id} --status ready')
    return "\n".join(x for x in (yes.show(found, [a.id]) if found else "", said) if x)


def _word(a):
    from plan import rows, word, yes
    move, anchor = _place(a)
    if move == "end":
        move = "drop" if a.drop else "hold" if a.hold or a.needs else "status" if a.status else common.refuse(
            "it does not say what happens to the rows", "one of --top, --after, --before, --hold, --drop, --needs, --status", 2)
    if a.drop and (a.needs or a.status) or a.status and (a.hold or a.needs):
        common.refuse("--drop takes no --needs or --status, and --status lifts a hold", "leave one of them out", 2)
    ids = _split(a.rows)
    found = yes.need(a.words, word.way(ids)) if a.by == "owner" and a.words.strip() else None
    changes, line, said = word.word(a.words, ids, move, anchor, status=a.status, needs=a.needs, found=found, dry=a.dry_run)
    for old, new in changes:
        print(f"- {old}" + (f"\n+ {new}" if new else ""))
    print("nothing changed: the same word stands there already" if not line else ("would be " if a.dry_run else "") + (
        yes.show(found, ids) if found else f"kept: {line}"))
    if not a.dry_run and move not in ("hold", "drop"):
        now = rows.Now(rows.Backlog())
        for row in [x for x in now.book.rows if x.id in ids][:10]:
            if stops := now.why(row):
                print(f"`{row.id}` does not start yet: {stops}")
    return said


def _pass(a):
    from plan import passes, rows
    if a.more is None and not a.rows:
        common.refuse("it does not say what to do with the pass", '--rows <id>[,<id>...], or --more "<why>" for one more review', 2)
    if a.more is not None:
        passes.more(a.plan, a.more)
        print(f"{a.plan} may have one more review: start plan-review for it")
    if not a.rows:
        return ""
    changes, said = rows.into_pass(a.plan, _split(a.rows))
    print(f"{', '.join(_split(a.rows))} wait for the review of the plan {a.plan}: a fresh `plan-review`, once the whole pass is written and the architect has been through it")
    for old, new in changes:
        print(f"- {old}\n+ {new}")
    return said


def _next(a):
    from plan import rows
    row, passed = rows.next_up(common.desk())
    for other, why in passed[:20]:
        print(f"passed by: {other.id or 'line ' + str(other.n + 1)}: {why[:160]}")
    if len(passed) > 20:
        print(f"and {len(passed) - 20} more: kit plan list --all")
    print(f"NEXT {row.id}: {row.title} | {row.get('status')}" if row else "NOTHING may start now")


def _done(a):
    from plan import rows
    files, waits, said = rows.done(a.id)
    print(f"DONE {a.id}: {', '.join(files)}" if files else f"nothing changed: `{a.id}` is no row, and no spec of it is open")
    if waits:
        print(f"these name it as what they wait for: {', '.join(waits)}")
    return said


def _check(a):
    from plan import check
    wrong, look = check.check(common.desk(), a.days)
    print("\n".join([*(f"WRONG  {x}" for x in wrong), *(f"LOOK   {x}" for x in look)] + [f"{len(wrong)} wrong, {len(look)} to look at"]))
    return 1 if wrong else 0


def _checked(a):
    from plan import passes
    path = Path(a.verdict).resolve()
    says, opened, rounds = passes.check(a.plan, path, a.architect)
    if says == "PLAN CHANGES":
        print(f"{a.plan}: {says}. Its rows still wait. " + ("One more review, with what changed" if rounds < passes.most(a.plan) else
              f"That was the last review: {passes.ways(a.plan)}"))
    else:
        print(f"{a.plan}: {says}. No longer held: {', '.join(opened) or 'no new row'}")


def _for(a):
    from plan import rows
    lines = rows.about(a.id, _split(a.touch), common.desk())
    print("\n".join(lines) or f"no spec and no decision names `{a.id}`" + ("" if a.touch else "; --touch <paths> finds those of its files"))


def _question(a):
    from plan import decisions
    file, said = decisions.question(a.text, a.choice, a.where)
    print(f"OPEN QUESTION in {file}")
    return said


def _docs(a):
    from plan import docs
    print("\n".join(docs.there()))


def _decide(a):
    from plan import decisions, yes
    found = yes.need(a.words, '; or --why "<what they said, and where>": then it stands there as not their word') if a.words.strip() else None
    number, file, title, said = decisions.decide(a.text, found=found, why=a.why, binds=a.binds, under=a.under)
    print(f"DECISION {number} in {file}" + (f", under {title}" if title else "") + (f"\n{yes.show(found)}" if found else ""))
    return said


def main(argv):
    a = _parser(argv[0]).parse_args(argv[1:])
    said = (_decide if argv[0] == "decide" else globals()[f"_{a.verb}"])(a)
    if isinstance(said, str) and said:
        print(said)
    return said if isinstance(said, int) else 0
