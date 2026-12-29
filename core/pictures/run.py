"""A look is measured: pictures of the app's states, and what overlaps, jumps, moves badly or is hard to read.
It imports nothing of the kit, so it runs beside any: the project, its settings files and a folder of its own are arguments.

  shot [<state> ...]   a picture of each state: rest, one of the project's, a+b, key:/ click:<css> hover:<css>, states:<css>
  overlap              parts that lie on each other or stick together, text that is cut off, a last line that is faded, a lone button
  jitter               what jumps, goes there and back, blinks, or moves at rest
  motion [<surface>]   times and curves against the project's own; --open <step> --close <step> for a surface it does not name
  contrast             text that is hard to read
  up, down             a copy of the app that stays between runs; without it each run starts one and ends it

  --url <address>      a page that is there already (also file:///...), not a copy of the app
  --paths <a,b>        overlap, jitter: the ways to go. On any page: rest, hover, scroll, load (jitter), and press,
                       which really presses every control: on sample data only
  --recipe <state>     contrast: in this state           --scheme dark|light  what the page is told the person likes
  --viewports <w>x<h>  default 1600x1000; shot takes several, with a comma          --at <#part or path>  where the page is opened
  --budget <n>         the n worst findings              --most <n>, --each <n>  controls in all (80), of one kind (2)
  --of page|canvas     jitter, on a page with both       --times <n>  a way so many times (1)
  --gpu                a window on the graphics card: only so do frame times count
  --run <name>         the run's folder                  --again  with --run: its data once more, no browser
  --limit <seconds>    how long a run may take (900), without the start of the copy
  --sha <commit>, --wt <folder>   up: the copy is of that

Each run leaves look.json (all findings), its pictures and sheet.png (all at a glance). It measures and does not judge, so findings
do not count for the end: 0 when all that is shown was looked at, 3 when some of it was not ("not_looked_at" says what), 2 when it
could not look. "note" says what is shut and would show only after a press."""
import argparse
import base64
import contextlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import namedtuple
from pathlib import Path

if not __package__:  # started by its path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = Path(__file__).resolve().parent.name  # noqa: A001
    __import__(__package__)
from . import boxes, contrast, jitter, motion, overlap, second  # noqa: E402
from .second import Wrong  # noqa: E402

HERE = Path(__file__).resolve().parent
COLORS = ["#e5484d", "#f5a524", "#3e8ef7", "#30a46c", "#8e4ec6", "#12a594"]
COMMANDS = ("up", "down", "shot", "overlap", "jitter", "motion", "contrast")
NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
HOW = "see --help"
Place = namedtuple("Place", "top settings looks out")


# ---- what the project says

