"""`kit docs settings`: what can be set, what each does (`guide/parts/settings.md`), and what it is here. The names and what
holds without them are read from the code, so that no list of them can go stale."""
import json
import re

import common
from find.mask import host, mask
from roles import roles

PAGE = common.HERE / "guide/parts/settings.md"
SECRET = re.compile(r"key|token|secret|passw|pwd|credential", re.I)
HIDDEN = "is set, not shown"
OWNER, ROLE, FILE = "kit owner set ", "roles.<role>.", ".kit/"
LOST = "no part of the kit knows it"


def words():
    """{name: what it does}, each a row of a table on the page."""
    return dict(re.findall(r"^\| `([^`]+)` \|(.*)\|$", common.read(PAGE) or "", re.M))


def known():
    """Every setting the code reads."""
    code = "\n".join(common.read(x) for x in common.HERE.rglob("*.py") if "tests" not in x.parts)
    owners = re.findall(r'^    if key == "(\w+)":$', common.read(common.HERE / "roles/owner.py"), re.M)
    files = re.findall(r'(?:\.kit/|\b(?:data|found)\(")([\w-]+\.json)', code)
    return [*common.DEFAULTS, "name", *(ROLE + x for x in sorted(roles.OPEN)), *(FILE + x for x in sorted({*files})), *(OWNER + x for x in [*common.NUMBERS, *common.CHOICES, *owners])]


def gaps():
    """Settings without a line on the page, and lines without a setting."""
    page, code = words(), known()
    return sorted([f"`{x}` has no line" for x in code if not page.get(x, "").strip()] + [f"`{x}` is no setting" for x in page if x not in code])


def _said(name, value):
    if SECRET.search(name):
        return HIDDEN
    text = mask(json.dumps(_hide(_hosts(value) if name == "let_in" else value), ensure_ascii=False))
    return text if len(text) <= 300 else text[:300] + " ..."


def _hosts(value):
    """A plug-in named by its web address: the host alone, for any part of the address may be a key."""
    if isinstance(value, dict):
        return {_hosts(key): _hosts(x) for key, x in value.items()}
    if isinstance(value, list):
        return [_hosts(x) for x in value]
    return f"a web address at {at}" if isinstance(value, str) and (at := host(value)) else value


def _hide(value):
    if isinstance(value, dict):
        return {key: HIDDEN if SECRET.search(key) else _hide(x) for key, x in value.items()}
    return [_hide(x) for x in value] if isinstance(value, list) else value


def _files(top):
    out = {}
    for path in sorted((top / ".kit").glob("*.json")):
        try:
            said = json.loads(path.read_text(encoding="utf-8-sig"))
            has = ", ".join(said) if isinstance(said, dict) else f"{len(said)} entries" if isinstance(said, list) else "one value"
            out[FILE + path.name] = f"is there, with {has}" if has else "is there, empty"
        except (OSError, ValueError) as e:
            out[FILE + path.name] = f"not read: {e}"
    return out


def here():
    """{name: what it is in this project}."""
    top, holds = common.home(), common.settings()
    own, unfit = common.read(top / ".kit/kit.json") or {}, holds["unfit"]
    his = {} if common.planted() else (common.read(common.work() / "kit/owner.json") or {}).get("set") or {}
    code, files, out = known(), _files(top), {}
    for name in dict.fromkeys([*code, *own, *files, *(OWNER + x for x in his)]):
        if name.startswith(OWNER):
            one = his.get(name.removeprefix(OWNER))
            out[name] = _said(name, one.get("value")) if one else "not set"
        elif name.startswith(FILE):
            out[name] = files.get(name, "not there")
        elif name.startswith(ROLE):
            key = name.removeprefix(ROLE)
            sets = [f"{role} {_said(key, one[key])}" for role, one in (holds["roles"] or {}).items() if isinstance(one, dict) and key in one]
            out[name] = ", ".join(sets) or "not set"
        else:
            without = _said(name, top.name if name == "name" else (holds if name in unfit else common.DEFAULTS).get(name))
            why = "counts only as the owner's word" if common.only_his(name, unfit.get(name)) else "cannot be"
            text = f"{without}, for {_said(name, unfit[name])} {why}" if name in unfit else f"not set, so {without}"
            if name in own and name not in unfit:
                text = _said(name, own[name]) + (f" here, {without} without it" if name in code else " here") * (not SECRET.search(name))
            out[name] = text + (f"; the owner's word stands above it: {_said(name, his[name].get('value'))}" if name in his else "")
    return out


def show(word):
    does, holds = words(), here()
    small = word.lower()
    names = [x for x in holds if small in x.lower()] or [x for x in holds if small in does.get(x, "").lower()]
    if not names:
        common.refuse(f"no setting speaks of {word!r}", "kit docs settings")
    code = known()
    for name in names:
        print(f"`{name}`: {holds[name]}{'' if name in code else '; ' + LOST}")
        if text := does.get(name, "").strip():
            print(f"  {text}")
    return 0
