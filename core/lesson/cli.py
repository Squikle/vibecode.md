"""`kit lesson`: a mistake is written down to be looked up, and asked after until a check holds it."""
import argparse

import common
from lesson import guards, rules
from lesson import take as forms

ACT = f"{'|'.join(rules.ACTS)}, with `:<role>` when only that role needs it"
HOW = "kit lesson --help"
SHOWN = 12  # of `owed`: a longer list is not read
HELP = f"""kit lesson: what went wrong once, to be looked up by its act; no rule. Private: .work/{rules.FILE} of the main checkout, one for all
lanes, never in git; .work/{rules.BEFORE}/ keeps the last {rules.STATES} states. `"lessons": "docs"` in .kit/kit.json: in git, in the docs folder.

  kit lesson add "<rule>" --act <act>[:<role>] [--guard "<check>"] [--from "<where>"]   files it; --new when it only looks like an old one
  kit lesson for <act>[:<role>]              every lesson with that tag
  kit lesson for <act>[:<role>] --job <id>   the few that fit this job; or --about "<what it is>"
  kit lesson again <id> --why "<why the check missed>" [--guard "<new check>"]
  kit lesson guard <id> "<check>"            the check that now holds it
  kit lesson tag <ids> --act <act>[:<role>]  as `L4 L7-9`
  kit lesson owed [--all]                    the lessons without a check, the most repeated first; asks git, so never in a tick
  kit lesson check                           no act, a number twice, a report's `lesson candidate:` nobody filed; exit 1
  kit lesson decline "<candidate>" "<why>"   it is no lesson
  kit lesson take <file>... [--act <act>]    lessons kept in another file, with number, count, check and date; those that are here
                                             get what only the file knows; twice adds nothing

<act>: {ACT}.
A check is a name that can be looked up on main: a file, `<file>:<line>`, a test, a command, `batch <id>`, `commit <sha>`.
"""


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def _args():
    top = Args(prog="kit lesson", add_help=False, allow_abbrev=False)
    subs = top.add_subparsers(dest="do", parser_class=lambda **k: Args(add_help=False, allow_abbrev=False, **k))
    subs.required = True

    def sub(name, *words, **options):
        one = subs.add_parser(name)
        for word in words:
            one.add_argument(word.rstrip("+"), **({"nargs": "+"} if word.endswith("+") else {}))
        for option, how in options.items():
            one.add_argument("--" + ("from" if option == "source" else option), dest=option, **how)
    text, flag, acts = {"default": ""}, {"action": "store_true"}, {"action": "append", "required": True}
    sub("add", "rule", act=acts, guard=text, source=text, new=flag)
    sub("for", "act", job=text, about=text)
    sub("again", "id", why=text, guard=text)
    sub("guard", "id", "check")
    sub("tag", "ids+", act=acts)
    sub("owed", all=flag)
    sub("check")
    sub("decline", "what", "why")
    sub("take", "files+", act={"action": "append", "default": []})
    return top


def main(argv):
    if set(argv[1:]) & {"-h", "--help"} or not argv[1:]:
        print(HELP, end="")
        return 0 if argv[1:] else 2
    got = _args().parse_args(argv[1:])
    return {"add": _add, "for": _for, "again": _again, "guard": _guard, "tag": _tag, "owed": _owed, "check": _check,
            "decline": _decline, "take": _take}[got.do](got)


def _commit():
    if not rules.private():
        print(f"Commit {rules.place()}.")


def _left():
    """A list that waits to be taken over is named wherever lessons are looked at: else "none" would be no true answer."""
    if other := rules.left():
        print(other)


def _add(got):
    number = rules.add(got.rule, got.act, got.guard, got.source, got.new)
    print(f"{number} filed." + ("" if got.guard else f' No check yet, which is no fault. Where a program can tell the mistake for certain, and that is worth its upkeep: `kit lesson guard {number} "<check>"`.'))
    _commit()
    _left()
    return 0


