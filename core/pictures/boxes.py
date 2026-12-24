"""The jitter lens for an ordinary page: which boxes jumped, went there and back, blinked or moved at rest.

A run (one way's entry of `boxes.raw.json`) is `{"viewport", "gpu", "steps": [{"label", "frames": [...]}]}`. A frame holds only
what changed: `{"ms", "set": [row, ...], "gone": [key, ...]}`, a mark `{"ms", "mark": kind, "at": key}` begins a phase. A row is
`[key, name, sign, x, y, w, h, alpha, parent's key, moving]`: x and y do not count scrolling, `moving` is 1 inside an animation
that ends, 2 inside one that does not, 0.5 inside one that does not and only changes how it looks. A page that builds a list anew
gives its boxes new keys: `sign` finds them again.
"""
from collections import defaultdict

from . import jitter

KEY, NAME, SIGN, X, Y, W, H, ALPHA, PARENT, MOVING = range(10)
JUMP = 1.0  # px in one frame, by a box that nothing animates: one px of a neighbour is seen
BIG = 8.0  # px: from here going there and back is a bad one
AGAIN = 12  # frames: a box that is gone for at most these and comes back has blinked
BLINK = 0.5  # of its alpha
AREA = 400  # square px: a smaller thing may appear at once
STILL = ("rest", "hover", "load", "scroll")  # here nothing but the thing itself may change


def phases(frames):
    """The frames at their marks, each phase with the boxes that stood there as it began: `{"kind", "at", "start", "frames"}`,
    a frame as `(ms, {key: row}, {keys that went})`. A box built anew keeps the key it had."""
    state, same, away, out, n = {}, {}, {}, [{"kind": "move", "at": 0, "start": {}, "frames": []}], 0
    for f in frames:
        if "mark" in f:
            out.append({"kind": f["mark"], "at": same.get(f.get("at"), f.get("at")), "start": dict(state), "frames": []})
            continue
        n += 1
        went = {key: state.pop(key) for key in (same.get(k, k) for k in f["gone"]) if key in state}
        for key, row in went.items():
            away.setdefault(row[PARENT], []).append((n, key, row[SIGN]))
        rows, new = {}, defaultdict(list)
        for row in f["set"]:
            if row[KEY] not in same:
                new[row[PARENT]].append(row)
        for row in f["set"]:  # parents come before their children
            for one in new.pop(row[PARENT], []):
                same[one[KEY]] = one[KEY]
                new[None].append(one)
            if new[None]:
                _again(new.pop(None), away.get(same.get(row[PARENT], row[PARENT]), []), n, same)
            row = [same[row[KEY]], *row[1:PARENT], same.get(row[PARENT], row[PARENT]), row[MOVING]]
            state[row[KEY]] = rows[row[KEY]] = row
        out[-1]["frames"].append((f["ms"], rows, set(went) - set(rows)))
    for p in out:
        if not p["start"] and p["frames"]:  # the first frame says what is there: no box came with it
            p["start"], p["frames"][0] = dict(p["frames"][0][1]), (p["frames"][0][0], {}, set())
    return [p for p in out if len(p["frames"]) > 1]


def _again(new, away, n, same):
    """New children of a box take the keys of those that went, by their sign, where at least half of them are the same: then the
    list was built anew. Fewer, and it is another list, in which a like entry elsewhere has not moved."""
    pairs, left = [], [x for x in away if n - x[0] <= AGAIN]
    for row in new:
        if back := next((x for x in left if x[2] == row[SIGN]), None):
            left.remove(back)
            pairs.append((row, back))
    if 2 * len(pairs) >= max(len(new), len(pairs) + len(left)):
        for row, back in pairs:
            same[row[KEY]] = back[1]
            away.remove(back)


def _edges(a, b, axis):
    """How far the start, the middle and the end of a box moved from row a to row b."""
    step, grew = b[(X, Y)[axis]] - a[(X, Y)[axis]], b[(W, H)[axis]] - a[(W, H)[axis]]
    return step, step + grew / 2, step + grew


def _moves(a, b):
    """How far a box moved in one frame, by the edge or middle it kept best: one that grows in place has not moved."""
    return [min(_edges(a, b, axis), key=abs) for axis in (0, 1)]


def _tracks(phase):
    """`{key: [(frame, row before, row), ...]}`, only where it changed."""
    now, out = dict(phase["start"]), defaultdict(list)
    for i, (_, rows, _) in enumerate(phase["frames"]):
        for key, row in rows.items():
            out[key].append((i, now.get(key), row))
            now[key] = row
    return out


def _late(phase, mid):
    ms = [f[0] for f in phase["frames"]]
    return {i for i in range(1, len(ms)) if ms[i] - ms[i - 1] > max(jitter.GAP_MS, 2.5 * mid)}


