"""The lenses on made-up frames: each finds the fault put there and passes the clean case, and with its number or its check
taken away it misses the fault, so its row can fail."""
import unittest
from unittest import mock

from pictures import boxes, contrast, jitter, motion, overlap

VIEW = [1600, 1000]


# ---- a drawn scene

def zoom_path(n=30, label_x=None, block_w=None, label_a=None, ms=16.7):
    """A smooth wheel zoom: the camera's zoom 1 to 2 eased, a block that scales with it and a label of a fixed size that rides
    it. `label_x` and `block_w` add screen px per frame; `label_a` sets alpha."""
    frames = [{"ms": 0, "mark": "move", "turns": 0}]
    for i in range(n):
        t = i / (n - 1)
        z = 1 + (1 - (1 - t) ** 2)
        bx, bw = (300 - 500) * z + VIEW[0] / 2, 200 * z
        lx = bx + 8 * z + (label_x[i] if label_x else 0)
        w, a = bw + (block_w[i] if block_w else 0), label_a[i] if label_a else 1.0
        frames.append({"ms": round(i * ms, 1), "cam": [500.0, 300.0, z], "d": [
            ["b1|block", "", bx, 300.0, w, 120.0, 1.0, bx, 300.0, 1],
            ["b1|label", "Dispatch", lx, 304.0, 60.0, 14.0, a, lx, 304.0, 100001]]})
    return {"viewport": VIEW, "frames": frames}


def at_rest(xs):
    frames = [{"ms": 0, "mark": "rest"}]
    frames += [{"ms": i * 16.7, "cam": [0.0, 0.0, 1.0], "d": [["n|label", "Name", x, 10.0, 40.0, 12.0, 1.0, x, 10.0, 1]]} for i, x in enumerate(xs)]
    return {"viewport": VIEW, "frames": frames}


def fly():
    """Out and back in: the boxes turn on the screen, but nothing wobbles."""
    frames = [{"ms": 0, "mark": "move", "turns": 1}]
    for i in range(40):
        t = i / 39
        z, cx = 1 - 0.5 * (1 - abs(2 * t - 1)), 500 + 600 * t
        x = (300 - cx) * z + VIEW[0] / 2
        frames.append({"ms": i * 16.7, "cam": [cx, 300.0, z], "d": [["b|block", "", x, 200.0, 200 * z, 100 * z, 1.0, x, 200.0, 1]]})
    return {"viewport": VIEW, "frames": frames}


def centred_label(bounce=0.0, leaps=False):
    """A label of a fixed size centred in a block that scales, slow frames; `bounce` px up and back on frames 9 and 15; one that
    `leaps` sits at the block's top left from frame 12 on."""
    frames = [{"ms": 0, "mark": "move", "turns": 0}]
    for i in range(24):
        z = 0.66 + 0.065 * i + (0.035 if i % 2 else 0)
        bx, by, bw, bh = (300 - 500) * z + VIEW[0] / 2, (200 - 300) * z + VIEW[1] / 2, 300 * z, 180 * z
        x, y = bx + (bw - 142) / 2, by + (bh - 53) / 2 - (bounce if i in (9, 15) else 0)
        if leaps and i >= 12:
            x, y = bx + 12, by + 6
        frames.append({"ms": i * 130.0, "cam": [500.0, 300.0, z], "d": [
            ["a|block", "", bx, by, bw, bh, 1.0, bx, by, 1], ["a|label", "Other code", x, y, 142.0, 53.0, 1.0, x, y, 100001]]})
    return {"viewport": VIEW, "frames": frames}


def changed(run, how):
    how(run["frames"])
    return run


def _camera_back(frames):
    frames[15]["cam"][2] -= 0.2


def _label_late(frames):
    for f in frames[1:15]:
        f["d"] = f["d"][:1]


def _long_gap(frames):
    for f in frames[17:]:
        f["ms"] += 150


def _order_swaps(frames):
    for i, f in enumerate(frames[1:]):
        f["d"].append(["b2|block", "", f["d"][0][2] + 5, 310.0, 100.0, 50.0, 1.0, 0, 0, 0 if i % 4 < 2 else 5])


