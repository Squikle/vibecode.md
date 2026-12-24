"""Where agents bump into their tools: the same error in many chats, and the known traps with their way out. A test that fails is
work, and an error in a file that somebody reads is that file's: neither counts."""
import re

from habits.calls import COLOUR, joined

# name, what the line says, the command it needs (or None), the way out; the first that fits counts
TRAPS = [(name, re.compile(line, re.I), command and re.compile(command, re.I), do) for name, line, command, do in (
    ("ripgrep is missing", r"\brg\b.*(not recognized|not found)|rg: (command )?not found", None, "install it, then open a new shell; until then `git grep`"),
    ("a command that PowerShell does not have", r"'(head|tail|sed|awk|cut|grep|wc|touch|which|xargs|chmod|export|nl)' is not recognized as", None,
     "`Select-Object -First 20` or `-Last 20`, `Select-String`; or the whole line in bash"),
    ("git grep, options behind the pattern", r"unable to resolve revision|must come before non-option arguments|ambiguous argument '-",
     r"\bgit\b[^|;\n]*\bgrep\b", "`kit grep`, or `git grep -n -e <text> -- <path>`"),
    ("a git name that is not there", r"Needed a single revision|unknown revision|ambiguous argument|bad revision", None,
     "ask first: `git rev-parse --verify --quiet <name>`"),
    ("cut past the end of a text", r"Substring|startIndex|Index and length must refer", None, "in PowerShell `$s -replace '^(.{200}).*','$1'`, never `.Substring(0, N)`"),
    ("PowerShell could not read the line", r"Unexpected token|An empty pipe element is not allowed|Missing closing '\)'|Expressions are only allowed as the first "
     r"element of a pipeline|Variable reference is not valid|Missing property name after reference operator|An expression was expected after|Array index "
     r"expression is missing|^ParserError: \S+\.ps1:\d+|A positional parameter cannot be found that accepts argument", None,
     "more than three commands or quotes in quotes go into a script file; `${x}:` for `$x:`; `\\\"` is no escape there"),
    ("a PowerShell function with the name of an alias", r"Invoke-History|shadow\w* by (an |the |a built-in )?alias|alias \S+ shadow", None, "`Get-Alias <name>` first, or a name like `Get-Thing`"),
    ("letters broken by the console", r"mojibake|mangl\w* (non-ASCII|unicode|utf)|\u00e2\u20ac|\u00c3[\x80-\xbf]", None, "compare bytes in Python, not what the console prints"),
    ("an edit of a text that had changed", r"Could not find oldString", None, "read the lines again just before the edit; name a small piece that stands there once"),
    ("two test runs in one temp folder", r"(PermissionError|Access is denied|being used by another process).*pytest-(current|of-)", None, "a `--basetemp` of its own for each run"),
    ("Python without UTF-8", r"'charmap' codec|UnicodeEncodeError|UnicodeDecodeError", None, "`python -X utf8`, and `encoding=\"utf-8\"` at each open"),
    ("the wrong Python", r"ModuleNotFoundError|No module named", None, "the Python of the project's `.venv`"),
    ("a guessed path", r"Cannot find path|Could not find a part of the path|No such file or directory|does not exist|cannot find the (file|path)|File not found", None,
     "look first: `kit map <folder>` or `glob`"))]
ERROR = re.compile(r"^\s*([\w.]*(Error|Exception)(: | calling |$)|(fatal|error|FATAL|ERROR)(\[\w+\])?: )")
VERBS = "Get|Set|Select|Where|ForEach|Remove|New|Copy|Move|Out|Write|Invoke|Start|Stop|Test|Import|Export|ConvertFrom|ConvertTo|Add|Join|Split|Resolve|" \
        "Push|Pop|Measure|Sort|Group|Format|Read|Clear|Rename|Wait|Compare"
OWN = re.compile(  # the shell's, git's or the system's own complaint, not a text that a program printed
    r"is not recognized as|command not found|No module named|'charmap' codec|Permission denied|Access is denied|being used by another process|"
    rf"No such file or directory|Cannot find path|Could not find a part of the path|Exception calling |^\s*fatal: |^\s*({VERBS})-[A-Z]\w+: \S|"
    r"^\s*(InvalidOperation|ParserError|MethodInvocationException|RuntimeException|ParameterBindingException|CommandNotFoundException|InvalidArgument|"
    r"ObjectNotFound|PermissionDenied|ResourceUnavailable|NotSpecified): \S|Unexpected token|An empty pipe element|Missing closing|"
    r"Expressions are only allowed|Variable reference is not valid|Missing property name after|An expression was expected after|Array index expression is missing")