def jumps(phase, tracks, mid):
    """Boxes that stood there and stand elsewhere one frame later, with no steps before and after that lead there. What moves
    together is one finding, named by its first box; a box that only went along with its parent is not counted. After a press
    things may move, but not the pressed one from under the mouse, and one that got another size as well has another look now."""
    late, moved = _late(phase, mid), {}
    for key, track in tracks.items():
        steps = {i: _moves(a, b) for i, a, b in track if a}
        for i, a, b in track:
            if not a or b[MOVING] == 2 or min(a[ALPHA], b[ALPHA]) < 0.1:
                continue
            for axis in (0, 1):
                s, near = abs(steps[i][axis]), max(abs(steps.get(j, (0, 0))[axis]) for j in (i - 1, i + 1))
                least = jitter.POP_JUMP if max(a[MOVING], b[MOVING]) >= 1 else JUMP
                if s > least and s > 4 * max(near, jitter.EPS / 2):
                    moved[i, axis, key] = (steps[i][axis], a, b, b[MOVING] >= 1 and i in late)
    groups = defaultdict(list)
    for (i, axis, key), (step, a, b, unsure) in moved.items():
        up = moved.get((i, axis, b[PARENT]))
        if not (up and abs(up[0] - step) < 1):
            groups[i, axis, round(step)].append((a, b, step, unsure))
    out = []
    for (i, axis, _), found in groups.items():
        keys = {(f[1][KEY], axis) for f in found}
        held = moved.get((i, axis, phase["at"]))
        under = bool(held) and abs(held[0] - found[0][2]) < 1
        if phase["kind"] == "press" and not under:
            found = [f for f in found if max(abs(f[0][W] - f[1][W]), abs(f[0][H] - f[1][H])) <= JUMP]
            if not found:
                continue
        a, b, step, unsure = found[0]
        size, what = abs(step), f"jump {'xy'[axis]}" + (" over a frame gap" if unsure else "")
        sev = "S3" if unsure else "S1" if phase["kind"] in STILL or under else "S2"
        out.append({"sev": sev, "what": what, "keys": set() if unsure else keys, "key": b[NAME], "sign": b[SIGN], "n": len(found), "worst": round(size, 1), "unit": "px",
                    "detail": f"{_place(a)} to {_place(b)}" + (f", {len(found)} boxes at once" if len(found) > 1 else "") + (", the thing under the mouse" if under else ""),
                    "boxes": [r[X:ALPHA] for f in found[:6] for r in (f[0], f[1])]})
    return out


def _place(row):
    return ",".join(f"{v:g}" for v in row[X:ALPHA])


def _back(steps):
    """The longest way back after a way there."""
    way, back = 0.0, 0.0
    for step in steps:
        if abs(step) > jitter.EPS:
            turned = way and (step > 0) != (way > 0)
            back, way = max(back, min(abs(way), abs(step))) if turned else back, step if turned else way + step
    return back


def turns(phase, tracks, leapt=()):
    """A box that goes one way and then back within one phase, by more than `JUMP` both times: its start, its middle and its end.
    One of them stands still, or goes one way only, in a box that merely grows. What has `leapt` there was told already."""
    out, seen = [], set(leapt)
    for key, track in tracks.items():
        for axis in (0, 1):
            back = min(map(_back, zip(*(_edges(a, b, axis) for _, a, b in track if a and b[MOVING] != 2))), default=0)
            row = track[-1][2]
            if back > JUMP and not {(key, axis), (row[PARENT], axis)} & seen:
                out.append({"sev": "S2" if back < BIG else "S1", "what": f"there and back {'xy'[axis]}", "key": row[NAME], "sign": row[SIGN], "n": 1,
                            "worst": round(back, 1), "unit": "px", "detail": f"at {_place(row)}", "boxes": [row[X:ALPHA]]})
            if back > JUMP:
                seen.add((key, axis))
    return out


def blinks(phase, tracks):
    """A box that was seen, was not, and is again: faded and back, or taken out and built anew. Its children go with it. One
    that comes back with another text is another thing in the same place."""
    out, seen = [], set()
    went = defaultdict(list)
    for i, (_, _, gone) in enumerate(phase["frames"]):
        for key in gone:
            went[key].append(i)
    for key, track in tracks.items():
        first = phase["start"].get(key)
        if not first or first[ALPHA] < BLINK:
            continue
        low, dark = first[ALPHA], 0.0
        back = next((i for i, _, _ in track if any(g < i for g in went[key])), None)
        if back is not None:
            dark = first[ALPHA]
        for _, _, row in track:
            low = min(low, row[ALPHA])
            dark = max(dark, min(first[ALPHA], row[ALPHA]) - low)
        row = track[-1][2]
        if dark >= BLINK and row[MOVING] not in (0.5, 2) and row[SIGN] == first[SIGN]:
            seen.add(key)
            if row[PARENT] not in seen and row[W] * row[H] >= AREA:
                out.append({"sev": "S1", "what": "blink", "key": row[NAME], "sign": row[SIGN], "n": 1, "worst": round(dark, 2), "unit": "alpha",
                            "detail": f"at {_place(row)}", "boxes": [row[X:ALPHA]]})
    return out


