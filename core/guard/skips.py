"""Which tests a file has, and which of them run: read from its text, Python by `ast`, JavaScript by its brackets. For `level.py`."""
import ast
import json
import re

# the names of tests. JavaScript: `it(` and `test(`, not a method such as `/ab/.test(x)`
NAMES = {".py": re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)[ \t]*\(", re.M),
         "js": re.compile(r"(?<![.\w$])(?:it|test)(?:\.(?:only|skip|fixme|fails?|todo|concurrent))*"
                          r"(?:\.each\b[\s\S]*?[)`])?\(\s*(?P<q>['\"`])((?:\\.|(?!(?P=q)).)+)(?P=q)")}
OFF, MAYBE, ON = 0, 1, 2  # does a test run: never, on a condition, always


def names(path, lines):
    if path.endswith(".py"):
        return NAMES[".py"].findall("\n".join(lines))
    code = "\n".join(x for x in lines if not x.lstrip().startswith(("//", "*", "/*")))
    return [m[2] for m in NAMES["js"].finditer(code)]


# Which tests run. A skip that stands in a `conftest.py` or in the runner's settings: `switches`. Not seen: one in another file (a mark
# from an import, a hook or settings that a `conftest.py` or a config takes from there), a plain `return` at the top of a test,
# `({ skip }) => skip()`, and options that stand behind a test's function.

def switches(path, old, new):
    """Did what this file says about which tests run change between `old()` and `new()`? A `conftest.py` or the settings of a runner.
    Nobody can read there which tests those are, nor list every way to switch one off: any change of that part counts, and the
    report says why. A file that is gone is an empty one."""
    part = next((part for name, part in PARTS if name.fullmatch(path.rsplit("/", 1)[-1])), None)
    if not part:
        return False
    was, now = part(old()), part(new())
    if part is _package:
        now = {k: v for k, v in now.items() if k in was or not k.startswith("scripts.")}  # one more command takes no test away
    return was != now and not (part is _conftest and not now and not any(map(BRINGS.search, was)))  # with nothing of it left, all of them run


def _conftest(text):
    """The hooks of pytest, what it is told not to collect, whatever can skip, and all in this file that these use."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):  # for a newer Python than this one
        return text.split()
    units = []  # (the names that it makes, its text, the names that it uses)
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            units += [({x.asname or x.name.split(".")[0]}, f"{'.' * getattr(n, 'level', 0)}{getattr(n, 'module', '')} {x.name} {x.asname}", set()) for x in n.names]
            continue
        inside = list(ast.walk(n))
        made = {x.name for x in inside if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        units.append((made | {x.id for x in inside if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}, ast.unparse(n),
                      {x.id for x in inside if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}))
    return _with_what_it_uses(units, lambda made, text: any(re.match(r"pytest_|collect_ignore", x) for x in made) or CAN_SKIP.search(text))


CAN_SKIP = re.compile(r"collect_ignore|ignore_collect|deselect|\bskip(?:if|Test)?\b|SkipTest|importorskip|xfail")
BRINGS = re.compile(r"pytest_(?:collect_|pycollect_|generate_tests|plugins)")  # tests that are there by this file alone


def _with_what_it_uses(units, first):
    kept = [x for x in units if first(x[0], x[1])]
    for _, _, uses in kept:  # it grows on the way
        kept += [x for x in units if x not in kept and x[0] & uses]
    return sorted(text for _, text, _ in kept)


def _ini(text):
    """The sections about tests; of another one the lines that name an option of pytest. Of a file with no sections all of it."""
    out, about = [], True
    for line in filter(None, (x.strip() for x in text.splitlines() if not x.lstrip().startswith(("#", ";")))):
        if head := re.fullmatch(r"\[+([\w.:\"' -]+)\]+\s*(?:#.*)?", line):
            about = bool(re.search(r"test|tox", head[1], re.I)) and "dependencies" not in head[1]
        elif about or re.search(r"--ignore|--deselect|norecursedirs|testpaths|python_(?:files|classes|functions)", line):
            out.append(line)
    return out


def _package(text):
    """A runner's settings in `package.json`, and each command there that runs tests."""
    try:
        made = json.loads(text or "{}")
        return {**{k: v for k, v in made.items() if k in ("jest", "vitest", "mocha", "ava", "playwright", "cypress")},
                **{f"scripts.{k}": v for k, v in made.get("scripts", {}).items() if re.search(r"test|jest|mocha|cypress|\bava\b", f"{k} {v}")}}
    except (ValueError, AttributeError, TypeError):
        return {"text": text}


