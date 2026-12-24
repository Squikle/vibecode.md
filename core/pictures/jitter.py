"""The jitter lens for a drawn scene (a canvas): reads frames sampled each animation frame and flags wobble, shimmer at rest,
pops, z-order flicker and frame gaps. An ordinary page has its own: `boxes.py`.

A run (one way's entry of `jitter.raw.json`) is `{"viewport": [w, h], "gpu", "frames": [...]}`. A frame is
`{"ms", "cam": [cx, cy, zoom], "d": [[key, text, x, y, w, h, alpha, ox, oy, z], ...]}`, `z` the draw order. Keys are
`<node>|block`, `<node>|label`, `<node>|crumb|<i>`. A mark `{"ms", "mark": "move" | "rest", "turns": n}` starts a phase;
`turns` is how often the camera's zoom may turn in that move (a fly goes out and in: 1).
"""
from statistics import median

EPS = 0.5          # px: a step smaller than this is no move (sub-pixel rounding)
SHIMMER = 0.05     # px: what still moves at rest beyond this shimmers; beyond 1 px it drifts
POP_ALPHA = 0.34   # one frame's alpha step beyond this is a pop (a 100 ms fade at 60 Hz steps ~0.17)
POP_SIZE = 3.0     # px, and 4 times its neighbours' steps: one frame's size jump
POP_JUMP = 8.0     # px, and 4 times its neighbours' steps: a label leaping within its block in one frame
MIN_SEEN = 12      # px: smaller boxes appear by the minimum draw size, not a pop
GAP_MS = 34        # a frame gap beyond this and 2.5 times the median is a dropped frame
FIELDS = {"x": 2, "y": 3, "w": 4, "h": 5}


def phases(frames: list[dict]) -> list[dict]:
    """The frames cut at their marks: `[{"kind", "turns", "frames": [...]}]`; frames before any mark are a move."""
    out = [{"kind": "move", "turns": 0, "frames": []}]
    for f in frames:
        if "mark" in f:
            out.append({"kind": f["mark"], "turns": f.get("turns", 0), "frames": []})
        elif "d" in f:
            out[-1]["frames"].append(f)
    return [p for p in out if p["frames"]]


def _turns(values: list[float], eps: float) -> list[int]:
    """Indices i where the step into i and the step out of i go opposite ways, both beyond eps."""
    return [i for i in range(1, len(values) - 1)
            if abs(values[i] - values[i - 1]) > eps and abs(values[i + 1] - values[i]) > eps
            and (values[i] - values[i - 1]) * (values[i + 1] - values[i]) < 0]


def _rows(frames: list[dict]) -> list[dict[str, list]]:
    return [{r[0]: r for r in f["d"]} for f in frames]


def _world(frames: list[dict], view, at: int, run: list[tuple[int, float]]) -> list[float]:
    """A run of one box field as the world sees it (the camera taken out),
    summed up in screen px of each frame, so a step is how far the box moved on its own on that frame."""
    half = view[at % 2] / 2 if at in (2, 3) else 0.0
    k = 0 if at in (2, 4) else 1
    out, acc, prev = [], 0.0, None
    for i, v in run:
        cam = frames[i]["cam"]
        w = (v - half) / cam[2] + (cam[k] if at in (2, 3) else 0.0)
        if prev is not None:
            acc += (w - prev) * cam[2]
        out.append(acc)
        prev = w
    return out


def wobble(phase: dict, view=(1e9, 1e9)) -> list[dict]:
    """A move's camera turning more than its `turns`, and boxes that turn back in the world (the camera taken out; a
    size only when it turns on the screen too, as a label keeps its screen size). Sampling never makes a turn, so slow
    frames do not fake one."""
    frames, rows, out = phase["frames"], _rows(phase["frames"]), []
    zooms = [f["cam"][2] for f in frames]
    cam = _turns(zooms, 1e-4 * max(zooms or [1]))
    if len(cam) > phase["turns"]:
        out.append({"sev": "S1", "what": "camera wobble", "key": "camera", "n": len(cam) - phase["turns"],
                    "worst": len(cam), "unit": "turns", "frames": cam[:6]})
    keys = {k for r in rows for k in r}
    for key in sorted(keys):
        for name, at in FIELDS.items():
            runs, cur = [], []
            for i, r in enumerate(rows):
                if key in r:
                    cur.append((i, r[key][at]))
                elif cur:
                    runs.append(cur)
                    cur = []
            runs.append(cur)
            hits = []
            owner = key.split("|", 1)[0] + "|block"
            for run in runs:
                vals = _world(frames, view, at, run)
                turns = _turns(vals, EPS)
                if at in (2, 3) and owner != key and all(owner in rows[i] for i, _ in run):
                    # a label or crumb rides its block: measured against the block by the anchor it keeps best (its
                    # edge or its centre, whichever moves less in all), so a centred label of a fixed size is no wobble
                    s = at + 2
                    edge = [v - rows[i][owner][at] for i, v in run]
                    mid = [v + rows[i][key][s] / 2 - rows[i][owner][at] - rows[i][owner][s] / 2 for i, v in run]
                    vals = min(edge, mid, key=lambda xs: sum(abs(b - a) for a, b in zip(xs, xs[1:])))
                    turns = _turns(vals, EPS)
                if at in (4, 5):   # a size: only where it turns on the screen as well
                    screen = set(_turns([v for _, v in run], EPS))
                    turns = [j for j in turns if j in screen]
                for j in turns:
                    hits.append((run[j][0], min(abs(vals[j] - vals[j - 1]), abs(vals[j + 1] - vals[j]))))
            if hits:
                worst = max(h for _, h in hits)
                out.append({"sev": "S1" if worst >= 2 else "S2", "what": f"wobble {name}", "key": key, "n": len(hits),
                            "worst": round(worst, 2), "unit": "px", "frames": [i for i, _ in hits][:6]})
    return out


