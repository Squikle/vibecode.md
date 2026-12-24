"""What was merged into `main`, and when the work on it began: from git, and from the kit's own records."""
import datetime
import re

import common
from branch import records

SKIP = ("Merge remote-tracking branch", "Merge origin/main", "Merge branch 'main'", "Take in the server's", "What the server has")  # no work of its own
NAME = re.compile(r"Merge (?:branch ')?([\w./-]+?)'?(?:[: ]|$)")


def log(*args):
    """The lines of `git log` of `main`; none when it has no commit yet."""
    top = common.main_checkout()
    return common.git("log", "refs/heads/main", *args, cwd=top).splitlines() if common.git("for-each-ref", "refs/heads/main", cwd=top) else []


def merges():
    """[{"id", "sha", "at", "began", "kit"}], the oldest first, times in seconds. `began`: its first commit that `main` did not
    have. `kit`: when `kit start` was asked for it, or None for a merge of before."""
    line, rows = [], {}
    for row in log("--format=%H\t%P\t%ct\t%s"):
        sha, parents, at, subject = row.split("\t", 3)
        rows[sha] = parents.split(), int(at), subject
    sha = next(iter(rows), None)
    while sha in rows:
        line.append(sha)
        sha = (rows[sha][0] or [None])[0]
    there, out, asked = set(), [], _asked()
    for sha in reversed(line):
        parents, at, subject = rows[sha]
        there.add(sha)
        new, todo = [], parents[1:]
        while todo:
            if (one := todo.pop()) in rows and one not in there:
                there.add(one)
                new.append(rows[one][1])
                todo += rows[one][0]
        if len(parents) > 1 and not subject.startswith(SKIP) or sha in asked:
            name, start = asked.get(sha) or ((m[1] if (m := NAME.match(subject)) else ""), None)
            out.append({"id": name, "sha": sha, "at": at, "began": min(new, default=at), "kit": start})
    return out


def _asked():
    """{merge commit: (id, when its batch was asked for)}"""
    out = {}
    for path in common.work().glob("*/merged.json"):
        merged = records.whole(path, "merged")
        batch = records.whole(path.with_name("batch.json"), "batch") or (records.whole(path.with_name("closed.json"), "closed") or {}).get("batch")
        if merged:
            began = batch and records.fits(batch.get("at"), records.TIME) and datetime.datetime.fromisoformat(batch["at"]).timestamp()
            out[merged["merge"]] = path.parent.name, began or None
    return out
