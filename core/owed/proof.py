"""What proves a box. Each proof comes from a program or from the owner's own words; what an agent says of its work is none.

`lines:<file>`: a list of wordings, `{"from": "<commit>", "lines": [{"file", "old", "new"}]}`. Each `new` stands in its file and no `old`
does. Compared letter by letter, but for spaces, curly quotes and long dashes. Files are read at a commit, never from a folder."""
import collections
import datetime
import hashlib
import json
import re
import subprocess
from pathlib import Path

import common
from branch import records, shared
from engine import said

KINDS = ("job", "word")  # beside `answer:<n>` and `lines:<file>`
LEAST = 12  # characters: a shorter wording stands somewhere by chance
OURS = f"{common.HIDDEN}/"  # so begins a file of the hidden folder's own repository
GIT_S = 120
SHOWN, CUT = 2, 60  # of the lines that are missing: so many by name, so many characters of each
SAME = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2013": "-", "\u2014": "-", "\u2212": "-"})

Count = collections.namedtuple("Count", "old olds new news some")  # old wordings still there, of how many; new ones missing, of how many


def kind(proof):
    """("answer", 72), ("lines", "<file>"), ("job", None), ("word", None), or a refusal."""
    name, _, of = proof.partition(":")
    if name in KINDS and not of:
        return name, None
    if name == "answer" and of.isdigit():
        return name, int(of)
    if name == "lines" and of:
        return name, of
    return common.refuse(f"{proof!r} is no proof", "job, word, answer:<number of the question>, lines:<file with the wordings>", 2)


def flat(text):
    return " ".join(text.translate(SAME).split())


# --- a list of lines

def listed(name):
    """{"from", "lines", "of": whose repository} of this list; a refusal names every fault of its form at once."""
    home = common.home()
    far = name[:2].replace("\\", "/") == "//"  # on another computer: to look where it lies would already ask that one
    if far or not (at := (home / name).resolve()).is_relative_to(home.resolve()):
        common.refuse(f"{name} lies outside of {home}", "a file in .work/", 2)
    have = common.read(at) if at.suffix == ".json" else None
    if have is None:
        common.refuse(f"no list of lines {name}", 'a .json file: {"from": "<commit>", "lines": [{"file", "old", "new"}]}')
    lines = have.get("lines") if isinstance(have, dict) else None
    if not isinstance(lines, list) or not lines or not isinstance(have.get("from"), str):
        common.refuse(f"{name} is no list of lines", '{"from": "<commit>", "lines": [{"file", "old", "new"}]}')
    faults, out = [], []
    for n, x in enumerate(lines, 1):
        x = x if isinstance(x, dict) else {}
        file, words = x.get("file"), {key: flat(x[key]) for key in ("old", "new") if isinstance(x.get(key), str) and x[key].strip()}
        if not isinstance(file, str) or not file or ".." in file.split("/") or "\\" in file or file.startswith("/") or ":" in file:
            faults.append(f"line {n} names no file by its path in the repository")
        if not words:
            faults.append(f"line {n} has neither old nor new")
        for key, text in words.items():
            if len(text) < LEAST:
                faults.append(f"line {n}: {key} is under {LEAST} characters")
            if "..." in text or "\u2026" in text:
                faults.append(f"line {n}: {key} has words left out")
        out.append({"file": file, **words})
    if len({str(x["file"]).startswith(OURS) for x in out}) > 1:
        faults.append(f"it names files of two repositories, some in {OURS} and some not")
    if faults:
        common.refuse(f"{name}: {'; '.join(faults)}", "mend the list, then the same command; nothing was changed")
    return {"from": have["from"], "lines": out, "of": "vibecode" if out[0]["file"].startswith(OURS) else None}


def marks(lines):
    return [[hashlib.sha256(f"{x.get('old', '')}\0{x.get('new', '')}".encode()).hexdigest()[:8], x["file"]] for x in lines]


def lost(had, now):
    """How many wordings of before are gone or changed. A file that only moved is none."""
    return sum((collections.Counter(x[0] for x in had) - collections.Counter(x[0] for x in now)).values())


def filed(texts, name, tree_of, had=()):
    """The marks of this list, once every line of it is true at the commit that it was written from: a slip there would tick the box.
    `had`: the marks it had; a file that moved since is looked for at its path of before, and that one must be gone (`tree_of(of)`)."""
    have = listed(name)
    of, faults, now = have["of"], [], marks(have["lines"])
    top = texts.top(of)
    start = shared.sha(have["from"], top) if re.fullmatch(r"[0-9a-f]{7,64}", have["from"]) else None
    if not start or shared.git("merge-base", "--is-ancestor", start, "refs/heads/main", cwd=top).returncode:
        common.refuse(f"{name}: its \"from\", {have['from'][:40]!r}, is no commit of main", "the commit that the old wordings were copied from")
    left = collections.Counter(map(tuple, had)) - collections.Counter(map(tuple, now))  # what stood in another file before; a line that is where it was did not move
    fresh = collections.Counter(map(tuple, now)) - collections.Counter(map(tuple, had))
    for n, (x, (mark, file)) in enumerate(zip(have["lines"], now), 1):
        was = file
        if fresh[mark, file] > 0:
            fresh[mark, file] -= 1
            was = next((at for sign, at in left.elements() if sign == mark), file)
            left[mark, was] -= 1
        if was != file and texts.pages(of, tree_of(of), was):
            faults.append(f"line {n}: {was} is still there, so its line did not move to {file}")
        if "old" in x and not any(x["old"] in page for page in texts.pages(of, start, was)):
            faults.append(f"line {n}: {was} had no \"{x['old'][:CUT]}\" at {have['from'][:8]}")
    if faults:
        common.refuse(f"{name}: {'; '.join(faults)}", "mend the list, then the same command; nothing was changed")
    return now


