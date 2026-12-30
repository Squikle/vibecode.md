"""Where each box stands: worked out from the jobs, the plan, the questions and git at each look, never stored.

`left(b)` is the refusal of a hand-in: what a job that is handed in leaves behind."""
import contextlib
import functools
import types

import common
from branch import core_change, ready, shared, state
from deploy import look as deployed
from engine import said
from owed import book, proof
from plan import rows
from tick import facts
from view import ask as asks

NOBODY, SURE, YOU, WORK, PLAN = "nobody", "sure", "you", "work", "plan"
GRACE_S = 30 * 60  # so long a box may stand with nobody, and a message with no box, before anybody is told
HOW = {"never": "it never had anybody", "dropped": "the job that had it was dropped", "gone": "its row left the plan and nothing was built",
       "handed": "the job was handed in without it", "merged": "the job went in without it", "asked": "you answered, and nobody has taken it up since"}
DOING = {"queued": "next in line", "building": "it is being built", "red": "its test run failed, it is being repaired", "changes": "its review asked for changes",
         "conflict": "it is fitted to newer work", "checking": "it is being checked", "gate-lost": "its test run starts anew", "mergeable": "it is ready and goes in next"}
TRY_MOST = 320


class World:
    """What the boxes hang on, asked once for all of them. `batches`: as `state.batches` gives them."""

    def __init__(self, batches=None, now=None, kept=None):
        self.now = facts.seconds(book.now()) if now is None else now
        self.jobs = {b["id"]: b for b in (state.batches() if batches is None else batches)}
        self.asks = {a["n"]: a for a in asks._read()}
        self.texts, self.lists, self.stands, self.refs = proof.Texts(kept), {}, {}, {}

    def typed(self, since):
        """What the owner typed or chose since then, by the clock of the messages."""
        from owed import hear
        return hear.typed(max(0, self.now - facts.seconds(since)) / 86400 + 0.01)

    @functools.cached_property
    def plan(self):
        return rows.Now(rows.Backlog(common.home()))

    @functools.cached_property
    def reports(self):
        """{a row: the newest job whose report says that it does this row too}"""
        return {name: b for b in self.jobs.values() if b["below"] != "queued" and not dropped(b)
                for name in ready.covers(common.read(shared.folder(b["id"]) / "report.md") or "")}

    def carrier(self, on):
        """What has the box: ("ask", the question), ("job", it), ("row", its name) or None, and why nobody has it, a key of `HOW`, or ""."""
        if not on:
            return None, None, "never"
        if on.startswith("ask:"):
            a = self.asks.get(int(on[4:]))
            return ("ask", a, "") if a and not a["done"] else (None, a, "asked")
        job = self.jobs.get(on) or self.reports.get(on)
        if job:
            return (None, None, "dropped") if dropped(job) else ("job", job, "")
        if on in self.plan.book.ids:
            return "row", on, ""
        return ("done", on, "") if self.plan.over(on) else (None, None, "gone")

    # --- which text

    def main(self, of):
        return self._sha(of, "refs/heads/main")

    def _sha(self, of, ref):
        if (of, ref) not in self.refs:  # for this look alone: a branch moves
            self.refs[of, ref] = shared.sha(ref, self.texts.top(of))
        return self.refs[of, ref]

    def in_use(self, of):
        """The commit that the version they use was made from: where vibecode is built that is an older one than `main`. None: git does not know it."""
        if not of and deployed.is_kit(self.texts.top(None)) and (man := deployed.on_disk(common.home())):
            return self._sha(None, man["from"])
        return self.main(of)

    def standing(self, job, of):
        """What a list of this repository is read in for this open job: its lane, or once it is handed in, `main` with it, as the merge would
        make it. A list of the other repository has nothing to look for in a job: there `main` counts."""
        if whose(job) != of:
            return self.main(of)
        head = job["ready"]["head"] if handed(job) else state.head(job["batch"]) or job["head"]
        if not handed(job):
            return head
        main = self.main(of)

        def join():
            with working(of):
                tree, clash = shared.compose(main, head)
            return head if clash else tree
        return self.texts.once(["join", of, main, head], join)

    def reaches(self, job):
        """Is this merged job in the version they use?"""
        of, merge = whose(job), job["merged"].get("merge")
        use = self.in_use(of)
        return bool(merge and use) and self.texts.once(["in", of, merge, use], lambda: shared.git("merge-base", "--is-ancestor", merge, use, cwd=self.texts.top(of)).returncode == 0)

    def lines(self, box, tree_of):
        """(`Count` of all its lists in the trees that `tree_of(of)` names, or None when it has none; why a list cannot be told, or "")"""
        counts, odd = [], ""
        for name in lists(box):
            try:
                if name not in self.lists:
                    have = proof.listed(name)
                    self.lists[name] = have, proof.marks(have["lines"])
                have, marks = self.lists[name]
                if marks != [list(x) for x in box["marks"].get(name, [])]:
                    odd = odd or f"its list {name} was changed since, so it proves nothing until it is named again"
                elif not (tree := tree_of(have["of"])):
                    odd = odd or "the version in use comes from a commit that is not on this computer"
                else:
                    counts.append(self.texts.count(have["of"], tree, have["lines"]))
            except common.Refused as e:
                odd = odd or e.why
        return (proof.Count(*(sum(x[i] for x in counts) for i in range(4)), [y for x in counts for y in x.some][:proof.SHOWN]) if counts else None), odd

    def asks_yes(self, job):
        """Does this finished job wait for the owner's yes?"""
        if job["below"] != "mergeable" or not job.get("ready"):
            return False

        def get():
            with working(whose(job)), contextlib.suppress(common.Refused):
                return bool(core_change.says(job))
            return False
        return self.texts.once(["yes", job["id"], job["ready"]["head"], (job["review"] or {}).get("n"), (job["review"] or {}).get("core")], get)