def sizes(phase, tracks, mid):
    """On a mere touch: a box that grew or shrank in one frame."""
    out, late = [], _late(phase, mid)
    for track in tracks.values():
        for i, a, b in track:
            if not a or b[MOVING] >= 1 or i in late:
                continue
            grew = max(abs(b[W] - a[W]), abs(b[H] - a[H]))
            if grew > JUMP:
                out.append({"sev": "S2", "what": "size pop", "key": b[NAME], "sign": b[SIGN], "n": 1, "worst": round(grew, 1), "unit": "px",
                            "detail": f"{_place(a)} to {_place(b)}", "boxes": [a[X:ALPHA], b[X:ALPHA]]})
                break
    return out[:3]


def sudden(phase, tracks):
    """Something new and big that stands there at once, with no way in. The outermost new box speaks for all in it; what takes
    the place of something that went, as another page of a list does, is let be."""
    new = {key: track[0] for key, track in tracks.items() if key not in phase["start"] and track[0][1] is None}
    out, swapped = [], {(i, phase["start"][key][PARENT]) for i, f in enumerate(phase["frames"]) for key in f[2] if key in phase["start"]}
    for i, _, row in new.values():
        if row[PARENT] not in new and (i, row[PARENT]) not in swapped and row[MOVING] < 1 and row[ALPHA] > 0.5 and row[W] * row[H] >= AREA:
            out.append({"sev": "S3", "what": "appears at once", "key": row[NAME], "sign": row[SIGN], "n": 1, "worst": round(row[W] * row[H]), "unit": "px2",
                        "detail": f"at {_place(row)}", "boxes": [row[X:ALPHA]]})
    return sorted(out, key=lambda f: -f["worst"])[:3]


def shimmer(phase, tracks):
    """At rest nothing moves but what turns for ever."""
    out = []
    for key, track in tracks.items():
        rows = [r for r in (phase["start"].get(key), *(t[2] for t in track)) if r]
        if any(r[MOVING] == 2 for r in rows):
            continue
        span = max(max(r[at] for r in rows) - min(r[at] for r in rows) for at in (X, Y, W, H))
        if span > jitter.SHIMMER:
            out.append({"sev": "S1" if span > 1 else "S2", "what": "drift at rest" if span > 1 else "shimmer at rest", "key": rows[-1][NAME],
                        "sign": rows[-1][SIGN], "n": len(track), "worst": round(span, 2), "unit": "px", "detail": f"at {_place(rows[-1])}", "boxes": [rows[-1][X:ALPHA]]})
    return out


def analyse(run):
    """All of it over one way. The same thing at several steps is one finding that names them."""
    found, boxes, count = {}, set(), 0
    for number, step in enumerate(run["steps"]):
        frames = [f for f in step["frames"] if "mark" not in f]
        count += len(frames)
        mid = jitter._median(frames) if len(frames) > 1 else 16.7
        for phase in phases(step["frames"]):
            tracks, kind = _tracks(phase), phase["kind"]
            boxes |= set(phase["start"]) | set(tracks)
            if kind == "rest":
                got = shimmer(phase, tracks)
            elif kind == "scroll":  # lists fill and heads stay behind on purpose; sideways nothing goes
                got = [f for f in jumps(phase, tracks, mid) if f["what"].startswith("jump x")]
            else:
                got = jumps(phase, tracks, mid)
                got += turns(phase, tracks, set().union(*(f["keys"] for f in got))) + blinks(phase, tracks)
                got += sizes(phase, tracks, mid) if kind == "hover" and not got else []  # else it only went along
                got += sudden(phase, tracks) if kind == "press" else []
            if run.get("gpu"):
                got += [dict(g, detail="", sign="", boxes=[]) for g in jitter.gaps({"frames": [{"ms": f[0]} for f in phase["frames"]], "median": mid})]
            for f in got:
                f.pop("frames", None), f.pop("keys", None)
                old = found.setdefault((f["what"], f["key"], f["sign"] if kind != "press" else f["key"]), dict(f, step=number, steps=[], times=0))
                old["times"] += 1
                if jitter.SEV[f["sev"]] < jitter.SEV[old["sev"]] or f["sev"] == old["sev"] and f["worst"] > old["worst"]:
                    old.update(f, step=number)
                if step["label"] not in old["steps"]:
                    old["steps"].append(step["label"])
    out = sorted(found.values(), key=lambda f: (jitter.SEV[f["sev"]], -f["times"] * f["worst"]))
    return {"lens": "jitter", "frames": count, "items": len(boxes), "findings": out}