BACK = [6.0 if i == 12 else 0.0 for i in range(30)]
SCENE = (  # the run, what is found with its box, the number that finds it
    ("a smooth zoom", zoom_path, None, None),
    ("a fly out and in", fly, None, None),
    ("a centred label", centred_label, None, None),
    ("a still label", lambda: at_rest([10.0] * 8), None, None),
    ("a label goes 6 px out and back", lambda: zoom_path(label_x=BACK), ("wobble x", "b1|label"), ("EPS", 1e9)),
    ("a label bounces in its block", lambda: centred_label(bounce=6), ("wobble y", "a|label"), ("EPS", 1e9)),
    ("a label leaps", lambda: centred_label(leaps=True), ("label jump", "a|label"), ("POP_JUMP", 1e9)),
    ("the camera turns back", lambda: changed(zoom_path(), _camera_back), ("camera wobble", "camera"), ("_turns", lambda *_: [])),
    ("a block grows at once", lambda: zoom_path(block_w=[0.0] * 14 + [30.0] * 16), ("size pop", "b1|block"), ("POP_SIZE", 1e9)),
    ("a label is there at once", lambda: zoom_path(label_a=[0.2] * 14 + [1.0] * 16), ("alpha pop", "b1|label"), ("POP_ALPHA", 9.0)),
    ("the same over a dropped frame", lambda: changed(zoom_path(label_a=[1.0] * 16 + [0.2] * 14), _long_gap), ("alpha pop over a frame gap", "b1|label"), ("POP_ALPHA", 9.0)),
    ("a label comes from nowhere", lambda: changed(zoom_path(), _label_late), ("pop in", "b1|label"), ("MIN_SEEN", 1e9)),
    ("it shimmers", lambda: at_rest([10.0, 10.3, 10.0, 10.3, 10.0]), ("shimmer at rest", "n|label"), ("SHIMMER", 1e9)),
    ("it drifts", lambda: at_rest([10.0, 11.0, 12.0, 13.0]), ("drift at rest", "n|label"), ("SHIMMER", 1e9)),
    ("two blocks swap their order", lambda: changed(zoom_path(), _order_swaps), ("z flicker", "b1|block / b2|block"), ("_hit", lambda *_: False)),
    ("a frame is dropped", lambda: changed(zoom_path(), _long_gap), ("frame gaps", "frames"), ("GAP_MS", 1e9)))


# ---- an ordinary page

def page(kind, *changes, start=(), n=30, at=0):
    """A list of three rows under a button, sampled `n` frames long; `changes`: {frame: (rows set, keys gone)}."""
    first = [[1, "body", "body", 0, 0, 900, 600, 1, 0, 0], [2, "button.a", "button.a Go", 8, 8, 100, 32, 1, 1, 0], [3, "div.list", "div.list", 8, 48, 300, 72, 1, 1, 0],
             *([10 + i, "div.row", f"div.row {i}", 8, 48 + 24 * i, 300, 24, 1, 3, 0] for i in range(3)), *start]
    frames = [{"ms": 0, "mark": kind, "at": at}, {"ms": 0, "set": first, "gone": []}]
    for i in range(1, n):
        set_, gone = next((c[i] for c in changes if i in c), ([], []))
        frames.append({"ms": round(i * 16.7, 1), "set": set_, "gone": gone})
    return {"viewport": [900, 600], "steps": [{"label": "press button.a", "frames": frames}]}


def listed(dy=0, key=3, first=10, moving=0, alpha=1):
    return [[key, "div.list", "div.list", 8, 48 + dy, 300, 72, alpha, 1, moving],
            *([first + i, "div.row", f"div.row {i}", 8, 48 + dy + 24 * i, 300, 24, alpha, key, moving] for i in range(3))]


def eased(moving, to=40, frames=10):
    return {5 + i: (listed(round(to * (1 - (1 - (i + 1) / frames) ** 3), 1), moving=moving), []) for i in range(frames)}


def aside(dx, moving=0):
    return [[*row[:3], row[3] + dx, *row[4:]] for row in listed(moving=moving)]


def grown(size):
    """A menu of 300 px at this size, held at a quarter of its width: there its button is."""
    return [20, "div.menu", "div.menu x", round(400 + 75 * (1 - size), 1), 40, round(300 * size, 1), 90, 1, 1, 1]