@contextlib.contextmanager
def working(of):
    """The functions of `branch/` work in the repository that `common.OF` names."""
    was, common.OF = common.OF, of
    try:
        yield
    finally:
        common.OF = was


def whose(job):
    return (job["batch"] or {}).get("of")


def dropped(job):
    return job["below"] == "closed" and not job["merged"]


def handed(job):
    """Handed in and not merged: what is in it now is what goes in."""
    return bool(job.get("ready")) and not job["merged"] and job["below"] not in (*state.FILLS, "queued", "closed", "stopped")


def lists(box):
    return [x.partition(":")[2] for x in box["proof"] if x.startswith("lines:")]


def stand(w, box):
    """Where it stands now: `group`; `why`, in words for the owner; `how`, a key of `HOW` when nobody has it; `job`, its job if it has one;
    `proved`, what shows it once all its proofs hold; `tried`, how one tries it. Worked out anew once something was written down on the box."""
    key = box["n"], len(box["log"]), box["on"]
    if key not in w.stands:
        w.stands[key] = _stand(w, box)
    return w.stands[key]


def _stand(w, box):
    what, it, how = w.carrier(box["on"])
    job = it if what == "job" else None
    out = functools.partial(_out, job=job, tried=tried(job) if job and job["merged"] else "")
    now, odd = w.lines(box, w.in_use)
    fit = now is not None and not odd and not now.old and not now.new
    used = bool(job and job["merged"]) and w.reaches(job)
    missing, saw = _missing(w, box, job, fit, used)
    if not missing and not odd and (now is None or fit):
        return out(None, "", proved="; ".join(saw), commit=w.in_use(whose(job) if job else None))
    if what == "ask":
        return out(YOU, f"question {it['n']}: {it['ask']}")
    if what is None:
        if how == "asked" and not (now and (now.old or now.new)) and all(x in ("word", "answer") for x in missing):
            return out(SURE, odd or _look(box, missing))
        return out(NOBODY, HOW[how], how=how)
    if job and (job["merged"] or handed(job)) and lists(box):
        at, bad = (now, odd) if job["merged"] and fit else w.lines(box, w.main if job["merged"] else functools.partial(w.standing, job))
        if at and at.old:
            return out(NOBODY, f"{HOW[how := 'merged' if job['merged'] else 'handed']}: {proof.says(at)}", how=how)
        if bad or at and at.new:
            return out(SURE, bad or proof.says(at))
        if used and not (now.old or now.new) and missing:
            return out(SURE, _look(box, missing))
    elif used and missing:
        return out(SURE, _look(box, missing))
    if odd or box["proof"] == ["word"] and what == "done":
        return out(SURE, odd or _look(box, missing))
    if what == "done":
        return out(SURE, "its row is done, and nothing shows that this went in with it")
    name = box["on"]
    if open_ := next((a for a in w.asks.values() if not a["done"] and a["batch"] and a["batch"] in (name, job and job["id"])), None):
        return out(YOU, f"question {open_['n']}: {open_['ask']}")
    if what == "row":
        return out(PLAN, "in the plan, with its turn")
    if w.asks_yes(job):
        return out(YOU, "it is finished and waits for your yes")
    return out(WORK, "it is in, and comes with the next version" if job["merged"] else DOING.get(job["below"], "it stands: a record of it cannot be read"))


