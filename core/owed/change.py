"""What the coordinator's commands change. None of them closes a box but `drop`, and that one needs the owner's newer words. Every refusal
comes before the first change, so a refused command leaves the list as it was."""
import os
from pathlib import Path

import common
from find import mask
from owed import book, hear, proof, stand
from tick import facts
from view import now as page, words
from watch import noted

KEYS = {"says", "from", "on", "had", "seen", "or", "proof", "again", "promised", "plan", "price"}  # of a box in a file for `load`
DAYS = 7


def coordinator():
    """The chat that calls, when it is the coordinator's own. This stops a mistake, not somebody who means to get round it."""
    from roles import roles
    sid = os.environ.get("OPENCODE_SESSION_ID")
    who = common.engine().who(sid) if sid else None
    if not who or who["parent"] or not (roles.table(common.home()).get(who["agent"]) or {}).get("default"):
        common.refuse("only the coordinator's own chat changes the list", "kit owe shows it to everybody; tell the coordinator what is to change")
    return sid


def add(says, of, proofs, on=None, seen="", other=None, promised=False, again=None):
    """(the new box, the open boxes of the same messages)"""
    w = stand.World()
    with book.change() as have:
        box = _made(w, have, {"says": says, "from": of, "proof": proofs, "on": on, "seen": seen, "or": other, "promised": promised, "again": again}, _messages(have, of))
        return box, [x for x in book.open_(have) if x is not box and set(x["from"]) & set(box["from"])]


def load(file):
    """All boxes of a file, or none: every fault is named at once."""
    many = common.read(Path(file).resolve()) if str(file).endswith(".json") else None
    if not isinstance(many, list) or not many or not all(isinstance(x, dict) for x in many):
        common.refuse(f"{file} is no list of boxes", f"a .json file, a list of objects with {', '.join(sorted(KEYS))}")
    w, faults, out = stand.World(), [], []
    with book.change() as have:
        known = _messages(have, [n for x in many for n in x.get("from") or [] if isinstance(n, str)], strict=False)
        for n, x in enumerate(many, 1):
            try:
                if odd := set(x) - KEYS:
                    common.refuse(f"it has {', '.join(sorted(odd))}, which no box has", "")
                out.append(_made(w, have, x, known))
            except common.Refused as e:
                faults.append(f"entry {n}: {e.why}")
        if faults:
            common.refuse(f"nothing was loaded. {'; '.join(faults)}", "mend the file, then the same command")
    return out


def _messages(have, numbers, strict=True):
    """{number: {"at", "text"}} of these messages of the owner."""
    known, want = book.words(), set(numbers)
    out = {n: known[n] for n in want & set(known)}
    if want - set(out):
        days = max(DAYS, words._days(words._book()[0]))
        out |= {n: x for n, x in hear.kept(x for x in hear.typed(days) if hear.number(x) in want).items()}
    if want - set(out):  # known in the words of a job alone
        out |= {n: x for n, x in hear.kept(words._passed([])).items() if n in want}
    if strict and (gone := sorted(want - set(out))):
        common.refuse(f"no message of the owner has the number {', '.join(gone)}", "kit words --open shows the number of each")
    return out