GONE = [3, 10, 11, 12]
MENU = [20, "div.menu", "div.menu x", 400, 40, 200, 90, 1, 1, 0]
PAGE = (  # the run, all that is found, the number that finds it
    ("nothing happens", lambda: page("press"), None, None),
    ("a list slides down", lambda: page("press", eased(1)), None, None),
    ("a script moves it in small steps", lambda: page("press", eased(0)), None, None),
    ("the list is built anew where it was", lambda: page("press", {5: (listed(key=33, first=40), GONE)}), None, None),
    ("another text fades in at its place", lambda: page("press", {5: ([[3, "div.list", "div.list new", 8, 48, 300, 72, 0, 1, 1]], []), 9: ([[3, "div.list", "div.list new", 8, 48, 300, 72, 1, 1, 0]], [])}), None, None),
    ("a box takes another place and size", lambda: page("press", {5: ([[2, "button.a", "button.a Go", 200, 300, 60, 20, 1, 1, 0]], [])}), None, None),
    ("another list with one like entry", lambda: page("press", {5: ([[33, *listed()[0][1:]], [40, "div.row", "div.row x", 8, 48, 300, 24, 1, 33, 0], [41, "div.row", "div.row y", 8, 72, 300, 24, 1, 33, 0],
                                                                    [42, "div.row", "div.row 0", 8, 96, 300, 24, 1, 33, 0]], GONE)}), None, None),
    ("a thing that turns for ever", lambda: page("rest", {5: (listed(3, moving=2), []), 9: (listed(moving=2), [])}), None, None),
    ("a menu grows out of its button", lambda: page("press", {5 + i: ([grown(1 - 0.2 * (1 - (i + 1) / 8) ** 2)], []) for i in range(8)}, start=()), None, None),
    ("a light that fades for ever", lambda: page("press", {i: ([[2, "button.a", "button.a Go", 8, 8, 100, 32, 0.2 if i % 8 < 4 else 1, 1, 0.5]], []) for i in range(3, 25)}), None, None),
    ("a list fills while it is scrolled", lambda: page("scroll", {5: (listed(20), [])}), None, None),
    ("scrolling shifts the column", lambda: page("scroll", {5: (aside(6), [])}), ("jump x", "div.list"), ("JUMP", 1e9)),
    ("it leaps while its light fades for ever", lambda: page("hover", {5: (aside(6, 0.5), [])}), ("jump x", "div.list"), ("JUMP", 1e9)),
    ("a menu fades in", lambda: page("press", {5: ([[*MENU[:7], 0.1, 1, 1]], [])}), None, None),
    ("a box grows in place", lambda: page("press", {5: ([[2, "button.a", "button.a Go", 8, 8, 100, 60, 1, 1, 0]], [])}), None, None),
    ("the list jumps, its rows with it", lambda: page("press", {5: (listed(20), [])}), ("jump y", "div.list"), ("JUMP", 1e9)),
    ("it is built anew elsewhere", lambda: page("press", {5: (listed(20, key=33, first=40), GONE)}), ("jump y", "div.list"), ("JUMP", 1e9)),
    ("a list that slides leaps on its way", lambda: page("press", {5: (listed(2, moving=1), []), 6: (listed(60, moving=1), []), 7: (listed(62, moving=1), [])}), ("jump y", "div.list"), ("jitter.POP_JUMP", 1e9)),
    ("a hover moves its neighbour by 2 px", lambda: page("hover", {5: (listed(2), [])}), ("jump y", "div.list"), ("JUMP", 1e9)),
    ("a hover makes a box grow", lambda: page("hover", {5: ([[2, "button.a", "button.a Go", 8, 8, 100, 34, 1, 1, 0]], [])}), ("size pop", "button.a"), ("JUMP", 1e9)),
    ("it slides down and up again", lambda: page("press", eased(1), {15 + i: (listed(40 - 4 * (i + 1), moving=1), []) for i in range(10)}), ("there and back y", "div.list"), ("JUMP", 1e9)),
    ("it leaps and leaps back", lambda: page("hover", {5: (listed(20), []), 15: (listed(0), [])}), ("jump y", "div.list"), ("JUMP", 1e9)),
    ("the list is gone for 4 frames", lambda: page("press", {5: ([], GONE), 9: (listed(key=33, first=40), [])}), ("blink", "div.list"), ("AGAIN", 0)),
    ("it fades out and back", lambda: page("press", {5: (listed(alpha=0), []), 9: (listed(), [])}), ("blink", "div.list"), ("BLINK", 9)),
    ("a menu stands there at once", lambda: page("press", {5: ([MENU], [])}), ("appears at once", "div.menu"), ("AREA", 1e9)),
    ("a box creeps at rest", lambda: page("rest", {i: ([[2, "button.a", "button.a Go", 8 + i, 8, 100, 32, 1, 1, 0]], []) for i in range(3, 9)}), ("drift at rest", "button.a"), ("jitter.SHIMMER", 1e9)))


# ---- texts, animations, colours

def text(sel, box, **more):
    return {"sel": sel, "text": sel, "box": box, "clip": None, "ell": False, **more}


def label(key, box, words="Dispatch", a=1.0, block=None):
    return {"key": key, "text": words, "box": box, "a": a, "block": block}


def frame(canvas=(), dom=(), phase="rest", **more):
    return {"ms": 0, "phase": phase, "canvas": list(canvas), "dom": list(dom), "panels": [], **more}


