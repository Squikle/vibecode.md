"""`kit map`: a file's outline, a folder's exports, where a name is declared; read from the source as it is now.

TypeScript and JavaScript are read by pattern (a declaration at the start of a line, a method at the first depth in a class
or an interface; any other `export` is shown as it stands), Python by `ast`: a map has the names at the top and the methods,
`--find` also those inside a function, an `if` or a `try`. A file that does not parse says so and stops nothing else."""
import ast
import os
import re
import shlex
import warnings
from pathlib import Path

from lookup import section, texts

SOURCES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".py")
SKIPPED = {"node_modules", "dist", "__pycache__", ".venv", ".git", ".work", ".bt", "e2e-results", "test-results"}
DOCS = (".md", ".markdown")
SIGNATURE_CHARS = 200
SIGNATURE_LINES = 8
CLOSE_NAMES = 8
NAME_CHARS = 40  # of an `export` that names nothing, in a folder's row
FOLDER_ROWS = 100  # files of a folder's answer without --all
TOP = re.compile(r"^(export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
                 r"(function\*?|class|interface|type|enum|const enum|const|let|var|namespace)\s+([A-Za-z_$][\w$]*)")
MEMBER = re.compile(r"^(?:(?:private|protected|public|readonly|static|async|abstract|override|get|set|declare)\s+)*\*?\s*"
                    r"(#?[A-Za-z_$][\w$]*)[?!]?\s*"  # then `(`, or the arrow function that a field holds
                    r"(?:[(<]|(?::[^=]*)?=\s*(?:async\s+)?(?:function\b|\([^)]*$|(?:\(.*|[\w$]+\s*)=>))")
EXPORT = re.compile(r"^export\b\s*(\S.*)")
EXPORT_LINES = 60  # of one `export { ... }`
NOT_MEMBERS = {"if", "for", "while", "switch", "return", "catch", "super", "await", "throw"}
BROKEN = (SyntaxError, ValueError, RecursionError)  # what `ast.parse` raises for a text that is no Python


def is_test(path):
    return ".test." in path.name or path.name.startswith("test_") or path.name == "conftest.py"


def ts_outline(lines):
    """(line, depth, `kind name`, exported) for each top-level declaration and each method of a class or an interface."""
    found, owner, indent = [], False, None  # `indent`: that of the first line in a class, two spaces, four or a tab
    for number, line in enumerate(lines, 1):
        inner = line.lstrip()
        if m := TOP.match(line):
            kind = m[2].rstrip("*")
            found.append((number, 0, f"{kind} {m[3]}", bool(m[1])))
            owner, indent = kind in ("class", "interface") and not line.rstrip().endswith("}"), None
        elif EXPORT.match(line):
            found.append((number, 0, braces(lines, number), True))
            owner = False
        elif line.startswith("}"):
            owner = False
        elif owner and inner:
            indent = line[:len(line) - len(inner)] if indent is None else indent
            if line == indent + inner and (m := MEMBER.match(inner)) and m[1] not in NOT_MEMBERS:
                found.append((number, 1, m[1], False))
    return found


def braces(lines, at):
    """The `export` at line `at` as it stands, a list in braces joined to its end."""
    text = lines[at - 1].strip()
    if re.match(r"export\s+(?:type\s+)?\{", text) or re.match(r"export\s+(?:const|let|var)\s+[{\[]", text):
        for line in lines[at:at + EXPORT_LINES]:
            if "}" in text or "]" in text:
                break
            text = f"{text} {line.strip()}"
    return text


def names_of(what):
    """The names of an outline row: that of a declaration, or those an `export` line gives away (`b` of `{ a as b }`)."""
    if not (found := EXPORT.match(what)):
        return [what.split()[-1]]
    if listed := re.match(r"(?:type\s+|const\s+|let\s+|var\s+)?[{\[](.*?)[}\]]", found[1]):
        parts = [re.split(r"\s*=\s*", part)[0].split() for part in listed[1].split(",")]
        return [part[-1].lstrip(".") for part in parts if part]
    if named := re.match(r"\*\s+as\s+([\w$]+)", found[1]):
        return [named[1]]
    return [texts.clip(found[1].rstrip(";"), NAME_CHARS)]


