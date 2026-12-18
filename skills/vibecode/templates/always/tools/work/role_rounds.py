"""The spawn gate's round cap (`r_rounds`, in `role_gate.RULES`): a fresh plan reviewer for a pass whose folder already
holds PLAN_ROUNDS `plan-review*.md` files, or a fresh reviewer for a batch whose `review*.md` files hold REVIEW_ROUNDS
`CHANGES NEEDED` verdicts, is a question for the owner, not another round. Why: kit trials ran 11 plan-review rounds on
one pass and a 4th code review round; the docs' caps (`docs/workflow/product.md` step 5, `reviewer-brief.md` "After
the verdict") were words only. The owner's yes to one more round, quoted on a line `More rounds: "<their words>"`,
lets it through (a pass's `Owner yes:` covers its first reviews only). The pass and the batch are read from the
prompt's `.work/plan/<pass>` and `.work/<id>/` paths (and `READY FOR REVIEW <id>`), the files from the main tree's
`.work/`."""
import re

PLAN_ROUNDS = 2  # a first plan review and one re-review of the fixed blockers and majors
REVIEW_ROUNDS = 3  # the third `CHANGES NEEDED` goes to the owner (the coordinator on a team)
PASS = re.compile(r"\.work[\\/]+plan[\\/]+([\w.-]+)")
BATCH = re.compile(r"\.work[\\/]+([\w.-]+)[\\/]|READY FOR REVIEW `?([\w.-]+)")
MORE = re.compile(r'(?m)^[ \t]*(More rounds:[ \t]*"[^"\r\n]*\S[^"\r\n]*")[ \t]*\r?$')
CHANGES = re.compile(r"(?mi)^[\s*#>|-]*verdict\b[^\n]*?\bCHANGES NEEDED\b")


def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def rounds(work, agent, prompt):
    """(folder, rounds so far, cap) of the most-reviewed pass or batch the prompt names, or None."""
    if agent == "plan-review":
        found = [(f"plan/{p}", len(list((work / "plan" / p).glob("plan-review*.md")))) for p in PASS.findall(prompt)]
        cap = PLAN_ROUNDS
    elif agent == "reviewer":
        # `READY FOR REVIEW <id>` names the batch; a prompt citing another batch's reviews is not that batch's round
        ids = {b for _, b in BATCH.findall(prompt) if b} or {a or b for a, b in BATCH.findall(prompt)}
        ids -= {"plan", "ci", "telemetry"}
        found = [(i, sum(bool(CHANGES.search(_read(f))) for f in (work / i).glob("review*.md"))) for i in ids]
        cap = REVIEW_ROUNDS
    else:
        return None
    return max(((f, n, cap) for f, n in found), key=lambda t: t[1], default=None)


def r_rounds(reg, c, facts, seen):
    if c["session"] or c["agent"] not in ("plan-review", "reviewer"):
        return None
    got = rounds(facts.work(), c["agent"], c["prompt"] or "")
    if not got or got[1] < got[2]:
        return None
    m = MORE.search(c["prompt"] or "")
    seen.update(rounds=[got[1], got[2]], folder=got[0], more=m.group(1) if m else None)
    if m:
        return None
    what = "plan reviews" if c["agent"] == "plan-review" else "`CHANGES NEEDED` reviews"
    return (f".work/{got[0]} already has {got[1]} {what}, its cap",
            "the open findings go to the owner in one question (docs/workflow/product.md step 6; a batch: "
            "docs/workflow/reviewer-brief.md, After the verdict); with their yes to one more, quote it on a line "
            "`More rounds: \"<their words>\"`")
