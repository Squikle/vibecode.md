"""What the owner can try of a job, out of the `## Try` of its report."""
import re

from view.now import clean

TRY, BLOCK = 240, "\0"                # the longest line of what to try; a code block of more than one line
NO_TRY = re.compile(r"^(try spec:\s*)?(none|nothing|no |n/a|-+$)", re.I)


def try_line(report, path):
    """What `## Try` of a report says, in one line; None when there is nothing to see. A step that does not fit is left out whole,
    and all after it: then the line names the report, which is at `path`."""
    part = re.search(r"^## Try\b[^\n]*\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    steps = _steps(part[1]) if part else []
    if not steps or NO_TRY.match(steps[0]):
        return None
    fits = ""
    for n, step in enumerate(steps):
        more = f"{fits} {step}{'' if step[-1] in '.:;,!?' else '.'}".strip()
        if n == 3 or BLOCK in step or len(more) > TRY:
            return clean(fits, TRY, code=True) + f"{' The rest' if fits else 'How'} is in `{path}`"
        fits = more
    return clean(fits, TRY, code=True).rstrip(".")


def _steps(text):
    """The points and paragraphs, each on one line, with the code block that follows it. `BLOCK`: one that a line cannot hold."""
    steps, new = [], True
    for n, part in enumerate(re.split(r"^[ \t]*```.*\n?", text, flags=re.M)):
        lines = [x.strip() for x in part.splitlines()]
        if n % 2:
            lines = [x for x in lines if x]
            lines, new = [f"`{lines[0]}`" if len(lines) == 1 and "`" not in lines[0] else BLOCK], False
        for line in lines:
            bare = line if n % 2 else re.sub(r"^(?:[-*]|\d+[.)])\s+", "", line)
            if not bare:
                new = True
            elif new or bare != line or not steps:
                steps.append(bare)
                new = False
            else:
                steps[-1] += f" {bare}"
    return steps
