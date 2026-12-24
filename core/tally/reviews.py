"""What the reviews say: the kit's own (`review-<n>.json` beside its text) and those of the older kit, read from their words."""
import collections
import re

import common
from branch import records

SEVERE = ("blocker", "must-fix", "must fix", "major")
TAG = re.compile(r"\[(spec-gap|no-test|timing|at-limit|drift|smell|other)\]", re.I)
WEIGHT = re.compile(r"\b(blocker|must[- ]fix|major|minor|nit)\b", re.I)
FINDING = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+[*\[(]*(blocker|must[- ]fix|major|minor|nit)\b", re.I)
VERDICT = re.compile(r"Verdict\W{0,6}(CHANGES NEEDED|GREEN WITH NOTES|GREEN|READY TO MERGE|APPROVED?)", re.I)
JOB = [re.compile(p, re.I) for p in (r"branch\s+`?([\w./-]+?)`?[\s,.]", r"Review:?\s+`?([\w.-]+?)`?[\s,@(]", r"batch\s+`?([\w.-]+?)`?[\s,.(]")]


def reviews(since=0):
    """[{"job", "yes": True, False or None, "at": ms, "tags": [(weight, tag)], "weights": [..]}] written after `since`, the oldest
    first. One file that cannot be read is left out."""
    out = []
    for path in (p for pat in ("*/review*.md", "*/*/review*.md") for p in common.work().glob(pat)):
        if path.name.startswith("reviewer") or (at := path.stat().st_mtime * 1000) < since:
            continue
        rec = records.whole(path.with_suffix(".json"), "review")
        if path.name == "review.md" and any(path.parent.glob("review-*.json")):
            continue  # the reviewer's own copy of one that `kit review` has kept
        text = path.read_text(encoding="utf-8", errors="replace")
        out.append({"at": records.seconds(rec["at"]) * 1000 if rec else at, "job": path.parent.name if rec else _job(path, text),
                    "yes": rec["verdict"] == "ready" if rec else _yes(text),
                    "tags": [((m[1].lower() if (m := WEIGHT.search(line)) else ""), tag.lower()) for line in text.splitlines() for tag in TAG.findall(line)],
                    "weights": [m[1].lower() for line in text.splitlines() if (m := FINDING.match(line))]})
    return sorted(out, key=lambda r: r["at"])


def _job(path, text):
    head = "\n".join(text.splitlines()[:6]) + " "
    if name := next((m[1] for rx in JOB if (m := rx.search(head))), None):
        return name.strip("`.,")
    m = re.match(r"review-(.+?)(-\d+|-r\d+)?\.md$", path.name)
    return m[1] if m and not m[1].isdigit() else path.parent.name


def _yes(text):
    word = m[1].upper() if (m := VERDICT.search(text)) else "CHANGES" if "CHANGES NEEDED" in text else "READY" if "READY TO MERGE" in text else ""
    return None if not word else not word.startswith("CHANGES")


def rounds(some):
    """{job: (when it got its first yes, or None; the reviews that asked for changes)}. A file's time is not the order it was
    written in, so each one that asked for changes counts."""
    yes, no = {}, collections.Counter()
    for r in some:
        no[r["job"]] += r["yes"] is False
        if r["yes"]:
            yes.setdefault(r["job"], r["at"])
    return {job: (yes.get(job), n) for job, n in no.items()}
