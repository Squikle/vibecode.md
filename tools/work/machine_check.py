"""What on this machine steers this project's role sessions, and the scoped fix (SKILL.md "Machine-wide rules").

Usage: python3 -I -X utf8 tools/work/machine_check.py [check [--root <project>]]
       python3 -I -X utf8 tools/work/machine_check.py scope [--yes] <rules file>...

`check` reads, never writes: one line per finding, `WARN machine:` where something steers or is missing; exit 0.
deploy.py, `deploy.py upgrade --apply` and `deploy.py status` run the kit's copy with `--root` (the project; default:
the one this file is in), so a project deployed before it is checked too.
- rules: each machine-wide rules file a session here loads (owner_profile.machine_rules) that steers a role session
  (KINDS), and whether it is scoped (the role-scope BLOCK) or a work tool's (`managed`: never written).
- agents: a global agent named like one of this project's. OpenCode 2.4.5 merges the two (measured): this project's
  body and description win, the global's model and colour fill a gap, its permissions come first, so a rule of its that
  this project's never matches still holds.
- compaction: a role model that compacts a tenth or more off its size (role_ctx.SIZES), with the entry that mends it
  for this project alone; one with no size, whose point is unknown or past role_ctx.compact_off of its roles' highest
  `budget.ctx` (the machine's `compaction.buffer` off its `limit.input`, else off the window OpenCode's models list
  gives), with the retire.
- opencode: PATH's `opencode` against this session's server, every `opencode` on PATH (oc_cli.lines).

`scope`, only on the owner's yes (`--yes`; without it, what it would do): for each named file `check` lists that is
not managed, a byte copy beside it (`<name>.vibecode-bak-<time>`), then BLOCK appended. A link is followed to its
target and never replaced; a scoped file is left as is; nothing is deleted; configs, plugins and skills are never
opened for writing. Exit 1 when it refused a file, 2 on a wrong argument.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json, os, pathlib, re, shutil, tempfile, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import oc_cli  # noqa: E402
import owner_profile  # noqa: E402
import role_ctx  # noqa: E402

ROOT = HERE.parents[1]
ROLE_TITLE = "## This role, every turn"  # roles.py HEAD_TITLE, each role agent's first line (test_machine_check)
KINDS = (  # what in a machine-wide file steers a role session away from its brief (each seen in one, 2026-12)
    ("a precedence claim", r"\brules? (win|override|take precedence)\b|\bwins? over (every|all|any) other\b"),
    ("no subagents", r"\b(don'?t|do not|never|no)\s+(spawn\s+|use\s+|start\s+)?(any\s+)?sub-?agents?\b"
                     r"|\bsub-?agents?\b\W{1,4}don'?t\b"),
    ("memory first", r"\bmemory[- ]first\b|\brecall first\b|\b(recall|search|query)\b[^.\n]{0,40}\bmemory\b[^.\n]{0,40}"
                     r"\bfirst\b"),
    ("code-index tools", r"\b(graphify|serena|code[- ]index|codegraph)\b"),
    ("the question tool", r"\bquestion\W{0,2}\s*tool\b"),
    ("pin lines", "\N{PUSHPIN}"),
)
# Scoped already: BLOCK's mark, the kit's own reply-style (it scopes its no-subagent line itself) or a role-session
# section an owner or a coordinator wrote by hand (one machine had one in each file before this check existed).
SCOPED = re.compile(r"vibecode role-scope|beyond the roles this project's `AGENTS\.md` lets you start|\brole[- ]sessions?\b",
                    re.I)
BLOCK = (
    "<!-- vibecode role-scope: added on the owner's yes by a project's tools/work/machine_check.py scope; this file as"
    " it was is the .vibecode-bak-* copy beside it -->",
    "## Role sessions of a project",
    f"A role session is one whose system prompt opens with \"{ROLE_TITLE}\" (a project's generated role agent). In a"
    " role session the project's `AGENTS.md` and the role's brief win over this file on how to work: spawning, tools,"
    " lookups, the reply's shape, git. A claim here that this file wins over other rules files, and its rules on"
    " subagents, memory first, code-index tools, the question tool and pin lines, do not apply there; a memory hit is a"
    " lead, never a source. Security, credential and policy rules, the work tool's own rules, plugins and skills, and"
    " honesty still hold. Every other session (a direct chat) keeps every rule of this file.",
    "<!-- /vibecode role-scope -->",
)
KIT_GLOBAL = "Coordinator in any folder"  # the description of the kit's own global coordinator (deploy.py --global)
RULE_LINE = re.compile(r"\s*-\s*\{\s*action:")
SNIPPET_SHARE = 0.3  # opencode.snippet.jsonc's `compaction.buffer` "30%": it compacts at 70% of `limit.input`
SCOPE = "python3 -I -X utf8 tools/work/machine_check.py scope --yes"


def real(path) -> pathlib.Path:
    return pathlib.Path(os.path.realpath(path))


def kinds(text: str) -> list[str]:
    return [name for name, pat in KINDS if re.search(pat, text, re.I)]


def injected(root: pathlib.Path) -> set:
    """The rules files only a config the environment injects names: a work tool's, which its launcher rewrites."""
    docs = owner_profile.config_docs()
    mine = {real(p) for p in owner_profile.instruction_files(root, [d for d in docs if not d[2]])}
    return {real(p) for p in owner_profile.instruction_files(root, [d for d in docs if d[2]])} - mine


