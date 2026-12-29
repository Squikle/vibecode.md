"""Why a job was built, and the decisions it names: `kit ready` asks for both, where the builder can still mend them, and the entry
of the merge has them."""
import re
from pathlib import Path

import common
from branch import land, shared
from plan import decisions, docs

TOKEN = re.compile(r"\bDNEW-\w(?:[\w.-]*\w)?", re.A)
FROM = re.compile(r"^[ \t>*-]*From\**:\**[ \t]*(\S.*(?:\n(?![ \t]*(?:[-*#>|`]|[A-Z][\w ]{0,20}\**:)).*\S.*)*)", re.M)
SHOWS = re.compile(r"`[^`\n]+`|\b\d{4}-\d\d-\d\d\b|\bdecision \d+", re.I)  # what somebody can look up: a file, a job, a test, a day, a decision
LONG = 400  # of the reason in an entry
NONE = "no cause named"


def cause(text: str) -> str:
    """What stands behind `From:`: the owner's words with their day, a spec, a decision or a red test."""
    found = FROM.search(text)
    said = " ".join(found[1].split()) if found else NONE
    return said if len(said) <= LONG else said[:LONG - 3].rsplit(" ", 1)[0] + "..."


def reason(batch: str, top: Path) -> str:
    """The `From:` of its brief, else of its report, else its spec in the checkout `top`. One that nobody can look up counts last."""
    said = [x for name in ("brief.md", "report.md") if (x := cause(common.read(shared.folder(batch) / name) or "")) != NONE]
    if found := next(filter(SHOWS.search, said), ""):
        return found
    specs = (docs.where("specs", *sub, f"{batch}.md", top=top) for sub in (("done",), ()))
    return next((f"`{docs.short(x, top)}`" for x in specs if x.is_file()), said[0] if said else NONE)


def own(branch: str) -> str:
    """The name that this lane gives its first decision."""
    return "DNEW-" + re.sub(r"[^\w.-]", "-", branch.rsplit("/", 1)[-1])


def unrowed(tree: Path, branch: str, head: str, report: str) -> dict[str, str]:
    """{the name of a decision that the job writes and nobody wrote down: where}. In code and in the report only the lane's own names
    count, since another one may be an example; in the docs each."""
    rows, mine = {x.get("#") for x in decisions.Decisions(tree).rows}, re.compile(re.escape(own(branch)) + r"(-\d+)?")
    folder, out, path = common.docs_folder() + "/", {}, ""
    for line in shared.told("diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--dst-prefix=b/", f"{land.MAIN}...{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:].rstrip("\t")
        elif line.startswith("+"):
            for name in TOKEN.findall(line):
                if name not in rows and (mine.fullmatch(name) or path.startswith(folder) and path.endswith(".md")):
                    out.setdefault(name, path)
    for name in TOKEN.findall(report):
        if name not in rows and mine.fullmatch(name):
            out.setdefault(name, "report.md")
    return out


def fault(b: dict, tree: Path, head: str, report: str) -> tuple[str, str] | None:
    """(why, fix) for both at once."""
    whys, fixes = [], []
    if not SHOWS.search(said := reason(b["id"], tree)):
        whys.append("nothing says why it was built" if said == NONE else f'its `From:` names nothing that one can look up: "{said[:80]}"')
        fixes.append('a line of the report: From: <the owner\'s words with their day, as 2026-01-31 14:05: "...">, or the name of the spec, the job or the red test in backticks, as `herb-page`, or decision <number>')
    if lost := unrowed(tree, b["branch"], head, report):
        whys.append("no decision has the name " + shared.names(f"{name} ({at})" for name, at in lost.items()))
        name = next(iter(lost))
        fixes.append((f"its row in {docs.short(docs.where('DECISIONS.md', top=tree), tree)}: | {name} | <what holds from now on> |" if common.desk(tree) == tree else  # else no commit of the job has the docs
                      f'ask the coordinator (kit say) to run kit decide "<what holds from now on>" --why "<why>": it gives a number; write that in place of {name}') + "; or take the name out")
    return ("; ".join(whys), f"{'; and '.join(fixes)}. Then kit ready {b['id']}") if whys else None
