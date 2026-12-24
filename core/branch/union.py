"""Two jobs that both add a row to one list do not collide: the merge keeps both, `main`'s first.

Only in the docs of `GROWS`, only at a place where the job added lines and changed none that was there, and only when all
lines there are of a table or a list. Anything else stays a conflict: its text needs a person."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

import common
from branch import shared

GROWS = ("BACKLOG.md", "DECISIONS.md", "QUESTIONS.md", "log/order.md")  # never code, never prose
SIZE = 40  # of git's marks: no doc has a line of so many by itself
PLACE = re.compile(rf"^<{{{SIZE}}}[^\n]*\n(.*?)^\|{{{SIZE}}}[^\n]*\n(.*?)^={{{SIZE}}}\r?\n(.*?)^>{{{SIZE}}}[^\n]*\n", re.M | re.S)
ROW = ("|", "- ", "* ")


def settle(tree: str, clash: dict) -> tuple[str, list[str]]:
    """(the tree, the files that stay in conflict). `clash`: {file: {1, 2 or 3: (mode, blob)}}, as git's index has it."""
    names, done = [x for x in clash if x in {f"{common.docs_folder()}/{y}" for y in GROWS}], {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own:
        for name in names:
            if {2, 3} <= set(clash[name]) and (text := _both(clash[name], Path(own))) is not None:
                (file := Path(own) / "text").write_bytes(text)
                done[name] = clash[name][2][0], shared.told("hash-object", "-w", "--no-filters", file).strip()
        if done:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(own) / "index")}
            shared.told("read-tree", tree, env=env)
            for name, (mode, blob) in done.items():
                shared.told("update-index", "--cacheinfo", f"{mode},{blob},{name}", env=env)
            tree = shared.told("write-tree", env=env).strip()
    return tree, [x for x in clash if x not in done]


def _both(stages: dict, own: Path) -> bytes | None:
    texts = {n: _blob(blob) for n, (_, blob) in stages.items()}
    if 1 not in texts:  # both made the file, from the same form
        texts[1] = _same(texts[2], texts[3])
    files = [own / f"side-{n}" for n in (2, 1, 3)]
    for file, n in zip(files, (2, 1, 3)):
        file.write_bytes(texts[n])
    if not 0 <= shared.git("merge-file", "-q", "--diff3", f"--marker-size={SIZE}", *files).returncode < 128:
        return None
    left = []

    def place(m):
        kept = _rows(*(m[n].splitlines(keepends=True) for n in (1, 2, 3)))
        if kept is None:
            left.append(m)
        return "".join(kept or [])
    text = PLACE.sub(place, files[0].read_bytes().decode("utf-8", "surrogateescape"))
    return None if left else text.encode("utf-8", "surrogateescape")


def _same(one: bytes, two: bytes) -> bytes:
    """The lines that both begin with."""
    out = []
    for a, b in zip(one.splitlines(keepends=True), two.splitlines(keepends=True)):
        if a != b:
            break
        out.append(a)
    return b"".join(out)


def _rows(ours: list[str], base: list[str], theirs: list[str]) -> list[str] | None:
    """`main`'s lines of one place, then those the job added there. None: the job changed one, or not all are rows."""
    if any(x.strip() and not x.startswith(ROW) for x in ours + theirs):
        return None
    new, old = [], list(base)
    for line in theirs:
        if old and line == old[0]:
            old.pop(0)
        elif line.strip() and line not in ours:
            new.append(line)
    return None if old else ours + new


def _blob(blob: str) -> bytes:
    """Byte for byte: `common.run` would give it other line ends."""
    done = subprocess.run(["git", "cat-file", "blob", blob], cwd=common.main_checkout(), stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=shared.GIT_S, creationflags=common.FLAGS if common.WIN else 0)
    if done.returncode:
        common.refuse(f"git cat-file blob {blob[:12]}: {done.stderr.decode('utf-8', 'replace').strip()}", "see git's message")
    return done.stdout