def managed(path, tool_files: set) -> str | None:
    """Why a work tool owns `path` (so it is never written), or None: an injected config names it, it lies in a temp
    or cache folder (a tool rewrites those), or it is not writable."""
    target, home = real(path), pathlib.Path.home()
    if target in tool_files:
        return "a config the environment injects names it"
    for top in (tempfile.gettempdir(), os.environ.get("XDG_CACHE_HOME") or home / ".cache", home / "Library/Caches"):
        if target.is_relative_to(real(top)):
            return f"it lies under {real(top).as_posix()}"
    return None if os.access(target, os.W_OK) else "it is not writable"


def project_env(root: pathlib.Path) -> str:
    """The project's env (`opencode`, `claude`, `pi`): `.work/seat.json`'s `env` (or `seat`), else `tools/work/kit.json`'s
    `answers.ENV`, else `pi` when `.pi/extensions/nested-rules.ts` or pi setup (`.pi/extensions/vibecode-setup` or
    `.pi/prompts/vibecode.md`) is there, else `opencode`."""
    for rel, keys in ((".work/seat.json", ("env",)), (".work/seat.json", ("seat",)),
                      ("tools/work/kit.json", ("answers", "ENV"))):
        try:
            v = json.loads((root / rel).read_text(encoding="utf-8"))
            for k in keys:
                v = v[k]
            if v in ("opencode", "claude", "pi"):
                return v
        except (OSError, ValueError, KeyError, TypeError):
            pass
    if ((root / owner_profile.PI_MARK).is_file()
            or (root / ".pi" / "extensions" / "vibecode-setup").is_dir()
            or (root / ".pi" / "prompts" / "vibecode.md").is_file()):
        return "pi"
    return "opencode"


def rules_lines(root: pathlib.Path) -> tuple[list[str], list[str]]:
    """(one line per steering rules file, the files `scope` may write: the owner's own, not scoped yet)."""
    is_pi = project_env(root) == "pi"
    out, offer, tool_files = [], [], set() if is_pi else injected(root)
    for p in owner_profile.pi_rules() if is_pi else owner_profile.machine_rules(root):
        text = owner_profile.read(p)
        found = kinds(text)
        if not found:
            continue
        name = p.as_posix() + (f" (a link to {real(p).as_posix()})" if p.is_symlink() else "")
        why, said = managed(p, tool_files), ", ".join(found)
        if SCOPED.search(text):
            out.append(f"machine: rules {name}: {said}; it scopes them for role sessions")
        elif why:
            out.append(f"WARN machine: rules {name} steers role sessions ({said}); a work tool's ({why}): leave it,"
                       " each role agent's body says this project's rules win")
        else:
            out.append(f"WARN machine: rules {name} steers role sessions ({said}): the owner may scope it (the ask"
                       " below)")
            offer.append(p.as_posix())
    return out, offer


