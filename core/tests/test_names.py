"""What the briefs, the guide and the READMEs name is there: each command, its second word and its flags, each code file, each path
into the kit. An agent that is told of a command that does not exist tries it, and then makes something up. For commands there
is no list of exceptions: a text names one when it is built."""
import functools
import json
import re
import sys
import unittest
from pathlib import Path

import common  # noqa: F401  (the runner's path)
import kit

CORE = Path(kit.__file__).resolve().parent
SPAN, CODE = re.compile(r"`([^`\n]+)`"), re.compile(r"(?ms)^\s*```(\w*)[^\n]*\n(.*?)^\s*```")
CALL = re.compile(r"(?:^|(?<=[;&|(:])\s*)kit ([a-z][\w-]*)([^;&|]*)")
FILE = re.compile(r"(?<![\w./*<>-])[\w-]+\.(?:py|js|mjs|ts)(?![\w/*-])")
EXAMPLE = {  # names of a project's own files, and of other tools: each with where it stands
    "file.py": "any file of a project", "serve.py": "the same", "test_a.py": "the same", "b.js": "part of a name with a sign in it", "conftest.py": "a project's own, for pytest", "pins.js": "of the news plug-in, in machine/",
    "vibecode_cli.py": "of the vibecode command, in machine/",
    "core/gate/pick.json": "an example of what a job touches", "branch/to_try.fault": "a function"}


def texts():
    """Our own pages. `design/rules/` is copied word for word from others."""
    return [p for p in sorted(CORE.rglob("*.md")) if not {"tests", "node_modules"} & {*p.relative_to(CORE).parts} and "design/rules/" not in p.as_posix()]


def spans(text):
    """(line, what stands as code there): between backticks, and each line of a block."""
    for m in CODE.finditer(text):
        for n, line in enumerate(m[2].split("\n") if m[1] != "mermaid" else ()):  # a drawing holds sentences
            yield text.count("\n", 0, m.start(2)) + n + 1, line.split(" #")[0].strip()
    rest = CODE.sub(lambda m: "\n" * m[0].count("\n"), text)
    for m in SPAN.finditer(rest):
        yield rest.count("\n", 0, m.start()) + 1, m[1]


@functools.lru_cache(maxsize=None)
def said_by(part):
    """The code and the lists of a part, where its words and flags stand."""
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((CORE / part).glob("*")) if p.suffix in (".py", ".json"))


def wrong_calls(span):
    """What of `kit ...` in `span` is not there."""
    roles = json.loads((CORE / "roles/roles.json").read_text(encoding="utf-8"))
    for name, rest in CALL.findall(span):
        if name == "selftest":  # `kit.py` answers it itself
            continue
        part = kit.PARTS.get(name)
        if not part or not (CORE / part / "cli.py").is_file():
            yield f"kit {name}"
            continue
        code, words = said_by(part), rest.split()
        if words and re.fullmatch(r"[a-z][a-z-]+", words[0]):
            known = re.search(rf"(?<![\w-]){re.escape(words[0])}(?![\w-])", code) or name == "spawn" and words[0] in str(roles)
            if not known and not (CORE / part / f"{words[0]}.md").is_file():
                yield f"kit {name} {words[0]}"
        for flag in re.findall(r"(?<![\w-])--[a-z][\w-]*", rest):
            if flag not in code and not (flag == "--help" and "argparse.ArgumentParser" in code):  # it answers that one itself
                yield f"kit {name} {flag}"


def wrong_files(span, at, files):
    """What of the code files and the paths into the kit in `span`, on the page `at`, is not there."""
    for name in FILE.findall(span):
        if name not in files and name not in EXAMPLE:
            yield name
    parts = ({p.name for p in CORE.iterdir() if p.is_dir()} | {*kit.PARTS.values()}) - {"docs", "tests"}  # folders of a project too
    if re.fullmatch(r"[\w./-]+", span) and "/" in span and span not in EXAMPLE:
        first = span.split("/")[0]
        if first == "core" and not (CORE.parent / span).exists() or first == ".." and not (at.parent / span).resolve().exists() \
                or first in parts and not (CORE / span).exists() and not (at.parent / span).exists():
            yield span


def missing(at, text, files):
    return [f"{at.relative_to(CORE).as_posix()}:{n}: {what}" for n, span in spans(text) for what in (*wrong_calls(span), *wrong_files(span, at, files))]


class Names(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.files = {p.name for p in CORE.rglob("*") if p.suffix in (".py", ".js", ".mjs", ".ts")}

    def test_what_our_pages_name_is_there(self):
        pages = texts()
        self.assertGreater(len(pages), 40)
        self.assertEqual([x for at in pages for x in missing(at, at.read_text(encoding="utf-8"), self.files)], [], "build it, or take it out of the text")

    def test_each_folder_with_a_command_is_known_to_kit(self):
        self.assertEqual([p.parent.name for p in sorted(CORE.glob("*/cli.py")) if p.parent.name not in kit.PARTS.values()], [], "a line in PARTS of kit.py")

    def test_a_name_that_is_not_there_is_seen(self):
        at = CORE / "guide/x.md"
        for text, want in (("Say `kit wombat`.", ["kit wombat"]), ("`kit ask wombat 3`", ["kit ask wombat"]), ("`kit merge a --wombat`", ["kit merge --wombat"]), ("`kit start --help`", []),
                           ("```sh\ncd x; kit wombat\n```", ["kit wombat"]), ("one\n`wombat.mjs`", ["wombat.mjs"]), ("`core/wombat/x.md`", ["core/wombat/x.md"]),
                           ("`branch/wombat.json`", ["branch/wombat.json"]), ("`../wombat`", ["../wombat"]),
                           ("`kit spawn reviewer a`, `kit ask done 3 --words \"x\"`, `merge.py`, `docs/wombat.md`, `src/wombat.py/x`", [])):
            with self.subTest(text):
                self.assertEqual([x.split(": ", 1)[1] for x in missing(at, text, self.files)], want)


if __name__ == "__main__":
    sys.exit(unittest.main())