def _bare(text, strings=False):
    """The script without its comments, every place kept; with `strings` these are emptied too."""
    return BLANK.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if strings or m[0].startswith(("//", "/*")) else m[0], text)


def _script(text):
    return _bare(text).split()


def _vite(text):
    """The value of `test` in a file that is about more than tests, and all in this file that it uses."""
    code, empty, out = _bare(text), _bare(text, True), []
    for m in re.finditer(r"""(?<![\w$])(['"]?)test\1\s*(?:(:|=(?!=))|(?=[,}]))""", code):
        end, depth = m.end(), 0
        for x in re.finditer(r"[(\[{]|[)\]}]|[,;]", empty[m.end():] if m[2] else ""):
            depth += (x[0] in "([{") - (x[0] in ")]}")
            end = m.end() + x.start()
            if depth < 0 or not depth and x[0] in ",;":
                break
        out.append((set(), " ".join(code[m.start():end].split()), set(re.findall(r"[\w$]+", empty[m.start():end]))))
    starts = [m.start() for m in re.finditer(r"(?m)^(?=[A-Za-z])", empty)] + [len(code)]
    units = []
    for a, b in zip(starts, starts[1:]):
        m = re.match(r"(?:export\s+)?(?:const|let|var|import|(?:async\s+)?function)\b([^=(]*?)(?:=|\(|\bfrom\b)", empty[a:b])
        if m and (made := set(re.findall(r"[\w$]+", m[1]))):
            units.append((made, " ".join(code[a:b].split()), set(re.findall(r"[\w$]+", empty[a:b]))))
    return _with_what_it_uses(out + units, lambda made, _: not made) if out else []


RUNNER = r"(?:vitest|jest|playwright|cypress|karma|wdio)"
PARTS = [(re.compile(name), part) for name, part in (
    (r"conftest\.py", _conftest), (r"\.?pytest\.(?:ini|toml)|tox\.ini|setup\.cfg|pyproject\.toml", _ini), (r"package\.json", _package),
    (RUNNER + r"(?:[.-][\w-]+)*\.(?:config|conf|workspace)(?:\.[\w-]+)*\.(?:[cm]?[jt]s|json)|\.mocharc\.\w+", _script), (r"vite(?:[.-][\w-]+)*\.config(?:\.[\w-]+)*\.[cm]?[jt]s", _vite))]


SETUPS = {"setUp", "asyncSetUp", "setUpClass", "setUpModule", "setup_method", "setup_class", "setup_function", "setup_module"}
STOPS = {"skip", "xfail", "importorskip"}  # of pytest; `skipTest` is unittest's


