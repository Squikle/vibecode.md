"""`kit review`: a reviewer's verdict on one commit, as a record."""
from pathlib import Path

import common
from branch import shared
from branch.ready import verdicts


def review(a) -> int:
    b = shared.need(a.id)
    if b["below"] in ("queued", "merged", "closed"):
        common.refuse(f"{a.id} is {b['below']}", f"kit batch {a.id}")
    tip = shared.sha(f"refs/heads/{b['branch']}") or ""
    if len(a.head) < 7 or not tip.startswith(a.head.lower()):
        common.refuse(f"{a.id} stands at {tip[:12] or 'no commit'}, not at {a.head[:12]}",
                      "review the new head and carry the open findings over")
    text = common.read(Path(a.file).resolve()) if not a.file.endswith(".json") else None
    if not (text or "").strip():
        common.refuse(f"no text in {a.file}", "write the review there first")
    here = shared.folder(a.id)
    with common.lock(f"review-{a.id}"):
        old = verdicts(a.id)
        last = old[-1] if old else None
        if last and (last["head"], last["verdict"]) == (tip, a.verdict) and common.read(here / last["file"]) == text:
            n = last["n"]  # run twice
        else:
            n = last["n"] + 1 if last else 1
            while (file := here / f"review-{n}.md").exists() and not file.samefile(a.file):
                n += 1  # someone's draft
            if not file.exists():
                common.write(file, text)
            level = common.read(here / "level.json")
            common.write(here / f"review-{n}.json", {
                "id": a.id, "n": n, "head": tip, "level": level["level"] if level and level["head"] == tip else None,
                "verdict": a.verdict, "file": file.name, "at": shared.now()})
    print(f"REVIEWED {a.id} {n} {a.verdict} head={tip[:12]}")
    shared.tick()
    return 0
