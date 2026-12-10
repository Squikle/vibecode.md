"""`/digest`: this project's numbers as tables, a window beside the ones before it. Read-only, the same output for the
same clock and data.

    python3 -I -X utf8 tools/work/digest.py [--since 24h] [--vs 3d] [--windows <tag|date>,...] [--json]
        [--db <opencode.db>] [--repo <dir>] [--work <dir>]

Windows: the last `--since` (`m`, `h` or `d`) after the `--vs` before it (default 24h after 3d). `--windows a,b,..`,
oldest first: a window from each to the next, the last one to now; each a tag of the repository (its commit time) or
a local date `YYYY-MM-DD[THH:MM]`. The sections (`digest_data`): spend, output, tools, spawns, gates, reviews,
builders (split by the builder's provider), mistakes, throughput; each a table and one `caveat:` line. `--json`: the same data as JSON. The `/digest` command
(`.opencode/commands/digest.md`) runs it and answers in a fixed shape.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)
import argparse
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python -I` leaves it off
import digest_data as dd  # noqa: E402
import role_data  # noqa: E402

SECTIONS = ("spend", "output", "tools", "spawns", "gates", "reviews", "builders", "mistakes", "throughput")
SPAN = re.compile(r"(\d+(?:\.\d+)?)([mhd])")
UNIT = {"m": 60_000, "h": 3_600_000, "d": dd.DAY}
DATE = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d)?")


def span(text):
    if not (m := SPAN.fullmatch(text.strip())):
        raise SystemExit(f"digest: {text!r} is no span (90m, 24h, 3d)")
    return int(float(m[1]) * UNIT[m[2]])


def edge(token, repo):
    """A window's start in ms: a local date, else the repository's tag (its commit time)."""
    if DATE.fullmatch(token):
        return dd.stamp(token.replace("T", " "))
    at = dd.git(repo, "log", "-1", "--format=%ct", token).strip() if repo else ""
    if not at.isdigit():
        raise SystemExit(f"digest: {token!r} is no date and no tag of {repo}")
    return int(at) * 1000


def windows(since, vs, given, now, repo):
    """[(name, from ms, to ms)], oldest first."""
    if given:
        names = [t.strip() for t in given.split(",") if t.strip()]
        edges = [edge(t, repo) for t in names]
        if edges != sorted(edges) or edges[-1] >= now:
            raise SystemExit("digest: --windows go oldest first, all before now")
        return list(zip(names, edges, edges[1:] + [now]))
    after, before = span(since), span(vs)
    return [(f"{vs} before", now - after - before, now - after), (f"last {since}", now - after, now)]


def collect(db, repo, work, wins, prices=None):
    """{"windows", <section>: {"rows", "caveat"}} for `wins`, every section `digest_data`'s."""
    prices = prices or role_data.load_prices()
    ss = role_data.sessions(db, wins[0][1], prices=prices)
    mlist = dd.merges(repo, wins[0][1])
    spend = dd.spend(db, ss, wins, prices)
    tally, resumes = dd.scan(db, ss, wins)
    return {"windows": wins, "spend": spend, "output": dd.output(repo, wins, mlist, spend.pop("usd")),
            "tools": dd.tools(tally, wins), "spawns": dd.spawns(db, tally, resumes, wins),
            "gates": dd.gates(repo, work, wins, mlist), "reviews": dd.reviews(work, wins),
            "builders": dd.builders(work, wins),
            "mistakes": dd.mistakes(repo, wins), "throughput": dd.throughput(db, ss, wins, mlist, repo)}


def when(ms):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000))


def render(data, name="Project"):
    wins = data["windows"]
    lines = [f"# {name} digest", "", "Windows: " + "; ".join(f"**{n}** {when(a)} -> {when(b)} ({(b - a) / dd.DAY:.2f} d)"
                                                            for n, a, b in wins), ""]
    for sec_name in SECTIONS:
        sec = data[sec_name]
        lines += [f"## {sec_name.capitalize()}", "| | " + " | ".join(n for n, _, _ in wins) + " |", "|---" * (len(wins) + 1) + "|"]
        lines += [f"| {label} | " + " | ".join(str(c) for c in cells) + " |" for label, cells in sec["rows"]]
        lines += ["", f"caveat: {sec['caveat']}"]  # apart from the table, or GFM reads it as a row
    return "\n".join(lines) + "\n"


def main(argv, now=None):
    p = argparse.ArgumentParser(prog="digest.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--since", default="24h")
    p.add_argument("--vs", default="3d")
    p.add_argument("--windows", default="")
    p.add_argument("--json", action="store_true")
    for opt in ("--db", "--repo", "--work"):
        p.add_argument(opt, default="")
    a = p.parse_args(argv)
    repo = pathlib.Path(a.repo or HERE.parent.parent)
    work = pathlib.Path(a.work) if a.work else role_data.main_work(repo)
    wins = windows(a.since, a.vs, a.windows, int((now or time.time()) * 1000), repo)
    data = collect(role_data.connect(a.db or None), repo, work, wins)
    print(json.dumps(data, ensure_ascii=False, indent=1) if a.json else render(data, work.parent.name), end="" if not a.json else "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