def _out(group, why, how="", job=None, proved="", commit=None, tried=""):
    return types.SimpleNamespace(group=group, why=why, how=how, job=job, proved=proved, commit=commit, tried=tried)


def _missing(w, box, job, fit, used):
    """(which proofs beside the lines do not hold: "job", "word", "answer"; what shows those that do, for the owner)"""
    missing, saw, word = [], [], proof.told(box)
    if lists(box) and fit:
        saw.append("every new line of it stands in the version you use, and no old one")
    for x in box["proof"]:
        kind, n = proof.kind(x)
        if kind == "word":
            saw.append(f"closed by your words: \"{word['text']}\"") if word else missing.append(kind)
        elif kind == "job":
            where = used and proof.seen(job, box["n"])
            if not used or not (where or word or fit):
                missing.append(kind)
            else:
                saw.append("its job is in the version you use" + f", and its reviewer saw it: {where}" * bool(where))
                saw += [f"closed by your words: \"{word['text']}\""] if word and not where and not fit else []
        elif kind == "answer":
            a = w.asks.get(n)
            found = a and w.texts.once(["answer", box["n"], n, a.get("closed_at"), len(box["log"])], lambda a=a: _answer(w, box, a))
            saw.append(f"closed by your answer to question {n}: \"{found}\"") if found else missing.append(kind)
    return missing, list(dict.fromkeys(saw))


def _answer(w, box, a):
    found = proof.answered(box, a, w.typed) or {}
    return said.shown(common.engine(), found) if "sid" in found else found.get("text")  # without it: from the box, where it stands as shown


def _look(box, missing):
    """What one looks at for a box that no program can close."""
    if missing == ["answer"]:
        return "you were asked, and no words of yours are found that answer it"
    claim = box.get("claim")
    said = f"{claim['by']} said on {day(claim['at'])} where one sees it: {claim['where']}. " if claim else ""
    return f"{said}No program can check it. Is it so? Write: box {box['n']} done"


def day(iso):
    return f"{int(iso[8:10])} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(iso[5:7]) - 1]}"


def tried(job):
    """The line that its report gives the owner to try it."""
    text = common.read(shared.folder(job["id"]) / "report.md") or ""
    found = text.partition("\n## Try\n")[2].partition("\n## ")[0]
    return " ".join(found.split())[:TRY_MOST]


# --- who may have it