def python(text):
    """[(a test's name, does it run)] of a Python file."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):  # for a newer Python than this one: by the lines above it
        return [(m[2], OFF if re.search(r"@.*(?:skip|xfail|expectedFailure)", m[1]) else ON) for m in re.finditer(
            r"((?:^[ \t]*@.*\n)*)^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)[ \t]*\(", text, re.M)]
    bare = {x.asname or x.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "pytest" for x in n.names if x.name in STOPS}
    pytest = {"pytest"} | {x.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for x in n.names if x.name == "pytest"}
    named = {}  # `WIN = pytest.mark.skipif(..)`, also inside an `if` or a `try`; of a function what it returns

    def learn(nodes):
        for n in nodes:
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value:
                for t in getattr(n, "targets", None) or [n.target]:
                    if isinstance(t, ast.Name):
                        named.setdefault(t.id, []).append(n.value)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                named.setdefault(n.name, []).extend(x.value for x in n.body if isinstance(x, ast.Return) and x.value)
            elif not isinstance(n, ast.ClassDef):
                for part in ("body", "orelse", "finalbody", "handlers"):
                    learn(getattr(n, part, None) or [])

    learn(tree.body)

    def word(node):
        node = node.func if isinstance(node, ast.Call) else node
        return getattr(node, "attr", None) or getattr(node, "id", "")

    def mark(expr, known=named):
        """What a decorator or a `pytestmark` says, also by a name that this file gives it."""
        hits = [n for n in ast.walk(expr) if isinstance(n, (ast.Attribute, ast.Name)) and re.fullmatch(r"skip(_\w+|[iI]f|Unless)?|xfail|expectedFailure", word(n))]
        if not hits:
            return min((mark(x, {k: v for k, v in known.items() if k != n.id}) for n in ast.walk(expr) if isinstance(n, ast.Name) for x in known.get(n.id, [])), default=ON)
        rows = any(word(n) == "parametrize" for n in ast.walk(expr) if isinstance(n, ast.Attribute))  # one row of many
        given = any(isinstance(n, ast.Call) and word(n) == "xfail" and n.args for n in ast.walk(expr))
        return OFF if not rows and not given and any(word(n) in ("skip", "xfail", "expectedFailure") for n in hits) else MAYBE

    def stops(node):
        if isinstance(node, ast.Raise):
            return node.exc is not None and word(node.exc) == "SkipTest"
        if not isinstance(node, ast.Call):
            return False
        return word(node) == "skipTest" or (isinstance(node.func, ast.Name) and node.func.id in bare) or (
            word(node) in STOPS and isinstance(node.func, ast.Attribute) and word(node.func.value) in pytest)

    def body(nodes):
        if any(stops(n.value if isinstance(n, ast.Expr) else n) and word(getattr(n, "value", n)) != "importorskip" for n in nodes):
            return OFF
        return MAYBE if any(stops(x) for n in nodes for x in ast.walk(n)) else ON

    def scan(nodes, state):
        plain = [n for n in nodes if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        state = min([state, body(plain)] + [body(n.body) for n in nodes if getattr(n, "name", "") in SETUPS])
        for n in plain:
            if isinstance(n, ast.Assign) and any(word(t) == "pytestmark" for t in n.targets):
                state = min(state, mark(n.value))
            if isinstance(n, ast.Assign) and any(word(t) == "__test__" for t in n.targets) and getattr(n.value, "value", 1) is False:
                state = OFF
        for n in nodes:
            if isinstance(n, ast.If):
                fixed = getattr(n.test, "value", None) if isinstance(n.test, ast.Constant) else None
                yield from scan(n.body, min(state, MAYBE if fixed is None else ON if fixed else OFF))
                yield from scan(n.orelse, min(state, MAYBE if fixed is None else OFF if fixed else ON))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                own = min([state, *map(mark, n.decorator_list)])
                if isinstance(n, ast.ClassDef):
                    yield from scan(n.body, own)
                elif n.name.startswith("test"):
                    yield n.name, min(own, body(n.body))
            else:
                for part in ("body", "orelse", "finalbody"):
                    yield from scan(getattr(n, part, None) or [], state)
                for one in getattr(n, "handlers", []):
                    yield from scan(one.body, state)

    return list(scan(tree.body, ON))


BLANK = re.compile(r"""//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|'(?:\\[\s\S]|[^'\\\n])*'|"(?:\\[\s\S]|[^"\\\n])*"|`(?:\\[\s\S]|[^`\\])*`"""
                   r"""|(?<=[(,=:\[!&|?{};])[ \t]*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/""")