class Texts:
    """The files of a commit or a tree, each read once. What was counted is kept by the content it was counted in, so it never grows old:
    `kept` is what the last look left, `used` what this one needed."""

    def __init__(self, kept=None):
        self.kept, self.used, self.trees, self.flat, self.tops = kept or {}, {}, {}, {}, {}

    def top(self, of):
        if of not in self.tops:
            self.tops[of] = common.main_checkout(common.place(of))
        return self.tops[of]

    def once(self, key, get):
        key = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]
        if key not in self.used:
            self.used[key] = self.kept[key] if key in self.kept else get()
        return self.used[key]

    def pages(self, of, tree, file):
        """The text of this file, or of each file in this folder, by blanks alone; [] when there is none."""
        if (of, tree) not in self.trees:
            rows = (x.split("\t", 1) for x in shared.told("ls-tree", "-r", "-z", tree, cwd=self.top(of)).split("\0") if x)
            self.trees[of, tree] = {name: how.split()[2] for how, name in rows if how.split()[1] == "blob"}
        there, file = self.trees[of, tree], file.removeprefix(OURS)
        blobs = [blob for name, blob in there.items() if name.startswith(file)] if file.endswith("/") else [there[file]] if file in there else []
        self._read(of, blobs)
        return [self.flat[x] for x in blobs]

    def _read(self, of, blobs):
        want = list(dict.fromkeys(x for x in blobs if x not in self.flat))
        if not want:
            return
        top = self.top(of)
        done = subprocess.run(["git", "cat-file", "--batch"], cwd=top, input="".join(f"{x}\n" for x in want).encode(), capture_output=True,
                              timeout=GIT_S, env=common._under(top, None), **({"creationflags": common.FLAGS} if common.WIN else {}))
        data, at = done.stdout, 0
        for blob in want:
            end = data.find(b"\n", at)
            head = data[at:end].split()
            if done.returncode or end < 0 or len(head) != 3:
                common.refuse(f"git cat-file cannot read {blob[:12]} in {top}", "see git's message: git fsck")
            size = int(head[2])
            self.flat[blob] = flat(data[end + 1:end + 1 + size].decode("utf-8", "replace"))
            at = end + 2 + size

    def count(self, of, tree, lines):
        """`Count` of these lines at that commit. `new` is cut out before `old` is looked for, as it often holds the old words; not where
        `new` is a piece of `old`: the cut would hide an old line that still stands."""
        def get():
            there, gone = [], []
            for x in lines:
                pages, old, new = self.pages(of, tree, x["file"]), x.get("old"), x.get("new")
                if new and not any(new in page for page in pages):
                    gone.append(x)
                if old and any(old in page and (not new or new in old or old in page.replace(new, "\0")) for page in pages):
                    there.append(x)
            some = [f"{x['file']}: \"{(x['old'] if there else x['new'])[:CUT]}\"" for x in (there or gone)[:SHOWN]]
            return [len(there), sum("old" in x for x in lines), len(gone), sum("new" in x for x in lines), some]
        return Count(*self.once(["count", of, tree, lines], get))


def says(count):
    """What of the lines does not hold, or ""."""
    left = f"{count.old} of {count.olds} old lines are still there" if count.old else f"{count.new} of {count.news} new lines are not there word for word" if count.new else ""
    return left and f"{left}: {'; '.join(count.some)}{' ...' * ((count.old or count.new) > len(count.some))}"


# --- the line for a box, the answer to a question, and their word

def line(n, text):
    """Where somebody says that they saw box `n` done: `- box 7: done, <where>`, or "". The form itself and a quote of it say nothing."""
    found = re.search(rf"(?mi)^[ \t]*[-*][ \t]+\**box {n}\**[ \t]*:[ \t]*done,[ \t]*(?!<)(\S.*)$", text or "")
    return found[1].strip() if found else ""


def seen(job, n):
    """What the reviewer of this merged job wrote of the box, at the very commit that went in, or ""."""
    me = common.engine().session_id("reviewer", job["id"])
    for x in reversed(records.verdicts(job["id"])):
        if x["verdict"] == "ready" and x["head"] == job["merged"]["head"] and x.get("by") == me \
                and (where := line(n, common.read(shared.folder(job["id"]) / Path(str(x.get("file"))).name))):
            return where
    return ""


def told(box):
    """The owner's own word that it is done. One that answered a question counts for that question alone."""
    return next((x for x in reversed(box["log"]) if x["what"] == "said" and "answer" not in x), None)


def answered(box, ask, typed):
    """The owner's own answer to this closed question, in what they typed or chose while it was open: {"at", "text"}, or None. An agent
    closes a question (`kit ask done`), and nobody checks the words it gives. `typed(since)`: their messages."""
    if found := next((x for x in reversed(box["log"]) if x["what"] in ("said", "answer") and x.get("answer") == ask["n"]), None):
        return found
    if not ask["done"] or not (ask.get("answer") or "").strip() or not ask.get("closed_at"):
        return None
    end = datetime.datetime.fromisoformat(ask["closed_at"]) + datetime.timedelta(minutes=1)
    texts = [x for x in typed(ask["at"]) if ask["at"] <= x["at"] <= end.isoformat(timespec="seconds")]
    texts += [{**x, "text": row} for x in texts for row in x["text"].splitlines() if row.strip() and row.strip() != x["text"].strip()]
    return said.find(ask["answer"], texts, now=end)