APART, CROSS = [text("a", [10, 10, 80, 14]), text("b", [100, 10, 80, 14])], [text("a", [10, 10, 80, 14]), text("b", [60, 12, 80, 14])]
TEXTS = (
    ("apart", frame(dom=APART), set()),
    ("one on the other", frame(dom=CROSS), {("text on text", "a / b")}),
    ("a menu between them", frame(dom=CROSS, hidden=[[0, 1]]), set()),
    ("cut by its box", frame(dom=[text("a", [10, 900, 50, 14], clip=[0, 880, 30, 40])]), {("clipped", "a")}),
    ("only its cut part would lie on another", frame(dom=[text("a", [10, 10, 80, 14], seen=[10, 10, 80, 5]), text("b", [10, 16, 80, 14])]), set()),
    ("at the lower edge of a page that scrolls", frame(dom=[text("a", [10, 992, 50, 14])], rolls=True), set()),
    ("a line box 2 px over the edge", frame(dom=[text("a", [10, -2, 50, 14])]), set()),
    ("cut by the window", frame(dom=[text("a", [1590, 5, 40, 14])]), {("off-screen", "a")}),
    ("shortened", frame(dom=[text("a", [10, 5, 40, 14], ell=True)]), {("ellipsised", "a")}),
    ("labels apart", frame([label("a", [10, 10, 80, 14]), label("b", [100, 10, 80, 14])]), set()),
    ("labels on each other", frame([label("a", [10, 10, 80, 14]), label("b", [60, 12, 80, 14])]), {("text on text", "a / b")}),
    ("a label out of its block", frame([label("a", [10, 10, 80, 14], "Disp…", block=[0, 0, 60, 60])]), {("out of its block", "a"), ("ellipsised", "a")}),
    ("a label under a panel", frame([label("a", [10, 10, 80, 14])], panels=[[0, 0, 50, 50]]), {("under a panel", "a")}))

KEY, SIGN, LATER = {"kind": "text", "sel": "kbd", "text": "esc"}, {"kind": "sign", "sel": "svg", "text": ""}, {"kind": "button", "sel": "button", "text": "Later"}
BESIDE = (
    ({"over": [{"up": SIGN, "low": KEY, "by": [9, 9], "boxes": []}]}, ("S1", "sign on text", "svg / kbd", "sign 'svg' lies on text 'esc' by 9x9")),
    ({"close": [{"left": KEY, "right": SIGN, "gap": 1.5, "boxes": []}]}, ("S2", "stuck together", "kbd | svg", "text 'esc' and sign 'svg': 1.5 px apart")),
    ({"last": [{"box": "div.few", "how": "faded", "miss": 22, "text": "Friday", "boxes": []}]}, ("S2", "last line faded", "div.few", "'Friday': 22 px more would show all")),
    ({"alone": [{"sel": "button", "text": "Send", "above": ["Open", "Later"], "boxes": []}]}, ("S2", "button alone in its line", "button", "'Send' under 'Open', 'Later'")))

FILE = 'export const ui = { "--t-fast": "100ms", "--t-pop": "140ms", "--ease-out": "cubic-bezier(0.23, 1, 0.32, 1)", "--gap": "8px" }'
SHEET = ":root{--t-fast:100ms;--t-pop:.14s;--ease-out:cubic-bezier(.23,1,.32,1);--gap:8px}"
OWN = {"--t-fast": "100ms", "--t-pop": "140ms", "--ease-out": "cubic-bezier(.23, 1, .32, 1)", "--gap": "8px"}
GOOD = {"phase": "open", "target": "div.menu", "prop": "opacity", "ms": 140, "ease": "cubic-bezier(0.23, 1, 0.32, 1)"}
ANIMS = (
    ({}, set()),
    ({"ms": 250}, {"off-token time"}),
    ({"ms": 0, "ease": "linear"}, set()),
    ({"ease": "ease"}, {"off-token curve"}),
    ({"ease": "linear"}, {"linear outside a loop"}),
    ({"ease": "linear", "prop": "spin"}, set()),
    ({"ease": "linear", "loop": True}, set()),
    ({"ms": 500}, {"off-token time", "overlong"}),
    ({"ease": "cubic-bezier(0.34, 1.56, 0.64, 1)"}, {"off-token curve", "bounce"}),
    ({"phase": "close"}, set()))


def whats(found):
    return {(f["what"], f["key"]) for f in found["findings"]}