def py_outline(lines):
    """(line, depth, `kind name`, exported) for each function, class and upper-case constant, and each class's methods."""
    found, defs = [], (ast.FunctionDef, ast.AsyncFunctionDef)
    with warnings.catch_warnings():  # an odd escape in somebody's string is not this answer's business
        warnings.simplefilter("ignore")
        body = ast.parse("\n".join(lines)).body
    for node in body:
        if isinstance(node, (*defs, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "def"
            found.append((node.lineno, 0, f"{kind} {node.name}", not node.name.startswith("_")))
            if kind == "class":
                found += [(m.lineno, 1, m.name, False) for m in node.body if isinstance(m, defs)]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found += [(node.lineno, 0, f"const {t.id}", True) for t in targets if isinstance(t, ast.Name) and t.id.isupper()]
    return found


def py_deep(lines):
    """(line, `name`, the class or function it stands in) of every function and class, however deep, and the constants."""
    def walk(node, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.append((child.lineno, child.name, owner))
                walk(child, child.name)
            else:
                walk(child, owner)
    found = [(line, what.split()[-1], "") for line, depth, what, _ in py_outline(lines) if what.startswith("const ")]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        walk(ast.parse("\n".join(lines)), "")
    return sorted(found, key=lambda one: one[0])


def outline(path, lines=None):
    """The file's declarations; raises one of BROKEN for Python that does not parse."""
    lines = texts.read_lines(path) if lines is None else lines
    return py_outline(lines) if path.suffix == ".py" else ts_outline(lines)


def sources(top):
    """Each source file under `top`, the skipped folders never entered (a linked `node_modules` is never walked)."""
    for folder, dirs, files in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED)
        yield from (Path(folder, name) for name in sorted(files) if name.endswith(SOURCES))


def file_map(path):
    lines = texts.read_lines(path)
    if path.suffix.lower() in DOCS:
        return section.toc(path.as_posix(), lines)
    head = f"{path.as_posix()}: {len(lines)} lines"
    try:
        found = outline(path, lines)
    except BROKEN as error:
        return [head, f"  no outline, it does not parse: {error}"]
    if not found and path.suffix not in SOURCES:
        return [head, f"  no outline: only {', '.join(SOURCES + DOCS)} have one"]
    return [head] + [f"{line:>5}  {'  ' * depth}{texts.clip(what, SIGNATURE_CHARS)}" for line, depth, what, _ in found]


def folder_map(folder, every):
    rows, found = [], list(sources(folder))
    for path in [p for p in found if not is_test(p)] or found:  # a folder of tests alone: those
        lines = texts.read_lines(path)
        try:
            names = [name for _, depth, what, exported in outline(path, lines) if exported and depth == 0
                     for name in names_of(what)]
        except BROKEN as error:
            names = [f"(does not parse: {error})"]
        rows.append(f"{path.relative_to(folder).as_posix()} {len(lines)}: {', '.join(names)}".rstrip())
    if not every and len(rows) > FOLDER_ROWS:
        rows[FOLDER_ROWS - 1:] = [f"+{len(rows) - FOLDER_ROWS + 1} more files (--all, or name a folder in it)"]
    return rows


def signature(lines, at):
    """The declaration at line `at` (1-based), joined over its lines until its brackets close, cut to size."""
    text, depth = "", 0
    for line in lines[at - 1:at - 1 + SIGNATURE_LINES]:
        text = f"{text} {line.strip()}".strip()
        depth += sum(line.count(c) for c in "([") - sum(line.count(c) for c in ")]")
        if depth <= 0:
            break
    return texts.clip(text, SIGNATURE_CHARS)


def declarations(path, lines):
    """(line, name, its class or function or "", only passed on by an `export { ... }`) of each name in a file."""
    if path.suffix == ".py":
        return [(*one, False) for one in py_deep(lines)]
    out, owner = [], ""
    for line, depth, what, _ in ts_outline(lines):
        names = names_of(what)
        owner = names[-1] if depth == 0 else owner
        passed_on = bool(re.match(r"export\s+(?:type\s+)?[{*]", what))
        out += [(line, name, owner if depth else "", passed_on) for name in names]
    return out


def find(symbols, top):
    """(`file:line  declaration` for each symbol, in the order asked, was one missed); a miss names those that hold it, and
    the files it could not read."""
    found, passed, names, broken = {s: [] for s in symbols}, {s: [] for s in symbols}, set(), []
    for path in sources(top):
        lines, rel = texts.read_lines(path), path.relative_to(top).as_posix()
        try:
            decls = declarations(path, lines)
        except BROKEN:
            broken.append(rel)
            continue
        for line, name, owner, passed_on in decls:
            names.add(name)
            for s in found:
                cls, _, member = s.rpartition(".")
                if name == member and (not cls or cls == owner):
                    (passed if passed_on else found)[s].append(
                        f"{rel}:{line}  {f'({owner}) ' if owner else ''}{signature(lines, line)}")
    out, missed = [], False
    for s, rows in found.items():
        rows = rows or passed[s]
        if not rows:
            missed = True
            key = s.rpartition(".")[2].lower()
            close = sorted((n for n in names if key in n.lower()), key=str.lower)[:CLOSE_NAMES]
            rows = [f"{s}: not found among the declarations" + (f" (close: {', '.join(close)})" if close else "")
                    + f"; every place it stands in: kit who {shlex.quote(s)}"]
        out += rows
    if missed and broken:
        more = f", +{len(broken) - texts.NEAREST} more" if len(broken) > texts.NEAREST else ""
        out.append(f"+{len(broken)} files do not parse, what they declare is not known: {', '.join(broken[:texts.NEAREST])}{more}")
    return out, missed


def main(args):
    if args.find:
        if args.path:
            texts.bad("a path and --find together", "kit map --find <name>... looks in the current folder and below")
        rows, missed = find(args.find, Path.cwd())
        print("\n".join(rows + texts.here_only(Path.cwd())))
        return int(missed)
    if not args.path:
        texts.bad("kit map needs a file or a folder", "kit map <path>, or kit map --find <name>...")
    target = Path(args.path)
    if not target.exists():
        texts.no_path(target)
    rows = folder_map(target, args.all) if target.is_dir() else file_map(target)
    print("\n".join(rows) or f"no source file in {target.as_posix()} (read: {', '.join(SOURCES)})")
    return int(not rows)
