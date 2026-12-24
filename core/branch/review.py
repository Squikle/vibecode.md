"""`kit review`: a reviewer's verdict on one commit, as a record."""
import os
import re
import sys
from pathlib import Path

import common
from branch import mend, shared
from branch.ready import verdicts
from view import ask


def review(a) -> int:
    b = shared.need(a.id)
    if b["below"] in ("queued", "merged", "closed"):
        common.refuse(f"{a.id} is {b['below']}", f"kit batch {a.id}")
    tip = shared.tip(b) or ""
    if len(a.head) < 7 or not tip.startswith(a.head.lower()):
        common.refuse(f"{a.id} stands at {tip[:12] or 'no commit'}, not at {a.head[:12]}",
                      "review the new head and carry the open findings over")
    text = common.read(Path(a.file).resolve()) if not a.file.endswith(".json") else None
    if not (text or "").strip():
        common.refuse(f"no text in {a.file}", "write the review there first")
    saw, unseen = (_said(text, name, a.file) for name in ("Looked at", "Not looked at"))
    here, me = shared.folder(a.id), os.environ.get("OPENCODE_SESSION_ID")
    with common.lock(f"review-{a.id}"):
        old = verdicts(a.id)
        last = old[-1] if old else None
        asked = (b["ready"] or {}).get("answers") or 0  # asked again since that review: the same words are a new verdict
        if last and last["n"] > asked and (last["head"], last["verdict"], last.get("by")) == (tip, a.verdict, me) and common.read(here / last["file"]) == text:
            n = last["n"]  # run twice
        else:
            n = last["n"] + 1 if last else 1
            while (file := here / f"review-{n}.md").exists() and not file.samefile(a.file):
                n += 1  # someone's draft
            if not file.exists():
                common.write(file, text)
            level = common.read(here / "level.json")
            at = shared.now()
            common.write(here / f"review-{n}.json", {
                "id": a.id, "n": n, "head": tip, "level": level["level"] if level and level["head"] == tip else None,
                "verdict": a.verdict, "file": file.name, "at": at,
                "by": me} | ({"base": b["ready"]["base"]} if b["ready"] and b["ready"]["head"] == tip else {}))
            if lost := common.event("look", [f"look:{a.id}#{n}", f"job:{a.id}"], time=at, by=me and f"chat:{me}", to=a.verdict, commit=tip, saw=saw, unseen=unseen):
                print(f"kit: {lost}", file=sys.stderr)
    ask.went_on(me)
    print(f"REVIEWED {a.id} {n} {a.verdict} head={tip[:12]}")
    if a.mend:  # before the tick, which would merge it as it is
        try:
            return mend.mend(a.id, a.mend)
        except common.Refused:
            shared.tick()
            raise
    shared.tick()
    return 0


def _said(text: str, name: str, file: str) -> list[str]:
    """The parts that the review names after `Looked at:` or `Not looked at:`, up to the end of that paragraph."""
    found = re.search(rf"^[ \t>*_#-]*{name}[*_ ]*:[*_]*(.*(?:\n(?![\W_]*(?:not )?looked at)(?![ \t]*(?:[-*#>|]|\d+[.)])).*\S.*)*)", text, re.M | re.I)
    parts = [part for x in found[1].split(";") if (part := " ".join(x.replace("`", "").split()))] if found else []
    if not parts:
        common.refuse(f'no line "{name}:" in {file}', f'add it, parts with ";" between{", each with why" * name.startswith("Not")}: "{name}: nothing" is an answer')
    return [] if [x.lower().rstrip(".") for x in parts] == ["nothing"] else parts