def _made(w, have, x, known):
    says, of, proofs = x.get("says"), x.get("from") or [], list(dict.fromkeys(x.get("proof") or []))
    if not all(isinstance(n, str) for n in (*of, *proofs)) or not all(isinstance(x.get(key) or "", str) for key in ("on", "or", "had", "plan", "price", "seen", "again")):
        common.refuse("a value in it has another form than text", "from and proof: lists of texts; the others: text", 2)
    if not isinstance(says, str) or not says.strip():
        common.refuse("a box with no statement", 'say in one sentence what the owner gets', 2)
    if gone := [n for n in of if n not in known]:
        common.refuse(f"no message of the owner has the number {', '.join(map(str, gone))}", "kit words --open shows the number of each")
    if not of and not x.get("promised"):
        common.refuse("no message that it comes from", "--from <number>; a promise of yours that answers none: --promised")
    if not proofs:
        common.refuse("nothing says what proves it", "--proof job, word, answer:<question> or lines:<list>", 2)
    kinds = [proof.kind(p) for p in proofs]
    if any(k == "answer" and n not in w.asks for k, n in kinds):
        common.refuse("no question has the number behind `answer:`", "kit ask log all")
    if x.get("on") and not x["on"].startswith("ask:") and all(k == "answer" for k, _ in kinds):
        common.refuse("that they answered does not prove that it was done", "beside answer:<n>: job, word or lines:<list>")
    if twin := next((y for y in book.open_(have) if y["says"] == " ".join(mask.mask(says, line=False).split()) and set(y["from"]) == set(of)), None):
        common.refuse(f"box {twin['n']} says just that", "kit owe")
    marks = {n: proof.filed(w.texts, n, w.main) for k, n in kinds if k == "lines"}
    draft = {"proof": proofs, "marks": marks}
    on, claim = (_takes(w, draft, x["on"], x.get("seen") or "", x.get("or")) if x.get("on") else (None, None))
    if x.get("had") and on:
        if not on.startswith("ask:"):
            common.refuse(f"{x['had']} had it and lost it, so the owner is asked first", "no `on`, then: kit owe to <number> ask:<question> --plan ... --price ...")
        job = w.jobs.get(x["had"]) or {}
        _question(w, on, (job.get("merged") or job.get("closed") or job.get("ready") or {}).get("at"), x.get("plan"), x.get("price"))
    box = book.new(have, says, of, proofs)
    box["marks"] = marks
    box |= {key: " ".join(mask.mask(x[key], line=False).split()) for key in ("plan", "price") if x.get(key)}
    box |= {"promised": True} if x.get("promised") else {}
    box |= {"again": noted.until(x["again"], w.now)[:10]} if x.get("again") else {}
    _note(box, "made")
    if x.get("had"):
        how = {"dropped": "dropped", "gone": "gone"}.get(w.carrier(x["had"])[2]) or ("merged" if (w.jobs.get(x["had"]) or {}).get("merged") else "handed")
        _note(box, "nobody", how=how, had=x["had"])
    _put(box, on, claim)
    book.keep_words({n: known[n] for n in of})
    return box


def _takes(w, box, name, seen="", other=None):
    """(who gets the box, the claim that is kept with it), or a refusal: `other` has to be open."""
    if not (why := stand.handing(w, box, name, seen)):
        job = w.jobs.get(name) or w.reports.get(name)
        claims = job and not stand.lists(box) and (job["merged"] or stand.handed(job))
        if seen and not claims:
            common.refuse(f"--seen says nothing here: {name} is not handed in yet, or the box has lines, which a program reads", "the same command without it")
        return name, {"by": _me(), "at": book.now(), "where": " ".join(mask.mask(seen, line=False).split())} if claims else None
    if other:
        if stand.open_carrier(w, other):
            return other, None
        why += f"; and {other} is not open either"
    return common.refuse(why, "a job, a row or a question that is open; is it in there: --seen \"<where>\" (not for a box with lines); else --or <another that is open>")


def _put(box, on, claim):
    if on:
        old, box["on"] = box["on"], on
        box.pop("claim", None)  # it was said of the one that had it
        _note(box, "on", on=on, was=old)
        book.ended(box, f"handed to {on}")
    if claim:
        box["claim"] = claim
        _note(box, "claim", where=claim["where"])


def _me():
    return "the coordinator"


def _note(box, what, **more):
    return book.note(box, _me(), what, chat=os.environ.get("OPENCODE_SESSION_ID"), **more)


def to(n, name, seen="", other=None, plan=None, price=None, again=None):
    """Hands an open box on. One that somebody lost goes to nobody but a question of the owner's, until their answer to it is found."""
    w = stand.World()
    with book.change() as have:
        box = book.one(have, n)
        same = name == box["on"]
        here = stand.stand(w, box)
        if here.group == stand.NOBODY and here.how not in ("never", "asked") and not stand.lost(box):  # sooner than the next look
            book.note(box, "a program", "nobody", how=here.how, had=box["on"])
        gone = stand.lost(box)
        if gone and not same:
            _asked_first(w, box, gone, name, plan or box.get("plan"), price or box.get("price"))
        on, claim = _takes(w, box, name, seen, other) if seen or not same else (None, None)
        if gone and other and on == other != name:
            _asked_first(w, box, gone, other, plan or box.get("plan"), price or box.get("price"))
        on = None if on == box["on"] else on
        box |= {key: " ".join(mask.mask(x, line=False).split()) for key, x in (("plan", plan), ("price", price)) if x}
        box |= {"again": noted.until(again, w.now)[:10]} if again else {}
        _put(box, on, claim)
        return box