def shimmer(phase: dict) -> list[dict]:
    """At rest, with the camera still: any box that still moves (sub-pixel: shimmer; beyond 1 px: drift) or fades."""
    frames, out = phase["frames"], []
    if len(frames) < 3 or any(f["cam"] != frames[0]["cam"] for f in frames):
        return out
    rows = _rows(frames)
    for key in sorted({k for r in rows for k in r}):
        seen = [r[key] for r in rows if key in r]
        if len(seen) < 3:
            continue
        span = max(max(s[at] for s in seen) - min(s[at] for s in seen) for at in FIELDS.values())
        fade = max(s[6] for s in seen) - min(s[6] for s in seen)
        if span > SHIMMER:
            out.append({"sev": "S1" if span > 1 else "S2", "what": "drift at rest" if span > 1 else "shimmer at rest",
                        "key": key, "n": len(seen), "worst": round(span, 3), "unit": "px"})
        elif fade > 0.02:
            out.append({"sev": "S3", "what": "alpha shimmer at rest", "key": key, "n": len(seen),
                        "worst": round(fade, 3), "unit": "alpha"})
    return out


def _inside(r: list, view: tuple[float, float]) -> bool:
    return r[2] >= 0 and r[3] >= 0 and r[2] + r[4] <= view[0] and r[3] + r[5] <= view[1]


def pops(phase: dict, view: tuple[float, float]) -> list[dict]:
    """One frame's jump: alpha beyond `POP_ALPHA`, size beyond `POP_SIZE` px and 4 times its neighbours' steps, or a
    box that appears or goes at more than half alpha inside the view."""
    frames = phase["frames"]
    rows, found, late = _rows(frames), {}, _late(frames, phase.get("median"))

    def hit(key, what, i, v, unit):
        if i in late:   # a step over a dropped frame may be a quick fade: unsure, not a pop
            what += " over a frame gap"
        e = found.setdefault((key, what), {"n": 0, "worst": 0.0, "frames": [], "unit": unit})
        e["n"] += 1
        e["worst"] = max(e["worst"], v)
        e["frames"] = (e["frames"] + [i])[:6]

    def step(i, key, at):
        """How far a size moved on frame i beyond the camera: a block scales with the zoom, a label keeps its size."""
        a, b, ratio = rows[i - 1][key][at], rows[i][key][at], frames[i]["cam"][2] / frames[i - 1]["cam"][2]
        return min(abs(b - a * ratio), abs(b - a))

    def moved(i, key, at):
        """How far a label or crumb moved against its block on frame i, by the anchor it kept best (edge or centre)."""
        o = key.split("|", 1)[0] + "|block"
        if o == key or not all(key in rows[j] and o in rows[j] for j in (i - 1, i)):
            return None
        rel = [(rows[j][key][at] - rows[j][o][at], rows[j][key][at] + rows[j][key][at + 2] / 2 - rows[j][o][at]
                - rows[j][o][at + 2] / 2) for j in (i - 1, i)]
        return min(abs(rel[1][0] - rel[0][0]), abs(rel[1][1] - rel[0][1]))

    for i in range(1, len(rows)):
        prev, now = rows[i - 1], rows[i]
        for key, r in now.items():
            p = prev.get(key)
            if p is None:
                if i > 1 and r[6] > 0.5 and r[4] >= MIN_SEEN and r[5] >= 8 and _inside(r, view):
                    hit(key, "pop in", i, r[6], "alpha")
                continue
            if abs(r[6] - p[6]) > POP_ALPHA:
                hit(key, "alpha pop", i, abs(r[6] - p[6]), "alpha")
            for at in (4, 5):
                s = step(i, key, at)
                around = [step(j, key, at) for j in (i - 1, i + 1) if 1 <= j < len(rows) and key in rows[j] and key in rows[j - 1]]
                if s > POP_SIZE and around and s > 4 * max(max(around), EPS):
                    hit(key, "size pop", i, s, "px")
            for at in (2, 3):   # a label that leaps to another place in its block in one frame (a layout switch untweened)
                s = moved(i, key, at)
                around = [m for m in (moved(j, key, at) for j in (i - 1, i + 1) if 1 <= j < len(rows)) if m is not None]
                if s is not None and s > POP_JUMP and s > 4 * max(around + [EPS]):
                    hit(key, "label jump", i, s, "px")
        for key, p in prev.items():
            if key not in now and i < len(rows) - 1 and p[6] > 0.5 and p[4] >= MIN_SEEN and p[5] >= 8 and _inside(p, view):
                hit(key, "pop out", i, p[6], "alpha")
    return [{"sev": "S3" if "gap" in what else "S1" if what in ("size pop", "pop in", "label jump") else "S2", "what": what, "key": key, "n": e["n"],
             "worst": round(e["worst"], 3), "unit": e["unit"], "frames": e["frames"]} for (key, what), e in sorted(found.items())]


