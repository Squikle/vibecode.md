"""The overlap lens: text on text, clipped, off-screen and ellipsised text, on a drawn scene (its labels) and in the page
(text nodes' own boxes), at rest and on frames sampled along a move.

A run is `{"viewport": [w, h], "frames": [{"ms", "phase", "step", "canvas": [...], "dom": [...], "hidden": [[i, j]], "panels":
[[x, y, w, h]]}]}`; `hidden` are the pairs of `dom` that something solid keeps apart, as a menu over a list does.
A canvas item is `{"key", "text", "box": [x, y, w, h], "a", "block": [x, y, w, h] | null}` (its block on screen); a DOM
item `{"sel", "text", "box", "seen": box, "clip": box | null, "ell": bool}` (`seen`: what is left of it on the screen; `clip`: its
nearest clipping ancestor that does not scroll). `rolls`: the page itself scrolls, so a line at its lower edge is not lost.
`parts` is what `parts.mjs` saw of parts beside each other: {"over", "close", "last", "alone"}.
"""
import re

TOL = 0.5  # px: boxes that only touch, or overlap by rounding, do not clash
SEV = {"S1": 0, "S2": 1, "S3": 2}
WHERE = re.compile(r" -?\d+(,-?\d+){3}")


def hit(a: list, b: list, tol: float = TOL) -> bool:
    """The boxes overlap by more than `tol` on both axes."""
    return a[0] < b[0] + b[2] - tol and b[0] < a[0] + a[2] - tol and a[1] < b[1] + b[3] - tol and b[1] < a[1] + a[3] - tol


def inside(a: list, b: list, tol: float = 1.0) -> bool:
    """Box a lies in box b, up to `tol` px."""
    return a[0] >= b[0] - tol and a[1] >= b[1] - tol and a[0] + a[2] <= b[0] + b[2] + tol and a[1] + a[3] <= b[1] + b[3] + tol


def cut(a: list, clip: list) -> bool:
    """Text box a cut by its clipping box: across by more than 1 px, or down by more than 30% of its height (a text
    node's line box is taller than its glyphs, so a few px of it past a tight button is not a cut)."""
    across = max(0, clip[0] - a[0]) + max(0, a[0] + a[2] - clip[0] - clip[2])
    down = max(0, clip[1] - a[1]) + max(0, a[1] + a[3] - clip[1] - clip[3])
    return across > 1 or down > 0.3 * a[3]


def _r(b: list) -> str:
    return ",".join(f"{v:.0f}" for v in b)


def canvas(frame: dict, view: list) -> list[dict]:
    """The canvas labels of one frame: on each other, out of their block, cut by the view's edge, ellipsised."""
    out, screen = [], [0, 0, view[0], view[1]]
    items = [c for c in frame.get("canvas", []) if c["a"] > 0.1 and c["box"][2] > 0 and c["box"][3] > 0]
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if hit(a["box"], b["box"]):
                sev = "S1" if min(a["a"], b["a"]) > 0.5 else "S2"
                out.append({"sev": sev, "what": "text on text", "key": f"{a['key']} / {b['key']}",
                            "detail": f"'{a['text'][:24]}' {_r(a['box'])} on '{b['text'][:24]}' {_r(b['box'])}", "boxes": [a["box"], b["box"]]})
        blk = a.get("block")
        if blk and not inside(a["box"], blk):
            out.append({"sev": "S2", "what": "out of its block", "key": a["key"], "detail": f"{_r(a['box'])} in {_r(blk)}", "boxes": [a["box"], blk]})
        if blk and inside(blk, screen) and not inside(a["box"], screen):
            out.append({"sev": "S2", "what": "off-screen", "key": a["key"], "detail": _r(a["box"]), "boxes": [a["box"]]})
        if a["text"].endswith("…"):
            out.append({"sev": "S3", "what": "ellipsised", "key": a["key"], "detail": a["text"][:40], "boxes": [a["box"]]})
        if frame.get("phase") == "rest" and any(hit(a["box"], p) for p in frame.get("panels", [])):
            out.append({"sev": "S3", "what": "under a panel", "key": a["key"], "detail": _r(a["box"]), "boxes": [a["box"]]})
    return out