def _asked_first(w, box, gone, name, plan, price):
    """The rule for a box that had somebody and lost them: the owner hears of it once, as a question with a plan and a price, and nothing
    goes on before they answered."""
    asked = [w.asks[int(x["on"][4:])] for x in box["log"] if x["what"] == "on" and x["on"].startswith("ask:") and x["at"] >= gone["at"] and int(x["on"][4:]) in w.asks]
    if not name.startswith("ask:"):
        if not any(proof.answered(box, a, w.typed) for a in asked):
            common.refuse(f"box {box['n']} had somebody and lost them ({stand.HOW[gone['how']]}), and no answer of the owner's to that is found",
                          'ask them once, with a plan and a price: kit ask - "<question>" --pick "not done" ..., then kit owe to '
                          f"{box['n']} ask:<question> --plan \"...\" --price \"...\". They answered in other words: kit owe words {box['n']} \"<theirs>\" --answer <question>")
        return
    if open_ := next((a for a in asked if not a["done"]), None):
        common.refuse(f"question {open_['n']} about it is still open", "one question at a time")
    _question(w, name, gone["at"], plan, price)


def _question(w, name, lost, plan, price):
    """May a box that somebody lost hang on this question? `lost`: when that was, or None."""
    a = w.asks.get(int(name[4:])) if name[4:].isdigit() else None
    if a and not page.undone(a):
        common.refuse(f"question {a['n']} goes on by itself with \"{a['pick']}\", and nothing goes on here before they answered", 'the same question with --pick "not done"')
    if a and lost and a["at"] < lost:
        common.refuse(f"question {a['n']} is older than the loss", "a new question")
    if not (plan and price):
        common.refuse("no plan or no price", '--plan "<what brings it back, and when>" --price "<what it costs>"')


def prove(n, proofs, off=None, theirs=None):
    """Adds proofs, or names a list anew. Taking one off, or a list in which a wording is gone or changed, needs words of the owner."""
    w = stand.World()
    with book.change() as have:
        box, need = book.one(have, n), []
        if off == "word":
            common.refuse("what the owner has to see stays theirs to close", f"they write: box {n} done")
        if off and off not in box["proof"]:
            common.refuse(f"box {n} has no proof {off}", f"it has {', '.join(box['proof'])}")
        for x in proofs:
            kind, of = proof.kind(x)
            if kind == "answer" and of not in w.asks:
                common.refuse(f"no question {of}", "kit ask log all")
            if kind == "lines":
                had = box["marks"].get(of, [])
                on = w.carrier(box["on"])
                job = on[1] if on[0] == "job" else None
                new = proof.filed(w.texts, of, lambda repo: w.standing(job, repo) if job and not job["merged"] else w.main(repo), had)
                if gone := proof.lost(had, new):
                    need.append(f"{gone} wording{'s are' if gone > 1 else ' is'} gone from {of} or changed")
                box["marks"][of] = new
        if off:
            need.append(f"{off} comes off")
        rest = [x for x in dict.fromkeys([*box["proof"], *proofs]) if x != off]
        if not rest:
            common.refuse(f"nothing would prove box {n} any more", f"add another one in the same command; or kit owe drop {n} --words \"<theirs>\"")
        if need and not theirs:
            common.refuse("; ".join(need), "--words \"<the owner's newer words for it>\"")
        said = hear.find(theirs, box, w.now) if need else {}
        if off:
            box["marks"].pop(off.partition(":")[2], None)
        box["proof"] = rest
        _note(box, "proof", now=rest, words=said.get("text"), message=said.get("message"))
        return box


def cause(n, row):
    """Which row mends what let the box fall."""
    w = stand.World()
    with book.change() as have:
        box = next((x for x in have["boxes"] if x["n"] == n), None) or book.one(have, n)
        if not (row in w.plan.book.ids or row in w.jobs or w.plan.over(row)):
            common.refuse(f"no row {row}", 'kit plan add <id> "<what lets it happen>"')
        box["cause"] = row
        _note(box, "cause", row=row)
        return box


def words_(n, theirs, answer=None):
    """Points to a message of the owner's that says it is done, or, with `answer`, that answers this question and nothing else."""
    w = stand.World()
    with book.change() as have:
        box = book.one(have, n)
        if answer is not None and answer not in w.asks:
            common.refuse(f"no question {answer}", "kit ask log all")
        found = hear.find(theirs, box, w.now, w.asks[answer]["at"] if answer is not None else None)
        if answer is None and (found["question"] or words._yes(found["whole"])):
            common.refuse(f"\"{found['text']}\" answered something else, and says of no box that it is done", f"--answer <question> where it answers one; else they write: box {n} done")
        _note(box, "said", text=found["text"], message=found["message"], wrote=found["wrote"], answer=answer)
        return box


def drop(n, theirs):
    with book.change() as have:
        box = book.one(have, n)
        found = hear.find(theirs, box, facts.seconds(book.now()))
        _note(box, "dropped", text=found["text"], message=found["message"])
        box["dropped"] = {"at": book.now(), "words": found["text"]}
        book.ended(box, "taken off by their words")
        return box