def handing(w, box, name, seen=""):
    """May this one have the box? "" or why not. A job that is handed in or merged already is asked in this moment, for nobody asks it later:
    its lines hold, or somebody says where one sees it (`seen`), which is kept as a claim and closes nothing."""
    if name.startswith("ask:"):
        a = w.asks.get(int(name[4:])) if name[4:].isdigit() else None
        return "" if a and not a["done"] else f"there is no open question {name[4:]}"
    job = w.jobs.get(name) or w.reports.get(name)
    if not job:
        return "" if name in w.plan.book.ids else f"no job and no row of the plan is named {name}"
    if dropped(job):
        return f"{name} was dropped"
    if job["below"] == "stopped":
        return f"a record of {name} cannot be read"
    if not job["merged"] and not handed(job):
        return ""
    if lists(box):
        at = [w.lines(box, tree) for tree in ((w.in_use, w.main) if job["merged"] else (functools.partial(w.standing, job),))]
        if any(x and not odd and not x.old and not x.new for x, odd in at):
            return ""
        return f"{name} is {'merged' if job['merged'] else 'handed in'} without it: {at[-1][1] or proof.says(at[-1][0])}"
    return "" if seen else f"{name} is {'merged' if job['merged'] else 'handed in'} already, and nothing says where one sees this in it"


def open_carrier(w, name):
    """Can work on it still begin or go on there?"""
    job = w.jobs.get(name) or w.reports.get(name)
    return not handing(w, {"proof": []}, name) and not (job and (job["merged"] or handed(job)))


# --- the refusal of a hand-in

def left(b, w=None):
    """What this job leaves behind, a reason for each box on it or on a row that its report covers. `.kit/profile.py` gives this to `kit ready`."""
    try:
        if not book.there():
            return []
        have = book.read()
    except common.Refused as e:
        return [f"{e.why}; {e.fix}"]
    report = common.read(shared.folder(b["id"]) / "report.md") or ""
    names, out = {b["id"], *ready.covers(report)}, []
    boxes = [x for x in book.open_(have) if x["on"] in names]
    w = w or (World([b]) if boxes else None)
    for box in boxes:
        what = f"box {box['n']}, \"{box['says']}\""
        count, odd = w.lines(box, lambda of: shared.sha("HEAD", b["tree"]) if whose(b) == of else w.main(of))
        if odd:
            out.append(f"{what}: {odd}; the coordinator names it: kit owe proof {box['n']} lines:<the list>")
        elif count and (count.old or count.new):
            out.append(f"{what}: {proof.says(count)}")
        if (not lists(box) or "word" in box["proof"]) and not proof.line(box["n"], report):
            out.append(f"{what}: the report does not say where one sees it. Copy this line into it: `- box {box['n']}: done, <where one sees it>. It asks: {box['says']}. "
                       f"Reviewer: write \"- box {box['n']}: done, <where you saw it>\" in your review, or it stays not sure.`")
    if out:
        book.event("refused", job=b["id"], boxes=[x["n"] for x in boxes])
        out.append("a box that somebody else is to bring: the coordinator hands it on, kit owe to <number> <job or row>")
    return out


def since(box):
    return box["log"][0]["at"] if box["log"] else ""


def age(box, now):
    """"new", "3 hours", "2 days"."""
    s = max(0, now - facts.seconds(since(box)))
    n, unit = (int(s // 3600), "hour") if s < 86400 else (int(s // 86400), "day")
    return f"open {n} {unit}{'s' * (n != 1)}" if n else "new"


def fresh(box, how, now):
    """It is with nobody for so short a time that this is no news yet: it was just written down, or their answer just came."""
    at = max([since(box), *(x["at"] for x in box["log"] if x["what"] == "answered")])
    return how in ("never", "asked") and now - facts.seconds(at) < GRACE_S


def lost(box):
    """The time that it had somebody and lost them, as long as nobody has it again; None: it never had anybody, or somebody has it."""
    for x in reversed(box["log"]):
        if x["what"] == "nobody" and x["how"] not in ("never", "asked"):
            return x
        if x["what"] in ("on", "back") and not str(x.get("on") or "").startswith("ask:"):
            return None
    return None