def dom(frame: dict, view: list) -> list[dict]:
    """The DOM's text boxes of one frame: on each other, cut by a box that does not scroll, cut by the view, ellipsised."""
    out, screen, hidden = [], [0, 0, view[0], view[1]], {tuple(pair) for pair in frame.get("hidden", [])}
    edge = [0, -1e9, view[0], 2e9] if frame.get("rolls") else screen
    items = [(i, d) for i, d in enumerate(frame.get("dom", [])) if d["box"][2] > 0 and d["box"][3] > 0]
    for at, (i, a) in enumerate(items):
        for j, b in items[at + 1:]:
            if hit(a.get("seen") or a["box"], b.get("seen") or b["box"], 1.0) and (i, j) not in hidden:
                out.append({"sev": "S1", "what": "text on text", "key": f"{a['sel']} / {b['sel']}",
                            "detail": f"'{a['text'][:24]}' {_r(a['box'])} on '{b['text'][:24]}' {_r(b['box'])}", "boxes": [a["box"], b["box"]]})
        if a.get("clip") and hit(a["box"], a["clip"], 0) and cut(a["box"], a["clip"]) and not a.get("ell"):
            out.append({"sev": "S2", "what": "clipped", "key": a["sel"], "detail": f"'{a['text'][:24]}' {_r(a['box'])} in {_r(a['clip'])}", "boxes": [a["box"], a["clip"]]})
        if hit(a["box"], screen, 0) and cut(a["box"], edge):
            out.append({"sev": "S2", "what": "off-screen", "key": a["sel"], "detail": f"'{a['text'][:24]}' {_r(a['box'])}", "boxes": [a["box"]]})
        if a.get("ell"):
            out.append({"sev": "S3", "what": "ellipsised", "key": a["sel"], "detail": a["text"][:40], "boxes": [a["box"]]})
    return out


def _named(x: dict) -> str:
    return f"{x['kind']} '{x['text'] or x['sel']}'"


def parts(frame: dict) -> list[dict]:
    """How the parts of the page sit beside each other, as `parts.mjs` saw them."""
    out, p = [], frame.get("parts") or {}
    for x in p.get("over", []):
        up, low = x["up"], x["low"]
        out.append({"sev": "S1", "what": f"{up['kind']} on {low['kind']}", "key": f"{up['sel']} / {low['sel']}", "boxes": x["boxes"],
                    "detail": f"{_named(up)} lies on {_named(low)} by {x['by'][0]}x{x['by'][1]}"})
    for x in p.get("close", []):
        out.append({"sev": "S2", "what": "stuck together", "key": f"{x['left']['sel']} | {x['right']['sel']}", "boxes": x["boxes"],
                    "detail": f"{_named(x['left'])} and {_named(x['right'])}: {x['gap']} px apart"})
    for x in p.get("last", []):
        out.append({"sev": "S2", "what": f"last line {x['how']}", "key": x["box"], "boxes": x["boxes"], "detail": f"'{x['text']}': {x['miss']} px more would show all"})
    for x in p.get("alone", []):
        out.append({"sev": "S2", "what": "button alone in its line", "key": x["sel"], "boxes": x["boxes"], "detail": f"'{x['text']}' under {', '.join(repr(a) for a in x['above'][:4])}"})
    return out


def analyse(run: dict) -> dict:
    """Both lenses over every frame; one finding per (what, key), with the frames it was on: worst first."""
    view, seen = run.get("viewport") or [1e9, 1e9], {}
    for n, f in enumerate(run["frames"]):
        for x in canvas(f, view) + [dict(d, lens="dom") for d in dom(f, view) + parts(f)]:
            k = (x["what"], x["key"])
            e = seen.setdefault(k, dict(x, n=0, frames=[], phases=[], steps=[], places=[]))
            e["n"] += 1
            e["frames"] = (e["frames"] + [n])[:6]
            if (place := WHERE.sub("", x["detail"])) not in e["places"]:  # the same words elsewhere on the screen are one place
                e["places"].append(place)
            if f.get("phase") not in e["phases"]:
                e["phases"].append(f.get("phase"))
            if f.get("step") and f["step"] not in e["steps"]:
                e["steps"].append(f["step"])
    return {"lens": "overlap", "frames": len(run["frames"]), "findings": sorted(seen.values(), key=lambda x: (SEV[x["sev"]], -x["n"]))}