def _for(got):
    acts, bad = rules.acts_of(got.act)
    if bad or len(acts) != 1:
        common.refuse(f"{got.act!r} is no act", ACT, 2)
    if got.job and got.about:
        common.refuse("--job and --about together", HOW, 2)
    lines, other = rules.told(*acts[0], about=rules.job(got.job) if got.job else got.about), rules.left()
    if not [x for x in lines if x != other]:
        print(f"No lesson for {got.act}" + (" fits this job." if got.job or got.about else "."))
    print("\n".join(lines), end="\n" * bool(lines))
    return 0


def _again(got):
    number, times = rules.again(got.id, got.why, got.guard)
    print(f"{number}: {times} times now." + ("" if got.guard else f' The old check missed, so it needs another one: `kit lesson guard {number} "<check>"`.'))
    _commit()
    return 0


def _guard(got):
    number = rules.guard(got.id, got.check)
    one, = guards.judge([x for x in rules.lessons(mine=True) if x["id"] == number][:1], common.main_checkout())
    print(f"{number}: {one['why']}." + (" It counts once it is on main." if one["state"] == "missing" else ""))
    _commit()
    return 0


def _tag(got):
    print(f"{len(rules.tag(got.ids, got.act))} lessons: {' '.join(got.act)}.")
    _commit()
    return 0


def _decline(got):
    if not got.what.strip() or not got.why.strip():
        common.refuse("no candidate or no reason", 'kit lesson decline "<candidate>" "<why>"', 2)
    rules.decline(got.what, got.why)
    print("Declined, with your reason.")
    _commit()
    return 0


def _owed(got):
    there = guards.judge(rules.lessons(), common.main_checkout())
    owed = [x for x in there if x["owed"]]
    shown = [x for x in there if x["state"] != "held"] if got.all else owed[:SHOWN]
    print("\n".join(guards.line(x) for x in shown) or ("Every lesson has its check." if there else "No lesson is filed yet."))
    left = sum(x["state"] != "held" for x in there) - len(shown)
    print(f"OWED {len(owed)} of {len(there)}; {sum(x['state'] == 'held' for x in there)} held by a check on main"
          + f"; {left} more without one: --all" * bool(left))
    _left()
    return 0


def _check(got):
    lines = rules.problems()
    print("\n".join(lines) or f"{len(rules.lessons())} lessons, nothing to mend.")
    return 1 if lines else 0


def _take(got):
    if got.act:
        rules.tags(got.act)
    kept = {n for file in got.files for x in forms.read(common.read(file) or "")[0] for n in x["ids"]}
    for file in got.files:
        done = rules.taking(file, got.act, kept)
        print(f"{file}: {len(done['new'])} lessons taken, {done['had']} were here"
              + (f", {len(done['more'])} of them brought up to date: {rules.fold(done['more'])}" if done["more"] else "")
              + f"; {len(done['numbers'])} numbers: {rules.fold(['L' + n for n in done['numbers']])}")
        if done["worded"]:
            print(f"  In other words here, left as they are: {rules.fold(done['worded'])}")
        if done["clash"]:
            print(f"  Changed here and there: {rules.fold(done['clash'])}. Acts are now those of both; of two checks the other one is under `Guard before`")
        if done["new"]:
            print(f"  Filed as new: {rules.fold(done['new'])}")
        for number, old in done["twins"]:
            print(f"  {number}: same rule as {old}, another story")
        for number, old in done["gone"]:
            print(f"  {number} is {old} here, word for word")
        for old, new in done["moved"]:
            print(f"  L{old} is another lesson here, so it is L{new} now")
        for number, why in done["none"].items():
            print(f"  L{number} is none: {why}")
        if done["hidden"]:
            print(f"  Hidden because it looks like a password or key: {', '.join(done['hidden'])}")
        if done["homes"] and not rules.private():
            print(f"  {done['homes']} lines name a folder of somebody's home")
    if not rules.private():
        print("Read them before you commit: they were private notes until now.")
    print(f"Give them an act, so they are found: `kit lesson check` names those without one. Forms: {forms.FORMS}")
    _commit()
    return 0