class Lenses(unittest.TestCase):
    def rows(self, rows, lens, whole):
        """Each row's run gives its finding, and none once the number behind it is taken away."""
        for name, make, found, number in rows:
            with self.subTest(name):
                got = whats(lens.analyse(make()))
                self.assertEqual(got, {found} if found else set()) if whole or not found else self.assertIn(found, got)
                if number:
                    where, what = (jitter, number[0][7:]) if number[0].startswith("jitter.") else (lens, number[0])
                    with mock.patch.object(where, what, number[1]):
                        self.assertNotIn(found, whats(lens.analyse(make())))

    def test_a_drawn_scene(self):
        self.rows(SCENE, jitter, whole=False)

    def test_an_ordinary_page(self):
        self.rows(PAGE, boxes, whole=True)

    def test_the_thing_under_the_mouse_is_named(self):
        for at, said in ((3, True), (10, True), (2, False)):  # the list, a row in it, the button above
            with self.subTest(at=at):
                found = boxes.analyse(page("press", {5: (listed(20), [])}, at=at))["findings"][0]
                self.assertEqual(("under the mouse" in found["detail"], found["sev"], found["worst"]), (said, "S1" if said else "S2", 20))

    def test_a_frame_time_counts_only_from_a_graphics_card(self):
        for gpu, found in ((True, {("frame gaps", "frames")}), (False, set())):
            run = page("press")
            for f in run["steps"][0]["frames"][10:]:
                f["ms"] += 200
            self.assertEqual(whats(boxes.analyse({**run, "gpu": gpu})), found)

    def test_texts(self):
        for name, one, found in TEXTS:
            with self.subTest(name):
                self.assertEqual(whats(overlap.analyse({"viewport": VIEW, "frames": [one]})), found)
        (f,) = overlap.analyse({"viewport": VIEW, "frames": [frame(dom=CROSS, phase=p, step=s) for p, s in (("rest", "a"), ("move", "b"), ("move", "b"))]})["findings"]
        self.assertEqual((f["n"], f["phases"], f["steps"]), (3, ["rest", "move"], ["a", "b"]))

    def test_parts_beside_each_other(self):
        for parts, said in BESIDE:
            (f,) = overlap.analyse({"viewport": VIEW, "frames": [frame(parts=parts)]})["findings"]
            self.assertEqual((f["sev"], f["what"], f["key"], f["detail"]), said)

    def test_two_places_of_one_style_are_counted(self):
        other = [text("a", [10, 210, 80, 14]), {**text("b", [60, 212, 80, 14]), "text": "another"}]
        for run, places in (([CROSS], 1), ([CROSS, CROSS], 1), ([CROSS, other], 2)):
            (f,) = overlap.analyse({"viewport": VIEW, "frames": [frame(dom=dom) for dom in run]})["findings"]
            self.assertEqual((len(f["places"]), f["n"]), (places, len(run)))

    def test_times_and_curves(self):
        for said in (FILE, SHEET, OWN):
            tok = motion.tokens(said, ("t-",), ("ease",))
            self.assertEqual((sorted(tok["times"]), list(tok["eases"].values())), ([100.0, 140.0], ["--ease-out"]))
            for change, found in ANIMS:
                with self.subTest(change):
                    got = motion.check({"anims": [GOOD, {**GOOD, "prop": "scale", **change}]}, tok)
                    self.assertEqual({f["what"] for f in got["findings"]}, found)
        (f,) = motion.check({"anims": [{**GOOD, "ease": "ease", "target": t, "step": f"hover {t}"} for t in ("a", "b", "b", "c")]}, tok)["findings"]
        self.assertEqual((f["key"], f["n"], len(f["places"]), f["steps"]), ("ease", 3, 3, ["hover a", "hover b", "hover b", "hover c"]))  # one habit, one line
        slower = motion.check({"anims": [GOOD, {**GOOD, "phase": "close", "ms": 200}]}, motion.tokens(""))
        self.assertEqual({f["what"] for f in slower["findings"]}, {"close slower than open"})  # no tokens, so no off-token

    def test_contrast(self):
        items = [{"key": "a", "px": 12, "computed": 2.5}, {"key": "b", "px": 12, "computed": 4.0}, {"key": "c", "px": 12, "computed": 5}, {"key": "d", "px": 24, "computed": 3.5},
                 {"key": "drawn", "px": 13, "computed": None, "ink": 2.0}, {"key": "off", "px": 12, "computed": 2.5, "off": True}, {"key": "b", "px": 12, "computed": 4.0}]
        self.assertEqual([(f["key"], f["sev"], f["n"]) for f in contrast.analyse({"items": items})["findings"]], [("a", "S1", 1), ("drawn", "S2", 1), ("b", "S2", 2)])


if __name__ == "__main__":
    unittest.main()