def looks(place):
    """`.kit/looks.json`: the ways to its states. None is fine: every page has rest, hover and the like."""
    try:
        said = json.loads(place.looks.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except ValueError as e:
        raise Wrong(f"{place.looks} is not valid JSON: {e}", "correct that file") from None
    if not isinstance(said, dict):
        raise Wrong(f"{place.looks} holds no JSON object", "correct that file")
    kinds = {"canvas": dict, "points": dict, "states": dict, "jitter": dict, "overlap": dict, "surfaces": dict, "usual": dict, "tokens": dict,
             "never": list, "browser": str, "start": str, "wait": str, "view": str}
    for key, kind in kinds.items():
        if key in said and not isinstance(said[key], kind):
            raise Wrong(f'{place.looks}: "{key}" is not right', f"give it as {'a text' if kind is str else 'a list' if kind is list else 'an object'}; the README has an example")
    if any(type(port) is not int or not 0 < port < 65536 for port in said.get("never", [])):
        raise Wrong(f'{place.looks}: "never" is not a list of ports', 'write numbers: "never": [3000]')
    if "canvas" in said and not {"scene", "camera"} <= set(said["canvas"]):
        raise Wrong(f'{place.looks}: "canvas" needs "scene" and "camera"', "the README says what they answer")
    return said


def modules(place, says, given=None):
    """The folders that may hold the project's Playwright: the one it names, the top, one below it; in a worktree also those of
    the main checkout, which has the packages installed."""
    tops = [place.top]
    done = subprocess.run(["git", "-C", str(place.top), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, **NO_WINDOW)
    if done.returncode == 0 and Path(done.stdout.strip()).name == ".git":
        tops.append(Path(done.stdout.strip()).parent)
    out = [Path(given)] if given else []
    for top in tops:
        out += [top / says["browser"]] if says.get("browser") else []
        out += [top, *sorted(p.parent for p in top.glob("*/node_modules"))]
    return [str(p) for p in dict.fromkeys(out)]


# ---- pictures

def png_uri(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def shown(path):
    return f'<img src="{png_uri(path)}">'


def outline(png, found, view, near=False):
    """A picture with boxes drawn over it, each its colour; `near`: only the part around them."""
    rects = "".join(f'<rect x="{b[0]:.1f}" y="{b[1]:.1f}" width="{max(b[2], 1):.1f}" height="{max(b[3], 1):.1f}" fill="none" '
                    f'stroke="{COLORS[i % len(COLORS)]}" stroke-width="2"/>' for i, b in enumerate(found) if b)
    x, y, w, h = 0, 0, view[0], view[1]
    if near and any(found):
        x0, y0 = min(b[0] for b in found if b), min(b[1] for b in found if b)
        x1, y1 = max(b[0] + b[2] for b in found if b), max(b[1] + b[3] for b in found if b)
        w = min(view[0], max(420, x1 - x0 + 80, (y1 - y0 + 60) * 1.6))
        h = min(view[1], w / 1.6)
        x, y = max(0, min(view[0] - w, (x0 + x1 - w) / 2)), max(0, min(view[1] - h, (y0 + y1 - h) / 2))
    return (f'<svg viewBox="{x:.0f} {y:.0f} {w:.0f} {h:.0f}">'
            f'<image href="{png_uri(png)}" width="{view[0]}" height="{view[1]}"/>{rects}</svg>')


def series(run, key, field="x"):
    """One key's value per frame (marks as grey lines), so a wobble or a pop is a kink one sees."""
    at = jitter.FIELDS.get(field, 6) if field != "alpha" else 6
    pts, marks, n = [], [], 0
    for f in run["frames"]:
        if "mark" in f:
            marks.append((n, f["mark"]))
            continue
        row = next((r for r in f["d"] if r[0] == key), None)
        pts.append((n, row[at] if row else None))
        n += 1
    vals = [v for _, v in pts if v is not None] or [0]
    lo, hi = min(vals), max(vals)
    span, w, h = (hi - lo) or 1, 760, 150
    sx, path, pen = w / max(n - 1, 1), "", "M"
    for i, v in pts:
        if v is None:
            pen = "M"
            continue
        path += f"{pen}{i * sx:.1f},{h - 10 - (v - lo) / span * (h - 30):.1f} "
        pen = "L"
    lines = "".join(f'<line x1="{i * sx:.1f}" y1="0" x2="{i * sx:.1f}" y2="{h}" stroke="#bbb"/>'
                    f'<text x="{i * sx + 3:.1f}" y="12" font-size="10" fill="#888">{m}</text>' for i, m in marks)
    return (f'<svg viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#fff"/>{lines}'
            f'<path d="{path}" fill="none" stroke="#e5484d" stroke-width="1.5"/>'
            f'<text x="4" y="{h - 2}" font-size="11" fill="#333">{html.escape(key)} {field}: {lo:.1f}..{hi:.1f} over {n} frames</text></svg>')


class Run:
    """One run: its folder, what the browser is told, and what comes out."""

    def __init__(self, a, out, opts):
        self.a, self.out, self.opts, self.until = a, out, opts, time.monotonic() + a.limit

    def drive(self, cmd, **more):
        """One `drive.mjs` command. With --again only the sheet is drawn."""
        if self.a.again and cmd != "render":
            return
        said = self.out / f"{cmd}.options.json"
        limit = 120 if cmd == "render" else max(5, round(self.until - time.monotonic()))
        said.write_text(json.dumps({**self.opts, **more, "limit": limit}), encoding="utf-8")
        try:
            code, why = _node([str(HERE / "drive.mjs"), cmd, str(said)], self.out, limit)
        except FileNotFoundError:
            raise Wrong("there is no `node`", "ask the owner before you install Node.js 20 or newer") from None
        finally:
            said.unlink(missing_ok=True)
        if code == 4:
            raise Wrong("the project has no Playwright", "it would join the project, so ask the owner first: npm install --save-dev playwright, then npx playwright install chromium; or --browser <the folder whose node_modules has it>")
        if code == 5 and "NO BROWSER" in why:
            raise Wrong("Playwright has no browser yet", "in the project: npx playwright install chromium")
        if code == 6:
            raise Wrong(why, "see that the address is right and what the page shows once it is open")
        if code == 7:
            raise Wrong(why, "give it more time with --limit, or less to do with --paths and --most")
        if code:
            raise Wrong(f"the browser run failed: {why}", "see the message; a way or state is named in .kit/looks.json")

    def raw(self, name):
        try:
            return json.loads((self.out / f"{name}.raw.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise Wrong(f"{self.out} holds no data of {name}", "run it once without --again") from None

    def unseen(self):
        """What this run did not look at, in words, by what the browser side counted (`Tally`): with any of it "no findings" does
        not mean that all is well. And a note of what is shut or covered: nobody sees that now either."""
        seen, out, shut = self.out / "seen.raw.json", {}, []
        if not seen.is_file():
            return {"all of it": "the browser side did not say what it looked at"}, ""
        for kind, left in json.loads(seen.read_text(encoding="utf-8")).items():
            if hidden := left.pop("hidden", None):
                shut.append(f"{hidden['n']} {kind.split(',')[0]}")
            if left:
                out[kind] = "; ".join(f"{w['n']} {why}: {', '.join(w['such'])}{' and more' if w['n'] > len(w['such']) else ''}" for why, w in left.items())
        a, note = self.a, []
        if not (a.cmd == "shot" or a.of == "canvas" or a.open or a.cmd == "contrast" and a.recipe != "rest" or "press" in (*a.paths, *a.args)):
            note.append("what opens only by a press was not opened")
        return out, "; ".join(note + ([f"shut or covered in the page: {', '.join(shut)}"] if shut else []))

    def tile(self, png, found, view, caption, near=False):
        path = self.out / png
        return [(outline(path, found, view, near), caption)] if path.is_file() else []

    def sheet(self, title, tiles, findings):
        """The contact sheet: a grid of pictures over a table of the findings, as `sheet.png`."""
        cells = "".join(f'<figure>{u}<figcaption>{html.escape(c)}</figcaption></figure>' for u, c in tiles)
        rows = "".join(f"<tr><td>{f['sev']}</td><td>{html.escape(f['what'])}</td><td>{html.escape(str(f['key']))[:70]}</td>"
                       f"<td>{f.get('n', '')}</td><td>{f.get('worst', '')} {f.get('unit', '')}</td>"
                       f"<td>{html.escape(str(f.get('detail', '')))[:90]}</td><td>{html.escape('; '.join(f.get('steps', [])[:2]))[:70]}</td></tr>" for f in findings[:30])
        page = (f"<!doctype html><html><head><meta charset='utf-8'></head><body style='font:13px system-ui;margin:12px;background:#f4f4f4'><h3>{html.escape(title)}</h3>"
                "<style>figure{margin:0;background:#fff;padding:4px}img,svg{width:100%;height:auto;display:block}"
                "div{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}td{padding:2px 8px;border-bottom:1px solid #ddd}</style>"
                f"<div>{cells}</div><table style='margin-top:10px;background:#fff'>{rows}</table></body></html>")
        (self.out / "sheet.html").write_text(page, encoding="utf-8")
        self.drive("render", html=str(self.out / "sheet.html"), png=str(self.out / "sheet.png"))
        return str(self.out / "sheet.png")

    def finish(self, result):
        """The run's JSON: its findings, worst first, cut to the budget."""
        left, note = self.unseen()
        if left:
            result["not_looked_at"] = left
        if note:
            result["note"] = "; ".join(filter(None, (result.get("note"), note)))
        for f in result["findings"]:
            f.pop("boxes", None), f.pop("sign", None)
        if self.a.budget and len(result["findings"]) > self.a.budget:
            result["cut"] = len(result["findings"]) - self.a.budget
            result["findings"] = result["findings"][:self.a.budget]
        (self.out / "look.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        return result

    def keep(self, prefix, used):
        """Of a picture for each control only those that show a finding stay."""
        for path in self.out.glob(f"{prefix}-*.png"):
            if path.name not in used:
                path.unlink()


def _node(args, cwd, limit):
    """`(its exit code, what it said)`. It ends itself when its time is up or when its stdin closes, which it also does when this
    program is killed; one that does neither is ended here with all it started."""
    with tempfile.TemporaryFile() as heard:
        job = subprocess.Popen(["node", *args], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=heard, **NO_WINDOW)
        try:
            job.wait(limit + 15)
        except subprocess.TimeoutExpired:
            pass
        finally:
            job.stdin.close()
            try:
                job.wait(10)
            except subprocess.TimeoutExpired:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(job.pid)], capture_output=True, **NO_WINDOW)
                job.kill()
                job.wait()
        heard.seek(0)
        return job.returncode, heard.read().decode("utf-8", "replace").strip()[-600:]


# ---- the commands

def do_jitter(run):
    if run.a.of == "page":
        return _boxes(run)
    run.drive("jitter", paths=run.a.paths)
    res, tiles = {"lens": "jitter", "paths": {}, "findings": []}, []
    raw = run.raw("jitter")
    for name, way in raw.items():
        r = jitter.analyse(way)
        r["findings"] = [f for f in r["findings"] if f["what"] != "frame gaps" or way.get("gpu")]
        res["paths"][name] = {"frames": r["frames"], "items": r["items"], "found": len(r["findings"])}
        for f in r["findings"]:
            f["path"] = name
            f.pop("frames", None)
        res["findings"] += r["findings"]
        keys = [f["key"] for f in r["findings"] if "|" in f["key"] and " / " not in f["key"]][:3]
        last = next((f for f in reversed(way["frames"]) if "d" in f), None)
        found = [next((x[2:6] for x in last["d"] if x[0] == k), None) for k in keys] if last else []
        tiles += run.tile(f"jitter-{name}.png", found, way["viewport"], f"{name}: end, worst keys outlined")
        for f in [f for f in r["findings"] if f["key"] in keys][:2]:
            field = f["what"].split()[-1] if f["what"].startswith("wobble") else ("alpha" if f["unit"] == "alpha" else "w")
            tiles.append((series(way, f["key"], field if field in (*jitter.FIELDS, "alpha") else "x"),
                          f"{name}: {f['what']} {f['key']} ({f['worst']} {f['unit']})"))
    res["findings"].sort(key=lambda f: (jitter.SEV[f["sev"]], -f["n"] * f["worst"]))
    return _times(run, res, tiles, raw)


def _boxes(run):
    run.drive("boxes", paths=run.a.paths)
    res, tiles, used, raw = {"lens": "jitter", "paths": {}, "findings": []}, [], set(), run.raw("boxes")
    for name, way in raw.items():
        r = boxes.analyse(way)
        res["paths"][name] = {"frames": r["frames"], "items": r["items"], "found": len(r["findings"]), "steps": len(way["steps"])}
        for f in r["findings"]:
            step = way["steps"][f.pop("step")]
            f.update(path=name, before=step["before"], after=step["after"])
        res["findings"] += r["findings"]
    res["findings"].sort(key=lambda f: (jitter.SEV[f["sev"]], -f["times"] * f["worst"]))
    for f in res["findings"][:60]:
        used |= {f["before"], f["after"]}
    for f in res["findings"][:9]:
        view = raw[f["path"]]["viewport"]
        for png, when in ((f["before"], "before"), (f["after"], "after")):
            tiles += run.tile(png, f["boxes"][when == "after"::2] or f["boxes"], view, f"{f['sev']} {f['what']} {f['key']} {f['worst']}{f['unit']}: {when} {f['steps'][0]}") if png else []
    run.keep("boxes", used) if not run.a.again else None
    return _times(run, res, tiles, raw)


def _times(run, res, tiles, raw):
    """Only a real graphics card draws in time: a run without one gives no verdict on dropped frames, and says so."""
    way = next(iter(raw.values()), {})
    res["gpu"], drawn = bool(way.get("gpu")), f"drawn by {way.get('card', 'software')}"
    res["frame_times"] = f"judged, {drawn}" if res["gpu"] else f"not judged, {drawn}: " + ("this machine gave no graphics card" if run.a.gpu else "--gpu measures them on the graphics card")
    res["sheet"] = run.sheet(f"jitter {','.join(run.a.paths)}", tiles, res["findings"])
    return run.finish(res)


def do_overlap(run):
    run.drive("overlap", paths=run.a.paths)
    raw = run.raw("overlap")
    r, tiles = overlap.analyse(raw), []
    for f in r["findings"]:
        i = f["frames"][0]
        f["shot"] = raw["frames"][i]["shot"]
        if len(tiles) < 24 and f["what"] != "ellipsised":
            fr = raw["frames"][i]
            tiles += run.tile(fr["shot"], f.get("boxes", []), raw["viewport"], f"{f['sev']} {f['what']}: {f['detail']} ({fr.get('step') or fr['phase']})", near=f.get("lens") == "dom")
    if not tiles and raw["frames"]:
        tiles += run.tile(raw["frames"][0]["shot"], [], raw["viewport"], "rest: no findings")
    if not run.a.again and any(name in raw for name in ("hover", "press")):
        run.keep("overlap", {raw["frames"][0]["shot"], *(f["shot"] for f in r["findings"])})
    r["sheet"] = run.sheet(f"overlap {','.join(run.a.paths)}", tiles, r["findings"])
    return run.finish(r)


def do_shot(run):
    run.drive("shot", recipes=run.a.args or ["rest"], views=run.a.viewports.split(","))
    raw = run.raw("shot")
    tiles = [(shown(run.out / s["png"]), f"{s.get('recipe') or s.get('sel')} {s.get('state', '')} {s['view']}") for s in raw if s.get("png")]
    return run.finish({"lens": "shot", "shots": raw, "findings": [], "sheet": run.sheet("shot", tiles, [])})


def do_motion(run):
    surface = None if run.a.open else (run.a.args or ["hover"])[0]
    run.drive("motion", surface=surface, **({"open": run.a.open, "close": run.a.close or "key:Escape"} if run.a.open else {}))
    raw, said = run.raw("motion"), run.opts["says"].get("tokens", {})
    text = raw["own"]
    if said.get("file"):
        try:
            text = (run.a.place.top / said["file"]).read_text(encoding="utf-8")
        except OSError:
            raise Wrong(f'{run.a.place.looks}: "tokens" names {said["file"]}, which cannot be read', "correct its path, from the project's top") from None
    tok = motion.tokens(text, said.get("times", ()), said.get("eases", ()))
    r = motion.check(raw, tok)
    r["anims_seen"] = raw["anims"]
    if not tok["times"] or not tok["eases"]:
        r["note"] = "the project names no times or no curves of its own (`tokens`), so nothing is measured by them"
    tiles = [(shown(run.out / s["png"]), f"{raw['surface']} at {s['at']} ms (played at 0.1)") for s in raw["strip"]]
    r["sheet"] = run.sheet(f"motion {raw['surface']}", tiles, r["findings"])
    return run.finish(r)


def do_contrast(run):
    run.drive("contrast", recipe=run.a.recipe)
    raw = run.raw("contrast")
    r = contrast.analyse(raw)
    view = [int(v) for v in run.opts["view"].split("x")]
    tiles = run.tile(raw["png"], [b for f in r["findings"][:12] for b in f["boxes"][:6]], view, "worst 12 outlined")
    r["sheet"] = run.sheet(f"contrast {run.a.recipe}", tiles, r["findings"])
    return run.finish(r)


DO = {"shot": do_shot, "overlap": do_overlap, "jitter": do_jitter, "motion": do_motion, "contrast": do_contrast}


def parse(argv, place=None):
    ask = argparse.ArgumentParser(prog="pictures", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False, usage="%(prog)s <command> [...]", add_help=place is None)
    ask.add_argument("cmd", choices=COMMANDS)
    ask.add_argument("args", nargs="*", help=argparse.SUPPRESS)
    for name in ("sha", "wt", "url", "paths", "open", "close", "run", "at", "browser"):
        ask.add_argument(f"--{name}", help=argparse.SUPPRESS)
    for name, start in (("budget", 0), ("most", None), ("each", None), ("times", 1), ("limit", 900)):
        ask.add_argument(f"--{name}", type=int, default=start, help=argparse.SUPPRESS)
    for name in ("gpu", "again"):
        ask.add_argument(f"--{name}", action="store_true", help=argparse.SUPPRESS)
    ask.add_argument("--viewports", help=argparse.SUPPRESS), ask.add_argument("--recipe", default="rest", help=argparse.SUPPRESS)
    ask.add_argument("--scheme", choices=("dark", "light"), help=argparse.SUPPRESS), ask.add_argument("--of", choices=("page", "canvas"), help=argparse.SUPPRESS)
    if place is None:
        for name in ("top", "settings", "looks", "out"):
            ask.add_argument(f"--{name}", required=True, type=lambda x: Path(x).resolve(), help=argparse.SUPPRESS)
    a = ask.parse_args(argv)
    a.place = place or Place(a.top, a.settings, a.looks, a.out)
    if a.args and a.cmd not in ("shot", "motion"):
        raise Wrong(f"{a.cmd} takes no {a.args[0]!r}", HOW)
    if a.again and not a.run:
        raise Wrong("--again needs --run <name>", HOW)
    return a


def _defaults(a, says):
    usual = says.get("usual", {})
    a.viewports = a.viewports or says.get("view", "1600x1000")
    if any(len(v.split("x")) != 2 or not all(n.isdigit() for n in v.split("x")) for v in a.viewports.split(",")):
        raise Wrong(f"--viewports {a.viewports}", "write 1600x1000 or 1600x1000,1280x800")
    if "," in a.viewports and a.cmd != "shot":
        raise Wrong(f"--viewports {a.viewports}: {a.cmd} looks at one size at a time", "run it once for each")
    a.of = a.of or ("canvas" if says.get("canvas") else "page")
    if a.of == "canvas" and not says.get("canvas"):
        raise Wrong(f"{a.place.looks} says nothing of a canvas", 'name its "scene" and "camera"; the README says how')
    start = {"overlap": ["rest", "hover", "scroll"], "jitter": ["load", "rest", "hover", "scroll"]}
    a.paths = a.paths.split(",") if a.paths else usual.get(a.cmd) or start.get(a.cmd, [])


def _ports(copy):
    return [port for port in (copy.port, copy.port2) if port]


@contextlib.contextmanager
def _page(a, says):
    """The address to look at: the one given, the copy that is up, or a copy for this run alone. With it the only ports of this
    machine that a copy's page may ask: a server of the owner's may stand at any other. Nobody knows those of a page that was named."""
    if a.again:
        yield "", []
    elif a.url:
        if (port := second.port_of(a.url)) in second.forbidden(a.place, says):
            raise Wrong(f":{port} is the owner's own app or one that is never touched", "leave --url out for a copy of the app, or name another address")
        if not second.answers(a.url):
            raise Wrong(f"nothing answers at {a.url}", "start it, or leave --url out for a copy of the app")
        yield a.url, []
    else:
        if there := second.running(a.place):
            yield there.url, _ports(there)
        else:
            with second.start(a.place, says) as copy:
                yield copy.url, _ports(copy)


def _places(f):
    n = len(f.get("places", ()))
    return f" at {n} places" if n > 1 else ""


def do(a):
    says = looks(a.place)
    if a.cmd == "up":
        copy, sha = second.up(a.place, says, a.sha, a.wt)
        print(json.dumps({"url": copy.url, "sha": sha[:10]}))
        return 0
    if a.cmd == "down":
        print(second.down(a.place))
        return 0
    _defaults(a, says)
    out = a.place.out / (a.run or f"{a.cmd}-{time.strftime('%m%d-%H%M%S')}")
    if a.run and Path(a.run).name != a.run:
        raise Wrong(f"--run {a.run}", "give a name, not a path")
    with _page(a, says) as (url, only):
        out.mkdir(parents=True, exist_ok=True)
        opts = {"url": url, "out": str(out), "view": a.viewports.split(",")[0], "gpu": a.gpu, "says": says, "only": only, "forbid": sorted(second.forbidden(a.place, says)), "modules": modules(a.place, says, a.browser),
                "times": a.times, **({"most": a.most} if a.most else {}), **({"each": a.each} if a.each else {}), **({"scheme": a.scheme} if a.scheme else {}), **({"at": a.at} if a.at else {})}
        res = DO[a.cmd](Run(a, out, opts))
    top = [f"{f['sev']} {f['what']} {f['key']}{_places(f)} {f.get('worst', '')}{f.get('unit', '')}" + (f" ({f['steps'][0]})" if f.get("steps") else "") for f in res["findings"][:8]]
    said = {k: res[k] for k in ("not_looked_at", "note", "frame_times") if res.get(k)}
    print(json.dumps({"run": str(out), "findings": len(res["findings"]), "cut": res.get("cut", 0), "sheet": res.get("sheet"), **said, "top": top}, indent=1, ensure_ascii=False))
    return 3 if res.get("not_looked_at") else 0


def main(argv=None, place=None):
    return do(parse(argv, place))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Wrong as e:
        print(e, file=sys.stderr)
        sys.exit(2)