WRAPPED = re.compile(r"^\s{3,}\|\s+(?=[^|]*[A-Za-z])(?![~^\s])(?!.*\|\s*$)")  # PowerShell's `     | <message>`, no table in a doc
NO_ERROR = re.compile(  # a line of a listing, a diff, code, a doc or JSON; a header whose message comes below
    r"^\s*(\d+[:\t]|[+-](?![+-])|(?:[A-Za-z]:)?[^\s:|]+:\d+[:-]|[>#*\"'{}()\[/]|except\b|raise\b|catch\b|throw\b|if\b|elif\b|return\b|def\b|class\b|import\b|"
    r"from\b|- |0 errors?\b|no errors?\b|errors?: 0\b|Traceback \(most recent)|^\s*\w+(Error|Exception):?\s*$")
RUNS_TESTS = re.compile(r"\bkit(?:\.py)?['\"]?\s+(?:test|gate|selftest)\b|pytest|vitest|jest|playwright|unittest|go test|cargo test|\b(npm|pnpm|yarn) (run )?test|mocha|"
                        r"rspec|phpunit|ctest|gate\.py", re.I)
READS = re.compile(r"\b(Get-Content|gc|cat|head|tail|Select-String|sls|findstr|grep|rg|jq|Import-Csv|ConvertFrom-Json)\b|\bgit\s+(show|log|diff|blame|grep)\b|"
                   r"\.(log|out)\b", re.I)
A_TEST = re.compile(r"\bFAILED\b|\bFAIL\b|AssertionError|\bassert\b|\d+ failed|expect\(|Test timeout|Timeout \d+ms exceeded|locator\.\w+:|page\.\w+:|toBe|toHave|"
                    r"toEqual|\u2718|\u00d7", re.I)
UNKNOWN = re.compile(r"^\W*(?:[\w.-]+: )?The term '([\w.-]+)' is not recognized as")
LINES = 400
MAY = re.compile("|".join(x.pattern for x in (OWN, ERROR, WRAPPED, UNKNOWN)))


def of(calls):
    """[(key, name, the way out or None, the line, the command)]: each error of a chat."""
    out = []
    for c in calls:
        if c.failed:
            if not c.error.startswith("gate: "):  # a guard's refusal: `refusals.py` counts it
                out.append(_known(f"{c.tool}: {(c.error.splitlines() or ['error'])[0]}", c.text))
        elif c.tool == "shell":
            out += [_known(line, c.text) for line in _lines(c)]
    return out


def _lines(c):
    failed, quiet = c.code != 0, bool(READS.search(c.text) or RUNS_TESTS.search(c.text))  # no exit code: as if it had failed
    message = []  # one that PowerShell broke over several lines
    for line in [*c.out.lines(LINES, UNKNOWN if quiet and not failed else MAY), ""]:
        line = COLOUR.sub("", line)
        if quiet and not failed:  # a text that is read; but the shell says of a word of this very line that it does not know it
            m = UNKNOWN.search(line)
            if m and re.search(rf"(^|[|;&(\n])\s*{re.escape(m[1])}\b", c.text):
                yield line.strip()
            continue
        if WRAPPED.match(line):
            message.append(line.strip().lstrip("| ").strip())
            continue
        if message:
            yield joined(message)[:600]
            message = []
        if len(line) < 600 and not NO_ERROR.search(line) and (OWN.search(line) or failed and not quiet and ERROR.search(line) and not A_TEST.search(line)):
            yield line.strip()


def _known(line, command):
    for name, says, needs, do in TRAPS:
        if says.search(line) and (needs is None or needs.search(command)):
            return f"trap:{name}", name, do, line, command
    return f"error:{alike(line)}", None, None, line, command


def alike(line):
    """The line without what differs from run to run."""
    line = re.sub(r"^\|\s*|^InvalidOperation: ", "", COLOUR.sub("", line).strip())
    line = re.sub(r"(Unable to execute command):.*", r"\1", line)
    line = re.sub(r"https?://\S+", "<url>", line)
    line = re.sub(r"(?:[A-Za-z]:|\\\\[\w.$-]+)[\\/][^\s'\"]*|(?<![\w.])~?/[\w.@~+-]+(?:/[\w.@~+-]*)+", "<path>", line)
    line = re.sub(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", "<sha>", line)
    line = re.sub(r"'([^']*)'|\"([^\"]*)\"", lambda m: m[0] if re.fullmatch(r"[A-Za-z_][\w.-]{0,30}", m[1] or m[2] or "") else "<text>", line)
    return re.sub(r"\s+", " ", re.sub(r"\d+", "N", line))[:140]