def _hit(a: list, b: list) -> bool:
    return a[2] < b[2] + b[4] - EPS and b[2] < a[2] + a[4] - EPS and a[3] < b[3] + b[5] - EPS and b[3] < a[3] + a[5] - EPS


def flicker(frames: list[dict], cap: int = 400) -> list[dict]:
    """Two overlapping boxes of one kind whose draw order swaps twice or more."""
    seq: dict[tuple[str, str], list[int]] = {}
    for f in frames:
        rows = [r for r in f["d"][:cap] if r[6] > 0.05]
        for kind in ("|block", "|label"):
            same = sorted((r for r in rows if r[0].endswith(kind)), key=lambda r: r[0])
            for i, a in enumerate(same):
                for b in same[i + 1:]:
                    if _hit(a, b):
                        s = seq.setdefault((a[0], b[0]), [])
                        sign = 1 if a[9] > b[9] else -1
                        if not s or s[-1] != sign:
                            s.append(sign)
    return [{"sev": "S1", "what": "z flicker", "key": f"{a} / {b}", "n": len(s) - 1, "worst": len(s) - 1, "unit": "swaps"}
            for (a, b), s in sorted(seq.items()) if len(s) >= 3]


def gaps(phase: dict) -> list[dict]:
    """Frames that came late: beyond `GAP_MS` and 2.5 times the move's median frame."""
    frames = phase["frames"]
    late = _late(frames, phase.get("median"))
    if len(frames) < 5 or not late:
        return []
    mid = phase.get("median") or _median(frames)
    return [{"sev": "S3", "what": "frame gaps", "key": "frames", "n": len(late), "worst": round(max(late.values()), 1),
             "unit": "ms", "median": round(mid, 1), "frames": sorted(late)[:6]}]


def _median(frames: list[dict]) -> float:
    ms = [f["ms"] for f in frames]
    return median([b - a for a, b in zip(ms, ms[1:])] or [16.7])


def _late(frames: list[dict], mid: float | None = None) -> dict[int, float]:
    """The frames that came late, `{index: ms since the one before}`: beyond `GAP_MS` and 2.5 times the run's median
    frame (the whole run's, rest included, so a move that drops every frame still shows)."""
    mid = mid or _median(frames)
    return {i: frames[i]["ms"] - frames[i - 1]["ms"] for i in range(1, len(frames))
            if frames[i]["ms"] - frames[i - 1]["ms"] > max(GAP_MS, 2.5 * mid)}


SEV = {"S1": 0, "S2": 1, "S3": 2}
MANY = 12  # beyond this many boxes with one finding, it is one finding of the whole view (a stepped zoom moves all)


def collapse(found: list[dict]) -> list[dict]:
    """Findings of one kind on more than `MANY` keys: the worst 3 as they are and one line for all of them."""
    out = []
    for what in dict.fromkeys(f["what"] for f in found):
        same = sorted((f for f in found if f["what"] == what), key=lambda f: -f["n"] * f["worst"])
        if len(same) <= MANY:
            out += same
            continue
        out += same[:3]
        out.append({"sev": same[0]["sev"], "what": f"{what} (all)", "key": f"{len(same)} keys", "n": sum(f["n"] for f in same),
                    "worst": max(f["worst"] for f in same), "unit": same[0]["unit"]})
    return out


def analyse(run: dict) -> dict:
    """Every lens over a run `{"viewport": [w, h], "frames": [...]}`: the findings, worst first."""
    view = tuple(run.get("viewport") or (1e9, 1e9))
    found, mid = [], _median([f for f in run["frames"] if "d" in f])
    for p in phases(run["frames"]):
        p["median"] = mid
        if p["kind"] == "rest":
            found += shimmer(p)
        else:
            found += wobble(p, view) + pops(p, view) + gaps(p)
    found = collapse(found + flicker([f for f in run["frames"] if "d" in f]))
    found.sort(key=lambda f: (SEV[f["sev"]], -f["n"] * f["worst"]))
    data = [f for f in run["frames"] if "d" in f]
    return {"lens": "jitter", "frames": len(data), "items": len({r[0] for f in data for r in f["d"]}), "findings": found}
