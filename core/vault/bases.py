"""The `*.base` files (Obsidian's tables) as data, so one that the owner changed merges by meaning, not by line.

Obsidian rewrites a base it saves (block lists, its own key order, quotes dropped), so a line merge of their file with
the build's sees conflicts where none are. `load` reads the YAML subset a base uses (block maps and lists, `[a, b]`
lists, plain and quoted scalars; anything else raises `Unsupported`, and the caller falls back to the line merge),
`dump` writes it back as Obsidian does, and `merge3` merges three trees: a key (a view: by its `name`) changed on one
side only takes that side; one changed on both sides, differently, is a conflict, named by its path."""
import json
import re

MISSING = object()
NOT_PLAIN = re.compile(r"""^[-?:,\[\]{}#&*!|>'"%@`\s]|: |\s#|:$|\s$""")
NOT_STRING = re.compile(r"^(?:~|null|true|false|yes|no|on|off|[-+]?(?:\d[\d_]*(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?|0x[\da-f]+"
                        r"|[-+]?\.inf|\.nan)$", re.I)


class Unsupported(ValueError):
    pass


class Q(str):
    """A scalar that was quoted: a string even where its text reads as a number or a bool."""


def split_key(s):
    """`key: rest` -> (key, rest) when s is a map entry (a `:` + space or end, outside quotes), else None."""
    quote = None
    for i, ch in enumerate(s):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"" and i == 0:
            quote = ch
        elif ch == ":" and (i + 1 == len(s) or s[i + 1] == " "):
            k = s[:i].strip()
            return (str(scalar(k)) if k[:1] in "'\"" else k), s[i + 1:].strip()
        elif ch in "[{" and i == 0:
            return None
    return None


def items(s):
    """The items of a flow list's inside, split on commas outside quotes."""
    out, cur, quote = [], "", None
    for ch in s:
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == ",":
            out.append(cur.strip())
            cur = ""
            continue
        elif ch in "[]{}":
            raise Unsupported("a nested flow collection")
        cur += ch
    if quote:
        raise Unsupported("an open quote")
    return out + [cur.strip()] if cur.strip() or out else []


def scalar(s):
    if s.startswith("'"):
        if len(s) < 2 or not s.endswith("'"):
            raise Unsupported("a multi-line quoted scalar")
        return Q(s[1:-1].replace("''", "'"))
    if s.startswith('"'):
        try:
            return Q(json.loads(s))
        except ValueError:
            raise Unsupported("a double-quoted scalar outside JSON") from None
    if s.startswith("["):
        if not s.endswith("]"):
            raise Unsupported("a multi-line flow list")
        return [scalar(x) for x in items(s[1:-1])]
    if s == "{}":
        return {}
    if s[:1] in "{|>&*!" or " #" in f" {s}":     # a comment behind a value would become a part of it
        raise Unsupported(f"unsupported YAML: {s[:20]}")
    return s


def load(text):
    """A base's text -> dicts, lists and strings (a quoted string is a `Q`). Raises `Unsupported`."""
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        body = raw.lstrip(" ")
        if not body or body.startswith("#"):
            continue
        if body.startswith("\t") or body.startswith("---") or body.startswith("..."):
            raise Unsupported("a tab indent or a document marker")
        lines.append([len(raw) - len(body), body.rstrip()])
    if not lines:
        return {}
    val, i = block(lines, 0, lines[0][0])
    if i != len(lines):
        raise Unsupported(f"stray line: {lines[i][1][:40]}")
    return val


def is_item(body):
    return body == "-" or body.startswith("- ")


def block(lines, i, ind):
    return (seq if is_item(lines[i][1]) else mapping)(lines, i, ind)


def mapping(lines, i, ind):
    out = {}
    while i < len(lines) and lines[i][0] == ind and not is_item(lines[i][1]):
        kv = split_key(lines[i][1])
        if kv is None:
            raise Unsupported(f"not a map entry: {lines[i][1][:40]}")
        k, rest = kv
        if k in out:
            raise Unsupported(f"a repeated key: {k}")
        i += 1
        if rest:
            out[k] = scalar(rest)
        elif i < len(lines) and (lines[i][0] > ind or lines[i][0] == ind and is_item(lines[i][1])):
            out[k], i = block(lines, i, lines[i][0])
        else:
            out[k] = None
    if i < len(lines) and lines[i][0] > ind:
        raise Unsupported(f"a bad indent: {lines[i][1][:40]}")
    return out, i


