"""The build's self-check: every wikilink in a built note resolves to a note (by any path suffix, `.md` or not), a heading
of it or a Bases view (`[[X.base#View]]`). vaultify counts the rest as `dangling` and names them on stderr; the git hook
says so in one line. Stdlib only."""
import re

from vault_text import WIKI

HEAD = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.M)
CODE = re.compile(r"^(```|~~~).*?^\1\s*$", re.M | re.S)       # a fenced block: its links are text
TICKS = re.compile(r"`[^`\n]*`")
OUTSIDE = {"now": "live/Now.md"}                              # written by vault_now.py, not by the build


def norm(h: str) -> str:
    """A heading as a link names it: Obsidian drops `# | ^ : [ ] %` from the link."""
    return re.sub(r"\s+", " ", re.sub(r"[#|^:\[\]%]", " ", h)).strip()


def dangling(out: dict) -> list[str]:
    """`<note>: [[link]]` for each link in `out` (rel path -> bytes) that names nothing, in note order."""
    md = {r: d.decode("utf-8", errors="replace") for r, d in out.items() if r.endswith(".md")}
    heads = {r: {norm(h) for h in HEAD.findall(t)} for r, t in md.items()}
    idx = {}                                                  # every name a link may use -> the note
    for r in out:
        parts = r.split("/")
        for i in range(len(parts)):
            suf = "/".join(parts[i:]).lower()
            idx.setdefault(suf, r)
            if r.endswith(".md"):
                idx.setdefault(suf[:-3], r)
    for name, r in OUTSIDE.items():
        idx.setdefault(name, r)
    bad = []
    for r, t in md.items():
        for name in WIKI.findall(TICKS.sub("", CODE.sub("", t))):
            nm, _, sub = name.split("|", 1)[0].partition("#")
            hit = idx.get(nm.strip().lower())
            if not hit or sub and (
                    hit.endswith(".base") and f"name: {sub}\n" not in out[hit].decode("utf-8", errors="replace")
                    or hit.endswith(".md") and norm(sub) not in heads.get(hit, ())):
                bad.append(f"{r}: [[{name}]]")
    return bad