CALL = re.compile(r"(?<![.\w$])([xf]?)(it|test|specify|describe|suite|context)((?:\s*\.\s*\w+)*)\s*(?=[(`])")
CHAIN = re.compile(r"((?:\s*\.\s*\w+)*)\s*")
TAKES = {"each", "for", "skipIf", "runIf"}  # a pair of brackets of its own before the name
NOT_RUN = {"skip", "fixme", "todo", "fail", "fails"}
MODS = {"only", "concurrent", "sequential", "serial", "parallel", "describe"} | TAKES | NOT_RUN


def script(text):
    """[(a test's name, does it run)] of a JavaScript or TypeScript file."""
    def empty(m):  # strings, comments and patterns emptied, every place kept
        blank = re.sub(r"[^\n]", " ", m[0])
        return m[0][0] + blank[1:-1] + m[0][-1] if m[0][0] in "'\"`" else blank

    code, nodes, file_state = BLANK.sub(empty, text), [], ON

    def behind(i):
        """The place behind the bracket or the template that opens at `i`."""
        if code[i] == "`":
            return code.find("`", i + 1) + 1 or len(code)
        depth = 0
        for m in re.compile(r"[(\[{]|[)\]}]").finditer(code, i):
            depth += 1 if m[0] in "([{" else -1
            if not depth:
                return m.end()
        return len(code)

    marks = [(m.start(), code[m.end():behind(m.end() - 1) - 1]) for m in re.finditer(r"(?<![.\w$])(?:this|ctx|context|t|task|testInfo|test\.info\(\))\.skip\(", code)]
    for m in CALL.finditer(code):
        mods, i = re.findall(r"\w+", m[3]), m.end()
        last = mods[-1:]
        while last and last[0] in TAKES and code[i:i + 1] in ("(", "`"):
            more = CHAIN.match(code, behind(i))
            last, i = re.findall(r"\w+", more[1])[-1:], more.end()
            mods += re.findall(r"\w+", more[1])
        if code[i:i + 1] != "(" or not set(mods) <= MODS:
            continue
        end, at = behind(i), i + 1 + len(re.match(r"\s*", code[i + 1:])[0])
        shut = code.find(code[at], at + 1) if code[at:at + 1] in ("'", '"', "`") else -1
        group, starts = m[2] in ("describe", "suite", "context") or "describe" in mods, re.compile(r"=>|\bfunction\b")
        if shut < 0 and not group and NOT_RUN & set(mods) and not re.search(r",[^,]*(?:=>|\bfunction\b)", code[i:end]):
            marks.append((m.start(), code[i + 1:end - 1]))  # `test.skip()` or `test.skip(slow, 'why')`: for what it stands in
            continue
        opens = starts.search(code, shut, end) if shut >= 0 else None
        given = code[shut + 1:opens.start() if opens else end] if shut >= 0 else ""  # `{ skip: true }`
        option = re.search(r"\b(?:skip|todo)\s*:(?!\s*false\b)\s*(true\b|['\"`])?", given)
        state = OFF if m[1] == "x" or NOT_RUN & set(mods) or (option and option[1]) else MAYBE if option or {"skipIf", "runIf"} & set(mods) else ON
        only = m[1] == "f" or "only" in mods or bool(re.search(r"\bonly\s*:\s*true\b", given))
        nodes.append([m.start(), end, None if group or shut < 0 else text[at + 1:shut], state, only])
    for place, args in marks:
        said = OFF if args.strip() in ("", "true") else MAYBE
        around = [n for n in nodes if n[0] < place < n[1]]
        if around:
            around[-1][3] = min(around[-1][3], said)
        else:
            file_state = min(file_state, said)
    chosen = any(n[4] for n in nodes)  # with an `only` nothing else in the file runs
    out = []
    for start, _, name, *_ in nodes:
        if name is not None:
            line = [n for n in nodes if n[0] <= start < n[1]]
            out.append((name, min([file_state, OFF if chosen and not any(n[4] for n in line) else ON, *(n[3] for n in line)])))
    return out
