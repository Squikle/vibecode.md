"""`## Try` of a report: `kit ready` says what is wrong with it, the page shows it (`view/try_it.py`)."""
import re


STEPS, LONG = 4, 320                  # what one line of the page holds
NOTHING = re.compile(r"^(try spec:\s*)?(none|nothing|no |n/a|-+$)", re.I)
SHORT = 100                           # of a "nothing to see: <why>"; a longer one mostly goes on with a command
BLOCK = "\0"                          # a code block that a line cannot hold
SHELL = ("", "sh", "bash", "shell", "console", "text", "powershell", "pwsh", "ps1", "cmd", "bat")
TESTS = re.compile(r"\b(?:unittest|pytest|vitest|jest|mocha|ctest)\b|\btest_\w+\.py\b"
                   r"|\b(?:npm|pnpm|yarn|bun|cargo|go|dotnet|make|mvn|gradle)\s+(?:run\s+)?(?:test|check|gate)\b", re.I)
REPORT = re.compile(r"\breport\.md\b|\.work[\\/]", re.I)
# a command with a relative path runs only in its folder, and the owner's terminal stands anywhere, mostly in their home folder
RUNS = re.compile(r"`((?:python3?|py|node|npx|npm|pnpm|yarn|bun|deno|uv|bash|sh|pwsh|powershell|docker(?:-| )compose)\s[^`]*)`", re.I)
RELATIVE = re.compile(r"(?:^|\s)(?![-\"'])(?![A-Za-z]:[\\/])(?![\\/~$%])(?![\w+.-]*://)[\w.-]+[\\/]\S*")
FOLDER = re.compile(r"\bcd\s+[`\"']*(?:[A-Za-z]:[\\/]|[~/]|\$HOME\b)|\b(?:from|in)\s+[`\"']*(?:[A-Za-z]:[\\/]|~[\\/]|/(?:Users|home|srv|opt|mnt|Volumes)/)", re.I)


def fault(report, tree):
    """(why, what to write) with every fault in it, or None. The owner does what it says after the merge, and the lane `tree` is
    gone then."""
    todo, found = steps(report), []
    if not todo:
        return "## Try is empty", 'what the owner runs or opens and what they then see, or "nothing to see"'
    if lane := lane_in(report, tree):
        found.append((f'it names the lane, "{lane}", which is gone after the merge', "say what the owner does in the project's own folder"))
    nothing = NOTHING.match(todo[0])
    if nothing and not todo[1:]:
        if len(todo[0]) > SHORT:
            found.append((f'its "nothing to see" has {len(todo[0])} characters, at most {SHORT}',
                          "say only why, the rest belongs under What changed; is there something to run or open after all, begin with that"))
    else:
        if nothing:
            found.append(('it begins with "nothing" and goes on, so the page would show none of it',
                          'one line, "nothing to see: <why>"; or only what the owner does and then sees'))
        words = " ".join(todo)
        idle = [m[0] for m in [*TESTS.finditer(" ".join(re.findall(r"`([^`]+)`", words))), *REPORT.finditer(words)]]
        if idle:
            found.append((f"""it holds {', '.join(f'"{x}"' for x in dict.fromkeys(idle))}, and a test run or a report shows the owner nothing""",
                          'only what they run or open in the thing itself and what they then see, or "nothing to see"'))
        if lost := _nowhere("\n".join(todo)):
            found.append((f'"{lost}" has a relative path, and it names no folder in full to run it in', "`cd <the project's own folder, written out in full>` before it"))
        if BLOCK in words:
            found.append(("it holds a code block that is no shell command, which a line cannot show", "name the file to open or the command to run"))
        size = len(_line(todo))
        if len(todo) > STEPS or size > LONG:
            found.append((f"it has {len(todo)} step{'s' * (len(todo) > 1)} and {size} characters, the page shows {STEPS} and {LONG}",
                          "the shortest way to see it"))
    return (f"## Try: {'; '.join(why for why, _ in found)}", "; ".join(fix for _, fix in found)) if found else None


def _nowhere(text):
    """The first command with a relative path and no folder before it or in its own sentence, or None."""
    for m in RUNS.finditer(text):
        end = re.compile(r"\.\s|\n").search(text, m.end())
        if RELATIVE.search(m[1].split(None, 1)[1]) and not FOLDER.search(text[:end.start() if end else len(text)]):
            return m[1]


def lane_in(report, tree):
    """The words under `## Try` that name the lane's folder, however it is written."""
    names = [re.escape(x).replace("\\ ", "(?: |%20)") for x in (tree.parent.name, tree.name)]
    found = re.search(rf"{names[0]}[\\/]+{names[1]}(?![\w-]|\.\w)", _part(report), re.I)
    return found[0] if found else None


def shown(todo):
    """(as many steps as a line holds, are these all?). One that does not fit is left out whole, and all after it."""
    fits = 0
    while fits < len(todo) and fits < STEPS and BLOCK not in todo[fits] and len(_line(todo[:fits + 1])) <= LONG:
        fits += 1
    return _line(todo[:fits]), fits == len(todo)


def _line(todo):
    return " ".join(f"{step}{'' if step[-1] in '.:;,!?' else '.'}" for step in todo)


def steps(report):
    """The points and paragraphs, each on one line, with the commands that follow it."""
    out, new = [], True
    parts = re.split(r"^[ \t]*```(.*)\n?", _part(report), flags=re.M)      # text, what the fence says, code, its end, text ...
    for n, part in enumerate(parts[::2]):
        lines = [x.strip() for x in part.splitlines()]
        if n % 2:
            lines, new = [_commands(parts[2 * n - 1].strip().lower(), [x for x in lines if x])], False
        for line in lines:
            bare = line if n % 2 else re.sub(r"^(?:[-*]|\d+[.)])\s+", "", line)
            if not bare:
                new = True
            elif new or bare != line or not out:
                out.append(bare)
                new = False
            else:
                out[-1] += f" {bare}"
    return out


def _commands(kind, lines):
    """A code block on one line: the commands of a shell. Any other program is pasted whole or not at all."""
    if "`" in "".join(lines) or len(lines) != 1 and kind not in SHELL:
        return BLOCK
    return ", ".join(f"`{x}`" for x in lines if len(lines) == 1 or not x.startswith("#"))


def _part(report):
    found = re.search(r"^## Try\b[^\n]*\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    return found[1] if found else ""