def front(path: pathlib.Path) -> list[str]:
    """An agent file's front-matter lines; none without front matter."""
    m = re.match(r"---\r?\n(.*?)\r?\n---", owner_profile.read(path), re.S)
    return m[1].splitlines() if m else []


def key(head: list[str], name: str) -> str | None:
    return next((l.split(":", 1)[1].strip().strip('"') or None for l in head if l.startswith(f"{name}:")), None)


def agents_lines(root: pathlib.Path) -> list[str]:
    mine = {p.stem: p for d in ("agent", "agents") for p in sorted((root / ".opencode" / d).glob("*.md"))}
    out = []
    for g in sorted(p for d in ("agent", "agents") for p in (owner_profile.config_dir() / d).glob("*.md")):
        if g.stem not in mine:
            continue
        gh, ph = front(g), front(mine[g.stem])
        if (key(gh, "description") or "").startswith(KIT_GLOBAL):
            out.append(f"machine: agents {g.as_posix()} (the kit's, deploy.py --global) merges into this project's"
                       f" {g.stem} by design: this project's body, description and rules win where both match")
            continue
        n = sum(bool(RULE_LINE.match(l)) for l in gh)
        parts = [f"its model {key(gh, 'model')} (this project's file sets none)"] * bool(key(gh, "model")
                                                                                         and not key(ph, "model"))
        parts += ["its colour"] * bool(key(gh, "color") and not key(ph, "color"))
        parts += [f"its {n} permission rules first, so one this project's never matches still holds" if n else
                  "its permissions first"] * bool(n or any(l.startswith("permission") for l in gh))
        out.append(f"WARN machine: agents {g.as_posix()} shares this project's agent name `{g.stem}`; OpenCode merges"
                   f" them (this project's body and description win; from the global: {'; '.join(parts) or 'nothing'})"
                   ": rename or remove it unless it is meant for every project")
    return out


