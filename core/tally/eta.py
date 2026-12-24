"""How long a job takes, by what the last ones took. Never a guess: with too few it is not known."""
import statistics
import time

import common
from branch import records
from tally.merges import merges

LAST = 36  # the newest merges that count
LEAST = 10

_kept = [None, []]


def eta(ids):
    """[{"id", "low", "high", "from"}] in hours from its start to its merge: 6 of 10 jobs before it took between `low` and
    `high`, whatever their size, and `from` says so. None: not known, and `from` says why. For a job that runs also `began`; for a
    merged one `took`, and only the jobs before it count. The first call after a merge reads git (0.2 to 0.5 s), the others two file times."""
    done, out = _merged(), []
    for name in ids:
        mine = next((x for x in reversed(done) if x["id"] == name), None)
        before = [x for x in done if x["at"] < mine["at"]] if mine else done
        some, how = _like(before)
        row = {"id": name, "low": None, "high": None, "from": f"{len(some)} merges measured, {LEAST} needed"}
        if len(some) >= LEAST:
            cuts = statistics.quantiles([_hours(x, how) for x in some], n=10, method="inclusive")
            row |= {"low": round(cuts[1], 1), "high": round(cuts[7], 1), "from": f"{ANY}; the last {len(some)} merges, {how}"}
        if mine:
            row |= {"took": round(_hours(mine, how), 1) if how == FIRST or mine["kit"] else None}
        elif (batch := records.whole(common.work() / name / "batch.json", "batch")) and batch["tree"]:
            row |= {"began": batch["at"]}
        out.append(row)
    return out


ANY = "any job here, its size is not known; 4 of 10 lay outside"  # so the range is cut; tried on 668 merges: 43 % did
FIRST, ASKED = "first commit to merge", "asked for to merge"


def _like(done):
    """The newest merges measured in one way: the kit's own records once there are enough, else git."""
    own = [x for x in done if x["kit"]]
    return (own[-LAST:], ASKED) if len(own) >= LEAST else (done[-LAST:], FIRST)


def _hours(x, how):
    return (x["at"] - (x["began"] if how == FIRST else x["kit"])) / 3600


def _merged():
    top = common.main_tree() / ".git"
    stamp = [p.stat().st_mtime_ns if (p := top / name).is_file() else 0 for name in ("refs/heads/main", "packed-refs")]
    if not any(stamp) or _kept[0] != (top, stamp):
        _kept[:] = (top, stamp), merges()
    return _kept[1]


def say(ids):
    now, out = time.time(), []
    for row in eta(ids):
        line = f"{row['id']}: no estimate, {row['from']}"
        if row["low"] is not None:
            who, _, why = row["from"].partition("; the")
            line = f"{row['id']}: a job here takes {row['low']} to {row['high']} h, {who.partition(', ')[2]} (the{why})"
        if "took" in row:
            line += f"; it took {row['took']} h" if row["took"] is not None else "; how long it took is not known"
        if row.get("began"):
            line += f"; it began {(now - records.seconds(row['began'])) / 3600:.1f} h ago"
        out.append(line)
    return out