def seq(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] == ind and is_item(lines[i][1]):
        rest = lines[i][1][1:]
        body = rest.lstrip(" ")
        if not body:
            i += 1
            if i < len(lines) and lines[i][0] > ind:
                v, i = block(lines, i, lines[i][0])
            else:
                v = None
        elif is_item(body) or split_key(body) is not None:
            lines[i] = [ind + 1 + len(rest) - len(body), body]      # the item's own block starts after the dash
            v, i = block(lines, i, lines[i][0])
        else:
            v, i = scalar(body), i + 1
        out.append(v)
    if i < len(lines) and lines[i][0] > ind:
        raise Unsupported(f"a bad indent: {lines[i][1][:40]}")
    return out, i


def text(v):
    """A scalar as YAML: plain where it reads back the same, else single-quoted."""
    if v is None:
        return ""
    s = str(v)
    if re.search(r"[\x00-\x1f]", s):         # a line break: only double quotes hold it on one line
        return json.dumps(s, ensure_ascii=False)
    if s and not NOT_PLAIN.search(s) and not (isinstance(v, Q) and NOT_STRING.match(s)):
        return s
    return "'" + s.replace("'", "''") + "'"


def dump(v):
    return "".join(emit(v, 0))


def emit(v, ind):
    pad = " " * ind
    if isinstance(v, dict):
        for k, x in v.items():
            key = text(Q(k))
            if isinstance(x, (dict, list)) and x:
                yield f"{pad}{key}:\n"
                yield from emit(x, ind + 2)
            elif isinstance(x, (dict, list)):
                yield f"{pad}{key}: {'{}' if isinstance(x, dict) else '[]'}\n"
            else:
                yield f"{pad}{key}:{' ' + text(x) if x is not None else ''}\n"
    else:
        for x in v:
            if isinstance(x, (dict, list)) and x:
                first, *rest = emit(x, ind + 2)
                yield f"{pad}- {first[ind + 2:]}"
                yield from rest
            else:
                yield f"{pad}-{' ' + text(x) if not isinstance(x, (dict, list)) else (' {}' if isinstance(x, dict) else ' []')}\n"


def named(v):
    """A list of views (dicts with a unique `name`) -> {name: view}, else None."""
    if v is MISSING:
        return {}
    if not isinstance(v, list) or not all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in v):
        return None
    out = {x["name"]: x for x in v}
    return out if len(out) == len(v) else None


def flat(v):
    """A list of distinct strings: a view's columns (`order`) or a filter's terms."""
    return isinstance(v, list) and all(isinstance(x, str) for x in v) and len(set(v)) == len(v)


def merge_list(c, b, n):
    """Columns both sides changed: what either side added or dropped applies, in the order of the side that reordered
    the shared ones (theirs when neither or both did alike). None when both reordered them, differently: a conflict."""
    keep = set(b) & set(c) & set(n)
    oc, ob, on = ([x for x in v if x in keep] for v in (c, b, n))
    if oc != ob and on != ob and oc != on:
        return None
    lead, other = (n, c) if on != ob and oc == ob else (c, n)
    out = [x for x in lead if x in other or x not in b]          # drop what the other side dropped
    for i, x in enumerate(other):
        if x in b or x in out:
            continue
        before = next((y for y in reversed(other[:i]) if y in out), None)   # after its left neighbour on that side
        out.insert(out.index(before) + 1 if before is not None else 0, x)
    return out


def merge3(cur, base, new):
    """(the merged tree, [conflicting paths]): the owner's tree `cur` and the docs' `new`, from the build's last `base`."""
    clash = []
    return m3(cur, base, new, "", clash), clash


def m3(c, b, n, path, clash):
    if c == n:
        return c
    if c == b:
        return n
    if n == b:
        return c
    if all(isinstance(x, dict) or x is MISSING for x in (c, b, n)) and c is not MISSING and n is not MISSING:
        b = {} if b is MISSING else b
        out = {}
        for k in list(c) + [k for k in n if k not in c]:
            r = m3(c.get(k, MISSING), b.get(k, MISSING), n.get(k, MISSING), f"{path}.{k}", clash)
            if r is not MISSING:
                out[k] = r
        return out
    if all(flat(x) for x in (c, b, n)):
        out = merge_list(c, b, n)
        if out is not None:
            return out
    nc, nb, nn = named(c), named(b), named(n)
    if None not in (nc, nb, nn) and c is not MISSING and n is not MISSING:
        out = []
        for k in list(nc) + [k for k in nn if k not in nc]:
            r = m3(nc.get(k, MISSING), nb.get(k, MISSING), nn.get(k, MISSING), f"{path}[{k}]", clash)
            if r is not MISSING:
                out.append(r)
        return out
    clash.append(path or ".")
    return c