def deep(a: dict, b: dict) -> dict:
    for k, v in b.items():
        a[k] = deep(dict(a[k]), v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return a


def project_texts(root: pathlib.Path) -> list[str]:
    files = [p for d in ("", ".opencode") for p in (root / d / "opencode.json", root / d / "opencode.jsonc")]
    return [owner_profile.read(p) for p in files if p.is_file()]


def merged_config(root: pathlib.Path) -> dict:
    """The machine's config as OpenCode layers it: the global ones, this project's, then OPENCODE_CONFIG_CONTENT."""
    docs = owner_profile.config_docs()
    return layered([t for w, t, _ in docs if w != "OPENCODE_CONFIG_CONTENT"] + project_texts(root)
                   + [t for w, t, _ in docs if w == "OPENCODE_CONFIG_CONTENT"])


def layered(texts: list[str]) -> dict:
    cfg = {}
    for t in texts:
        try:
            doc = owner_profile.jsonc(t)
        except ValueError:
            continue
        if isinstance(doc, dict):
            if isinstance(doc.get("providers"), dict):  # OpenCode reads both names as one (tried: 2.4.1, 2.6.6)
                doc["provider"] = deep(dict(doc.get("provider") or {}), doc.pop("providers"))
            cfg = deep(cfg, doc)
    return cfg


def limits(model: str, cfg: dict):
    """(limit, where) of the model: the machine's config, then OpenCode's models list (its cache of models.dev)."""
    prov, _, mid = model.partition("/")
    yield ((((cfg.get("provider") or {}).get(prov) or {}).get("models") or {}).get(mid) or {}).get("limit") or {}, "config"
    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache") / "opencode/models.json"
    try:
        listed = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        listed = {}
    for p in [prov] + sorted(listed):  # the provider first; a gateway's own id: the same model under another
        yield ((((listed.get(p) or {}) if isinstance(listed, dict) else {}).get("models") or {}).get(mid) or {}).get(
            "limit") or {}, "models list"


def window(model: str, cfg: dict) -> tuple:
    """(tokens, where) the model's compaction runs off: its `limit.input`, else `limit.context`; else (None, None)."""
    return next(((lim.get("input") or lim["context"], where) for lim, where in limits(model, cfg)
                 if lim.get("input") or lim.get("context")), (None, None))


def share(buffer) -> float | None:
    """The free share a `compaction.buffer` like "30%" keeps; None for a token count or none."""
    try:
        return float(buffer.strip()[:-1]) / 100 if isinstance(buffer, str) and buffer.strip().endswith("%") else None
    except ValueError:
        return None


def point(tokens, buffer):
    """Where it compacts: a "30%" buffer keeps 30% of `tokens` free, a number that many tokens; unset: at most `tokens`."""
    if tokens is None:
        return None
    if share(buffer) is not None:
        return round(tokens * (1 - share(buffer)))
    return tokens - buffer if isinstance(buffer, (int, float)) else tokens


def input_for(retire, buffer):
    """The `limit.input` that compacts at `retire` under `buffer` (unset: the snippet's 30%)."""
    if isinstance(buffer, (int, float)) and not isinstance(buffer, bool):
        return retire + buffer
    return round(retire / (1 - (share(buffer) if share(buffer) is not None else SNIPPET_SHARE)))


def compaction_lines(root: pathlib.Path) -> list[str]:
    cfg, out = merged_config(root), []
    comp = cfg.get("compaction") if isinstance(cfg.get("compaction"), dict) else None
    if comp is None or comp.get("auto") is False or "buffer" not in comp:
        out.append("WARN machine: compaction: " + ("`compaction.auto` is false: no session compacts" if comp and
                   comp.get("auto") is False else "no `compaction.buffer` in this machine's config") + ": merge the"
                   " kit's opencode.snippet.jsonc (`auto`, `buffer` 30%, `keep`)")
    try:
        reg = json.loads((root / "tools/work/roles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    models = {}
    for role, r in (reg.get("roles") or {}).items():
        m = (r.get("model") or "").split("#")[0]
        if "/" in m and "{{" not in m:
            models.setdefault(m, []).append(role)
    buffer, k, own = (comp or {}).get("buffer"), role_ctx.k, layered(project_texts(root))
    for m, roles in models.items():
        tokens, where = window(m, cfg)
        at, top = point(tokens, buffer), max(role_ctx.ceiling(reg, x) or 0 for x in roles)
        size = (role_ctx.size_of(m) or (0, None))[1]
        full, said = next(((lim["context"], w) for lim, w in limits(m, cfg) if lim.get("context")), (None, None))
        if full and size and input_for(size, buffer) > full or next(limits(m, own))[0].get("input"):
            size = None  # its window is too small for it, or this project's own file says where: that stays
        kit = any(role_ctx.on_kit_pair(reg["roles"][x]) for x in roles)
        low = size and at is not None and at < 0.9 * size and kit
        if at is not None and not low and at <= (max(1.1 * size, top) if size else role_ctx.compact_off(top)):
            continue
        retire = sorted({role_ctx.retire_of(reg, x) for x in roles} - {None})
        when = (f"compacts at ~{k(at)}, off its {k(tokens)} `limit` in this machine's config" if where == "config"
                else f"no `limit` in this machine's config: it compacts at ~{k(at)}, off the {k(tokens)} window of"
                     " OpenCode's models list" if tokens else
                "no `limit` in this machine's config or OpenCode's models list: it may never compact")
        fix = (f"; a `limit.input` of ~{k(input_for(retire[0], buffer))} compacts at its retire ({k(retire[0])}): the"
               " kit's opencode.snippet.jsonc shows the entry") if retire else ""
        if size and kit:
            prov, _, mid = m.partition("/")
            lim = {"input": input_for(size, buffer)}
            if said != "config":  # OpenCode caps the input at its own idea of the window (2.6.6: 432000 for Claude)
                lim = {"context": max(full or 0, lim["input"]), **lim}
            entry = {"provider": {prov: {"models": {mid: {"limit": lim}}}}}
            if buffer is None:  # OpenCode's own share is another one: the input alone would compact past the size
                entry["compaction"] = {"buffer": f"{SNIPPET_SHARE:.0%}"}
            fix = (f"; its size is ~{k(size)}: merge `{json.dumps(entry)}` into this project's `.opencode/opencode.json`"
                   " (it holds for this project alone" + ("" if full else "; only if the model's window is larger than"
                   " that") + ")")
        out.append(f"WARN machine: compaction: {m} ({', '.join(roles)}) {when}{fix}")
    return out


def check(root: pathlib.Path = ROOT) -> list[str]:
    rules, offer = rules_lines(root)
    found = rules if project_env(root) == "pi" else rules + agents_lines(root) + compaction_lines(root) + oc_cli.lines()
    if offer:  # one question for every file, never run unasked
        found.append(f"WARN machine: ask the owner first, and run it only on their yes: `{SCOPE} {' '.join(offer)}`"
                     " copies each file beside it, then appends the role-session block: a role session follows this"
                     " project's rules, a direct chat every rule of the file; without `--yes` it shows what it would"
                     " write")
    return found if any(l.startswith("WARN") for l in found) else found + ["machine: nothing steers role sessions"]


def scope(root: pathlib.Path, names: list[str], yes: bool) -> tuple[int, list[str]]:
    is_pi = project_env(root) == "pi"
    sources = owner_profile.pi_rules() if is_pi else owner_profile.machine_rules(root)
    rules, tool_files, out, refused = {real(p): p for p in sources}, set() if is_pi else injected(root), [], 0
    for name in names:
        target = real(name)
        why = "not a machine-wide rules file a session here loads" if target not in rules else managed(target,
                                                                                                         tool_files)
        if why:
            refused += 1
            out.append(f"refused {name}: {why}")
            continue
        text = target.read_bytes()
        if SCOPED.search(text.decode("utf-8", "replace")):
            out.append(f"already scoped: {target.as_posix()}")
            continue
        if not yes:
            out.append(f"would copy {target.as_posix()} beside it, then append the role-session block (`--yes`: on the"
                       " owner's yes)")
            continue
        backup = target.with_name(f"{target.name}.vibecode-bak-{time.strftime('%Y-%m-%d-%H-%M-%S')}")
        shutil.copyfile(target, backup)
        nl = b"\r\n" if b"\r\n" in text else b"\n"
        with open(target, "ab") as f:  # appended: the file as it was stays its first bytes
            f.write((nl if text and not text.endswith(nl) else b"") + nl + nl.join(l.encode() for l in BLOCK) + nl)
        out.append(f"scoped {target.as_posix()} (the file as it was: {backup.name})")
    return (1 if refused else 0), out


def main(argv: list[str]) -> int:
    if argv[:1] in ([], ["check"]) and (len(argv) < 2 or len(argv) == 3 and argv[1] == "--root"):
        print("\n".join(check(pathlib.Path(argv[2]).resolve() if len(argv) == 3 else ROOT)))
        return 0
    names = [a for a in argv[1:] if a != "--yes"]
    if argv[:1] != ["scope"] or not names or any(a.startswith("-") for a in names):
        print("\n".join(__doc__.splitlines()[2:4]), file=sys.stderr)
        return 2
    code, out = scope(ROOT, names, "--yes" in argv)
    print("\n".join(out))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
