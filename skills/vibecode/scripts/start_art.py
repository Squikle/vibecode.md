"""The start screen of `vibecode`: the picture (start_art_cells.py), a few true facts and the pick of a CLI.

Usage: python start_art.py [--style a|b] [--size full|compact|line]
  a  wide: the small logo and the facts on top, the picture, the menu.   b  left text: the facts beside the picture.
The menu asks the project, then the CLI. Both steps take their rows as data.
`show()` draws the screen at the interactive start only; VIBECODE_ART=0 turns it off. Run directly it is a preview:
the other projects are made-up rows, the menu takes keys at a
terminal and starts nothing.
"""
import concurrent.futures, datetime, importlib.util, json, os, pathlib, random, shutil, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent
CYAN, MAGENTA, PINK, PURPLE = (24, 240, 255), (255, 34, 188), (255, 112, 214), (150, 72, 204)
VIOLET, GREY, WHITE, DARK = (176, 120, 255), (138, 132, 166), (236, 240, 255), (13, 10, 20)
ORANGE = (255, 150, 72)
COLOUR = {"opencode": CYAN, "claude": ORANGE, "pi": VIOLET}
BLANK = (" ", None, None)
STYLE = "a"
BLOCK = 28  # columns of the text beside the picture in style b
SHOWN = 6  # the most project rows on screen; the list scrolls
# The stream from the V's break into the logo: the letter's cyan and blue, violet, the logo's purple, warming.
STREAM = ((64, 128, 255), (100, 108, 252), (132, 84, 246), (150, 96, 238), (172, 104, 220))

# The small logo: two palms on two feet, both bending the same way `))`, then `.md`; two pixels a cell each way.
# L leaves, t trunk, s the trunk's sunny side, C `.md`. LOGO_TONES lights each shape along one smooth ramp.
LOGO = ("LL.....LL...LL.....LL...............",
        "..LL.LL..L.L..LL.LL..L..............",
        "...LLL.........LLL..................",
        "..L.LtL.......LtL.L.................",
        ".L....tL.....L..t..L................",
        "......ts........ts..................",
        ".......ts.......ts................CC",
        "........ts......ts................CC",
        "........ts.....ts.....CCCCCCCC.CCCCC",
        ".......tts...tts......CC.CC.CC.CC.CC",
        "......tts..tts........CC.CC.CC.CC.CC",
        ".....tts..tts......CC.CC.CC.CC.CCCCC")
LOGO_TONES = {
    "violet": {"leaf": ((112, 64, 200), (150, 96, 238), (182, 134, 250)),
                "trunk": ((58, 28, 118), (104, 58, 196), (150, 96, 238)), "sun": (255, 170, 104), "warm": (.2, .75)},
    "sunset": {"leaf": ((236, 92, 132), (255, 128, 112), (255, 166, 98)),
                "trunk": ((72, 22, 96), (186, 56, 132), (255, 128, 104)), "sun": (255, 196, 128), "warm": (.1, .45)},
}
LOGO_TONE = "violet"
QUAD = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"


def load(name: str):
    """A module beside this file, by its path (isolated mode, `-I`, puts no folder on sys.path)."""
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def branch_of(folder) -> str:
    try:
        r = subprocess.run(["git", "-C", str(folder), "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def clean(text: str) -> str:
    return "".join(c for c in text if c.isprintable())


def facts(folder=None, engine: str = None) -> list:
    """(label, value) pairs, all true: the kit's version, the project, its branch, the seat's CLI."""
    folder = pathlib.Path(folder or os.getcwd()).resolve()
    version = HERE.parent / "VERSION"
    out = [("version", version.read_text(encoding="utf-8").strip() if version.is_file() else "unknown"),
           ("project", clean(folder.name) or "/")]
    branch = branch_of(folder)
    out += [("branch", clean(branch))] if branch else []
    try:
        seat = json.loads((folder / ".work/seat.json").read_text(encoding="utf-8"))
        out.append(("seat", clean(f"{seat['env']} since {seat['since'][:10]}")))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out + ([("engine", engine)] if engine else [])


def cells_of(size: str) -> list:
    """The picture as rows of (char, fg, bg)."""
    return [[(ch, fg, bg) for text, fg, bg in row for ch in text] for row in load("start_art_cells").CELLS[size]]


def text(string: str, fg=None, bg=None) -> list:
    return [(ch, fg, bg) for ch in string]


def pad(row: list, width: int) -> list:
    return row[:width] + [BLANK] * (width - len(row))


def small_logo(tone: str = "") -> list:
    """LOGO in cells: leaves darker at the back (top), trunks lighter upward, warming on the sunny side."""
    tone = LOGO_TONES[tone or LOGO_TONE]
    tall = len(LOGO) - 1

    def colour(ink, y):
        up = (tall - y) / tall
        if ink == "L":
            return ramp(tone["leaf"], y / 4)
        trunk = ramp(tone["trunk"], up)
        low, high = tone["warm"]
        return trunk if ink == "t" else ramp((trunk, tone["sun"]), low + (high - low) * up)

    rows = []
    for r in range(0, len(LOGO), 2):
        row = []
        for c in range(0, len(LOGO[0]), 2):
            quad = [(LOGO[r + j] + ".")[c + i] for j in (0, 1) for i in (0, 1)]
            tones = [CYAN if q == "C" else colour(q, r + n // 2) if q != "." else None for n, q in enumerate(quad)]
            kinds = sorted({q for q in quad if q != "."}, key=lambda q: -quad.count(q))
            if not kinds:
                row.append(BLANK)
            elif len(kinds) > 1 and "." not in quad:  # full: the main shape on the other
                main = [t for t, q in zip(tones, quad) if q == kinds[0]]
                rest = [t for t, q in zip(tones, quad) if q != kinds[0]]
                row.append((QUAD[sum(1 << n for n, q in enumerate(quad) if q == kinds[0])], average(main), average(rest)))
            else:
                row.append((QUAD[sum(1 << n for n, q in enumerate(quad) if q != ".")], average([t for t in tones if t]), None))
        rows.append(row)
    return rows


def ramp(stops, t):
    t = max(0.0, min(1.0, t)) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    return tuple(round(a + (b - a) * (t - i)) for a, b in zip(stops[i], stops[i + 1]))


def average(colours):
    return tuple(round(sum(c[k] for c in colours) / len(colours)) for k in range(3))


def labelled(info: list, width: int) -> list:
    return [text(f"{label:<9}", GREY) + text(value[:width - 9], WHITE) for label, value in info]


def header(info: list, cols: int) -> list:
    """Six rows: the small logo at the left, the facts beside it."""
    lines = [text("Vibecode", CYAN) + text(".md", MAGENTA)] + labelled(info, max(20, cols - 32))
    lines = (lines + [[]] * 6)[:6]
    return [pad(logo, 32) + line for logo, line in zip(small_logo(), lines)]


def boot_text(info: list, have: dict) -> list:
    """Style b's left block: the logo, then what the machine really has."""
    rows = small_logo()
    rows = [row[:BLOCK] for row in rows] + [[]]
    rows += [text("vibecode.md BIOS", CYAN), []] + labelled(info, BLOCK - 1) + [[]]
    for env, version in have.items():
        head = f"Detecting {env} ".ljust(21, ".") + " "
        rows.append(text(head, GREY) + text("ok" if version else "no", COLOUR[env] if version else MAGENTA))
    return rows


def ago(used) -> str:
    if used is None:
        return "-"
    s = time.time() - used
    if s < 3600:
        return f"{max(1, int(s // 60))} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    days = int(s // 86400)
    if days < 31:
        return f"{days} day{'s' if days > 1 else ''} ago"
    return datetime.date.fromtimestamp(used).isoformat()


def frame(title: str, lines: list, keys: str, inner: int, height: int) -> list:
    """The retro box, `height` rows inside, so one step can replace the other in place."""
    def edge(left, label, right):
        label = label[:inner - 1]
        return text(left + "═", PURPLE) + text(label, PINK) + text("═" * (inner - 1 - len(label)) + right, PURPLE)

    body = [text("║", PURPLE) + pad(lines[i] if i < len(lines) else [], inner) + text("║", PURPLE)
            for i in range(height)]
    return [edge("╔", title, "╗")] + body + [edge("╚", keys, "╝")]


def entry(on: bool, number: int, parts: list, bar: tuple, inner: int) -> list:
    """One choice; `parts` are (text, colour), the chosen one a bright bar."""
    back = bar if on else None
    line = text(f" {'►' if on else ' '} {number}  ", DARK if on else GREY, back)
    for string, colour in parts:
        line += text(string, DARK if on else colour, back)
    return (line + text(" " * inner, None, back))[:inner]


def column(value: str, width: int) -> str:
    return value[:width - 1].ljust(width)


def project_menu(projects: list, chosen: int, inner: int, shown: int, height: int, keys: str = "") -> list:
    """Step 1. `projects`: dicts of name, branch, env, used (a timestamp or None) and base."""
    first = max(0, min(chosen - shown + 1, len(projects) - shown))
    lines = []
    for index in range(first, min(first + shown, len(projects))):
        row = projects[index]
        if row["base"]:
            parts = [(column(clean(row["name"]), 14), WHITE), (column(clean(row["branch"] or "-"), 16), GREY),
                     (column(row["env"] or "-", 10), COLOUR.get(row["env"], GREY)), (ago(row["used"]), GREY)]
        else:
            parts = [(column(clean(row["name"]), 14), WHITE), ("not set up yet", MAGENTA)]
        bar = COLOUR.get(row["env"], CYAN) if row["base"] else MAGENTA
        lines.append(entry(index == chosen, index + 1, parts, bar, inner))
    more = ("  ▲" if first else "") + ("  ▼" if first + shown < len(projects) else "")
    keys = keys or f" ↑↓ or number · Enter next · Esc quit{more} "
    return frame(" SELECT YOUR PROJECT ", lines, keys, inner, height)


def cli_menu(have: dict, install: dict, chosen: str, project: str, inner: int, height: int, keys: str = "") -> list:
    """Step 2: the launcher's CLIs in its order. `have`: name to version, None when missing."""
    lines = [entry(env == chosen, number, [(f"{env:<11}", COLOUR[env]),
                                           (have[env] or "missing: " + install[env], GREY)], COLOUR[env], inner)
             for number, env in enumerate(have, 1)]
    keys = keys or " ↑↓ or 1-3 · Enter start · Esc back "
    return frame(f" SELECT YOUR CLI · {clean(project)} ", lines, keys, inner, height)


def sample_rows(folder: pathlib.Path, has_base: bool) -> list:
    """The preview's projects: this folder as it is, then two made-up ones."""
    now = time.time()
    try:
        seat = folder / ".work/seat.json"
        env, used = json.loads(seat.read_text(encoding="utf-8"))["env"], seat.stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        env, used = "", None
    here = {"name": folder.name or "/", "branch": branch_of(folder), "env": env, "used": used, "base": has_base}
    made = [{"name": "my-app", "branch": "main", "env": "claude", "used": now - 7200, "base": True},
            {"name": "web-shop", "branch": "feat/cart", "env": "pi", "used": now - 3 * 86400, "base": True}]
    return [here] + made if has_base else made + [here]


def layout(style: str, cols: int, lines: int, size: str = "") -> tuple:
    """(style, picture size) that fits, the menu always staying on screen; "" is no picture."""
    if size:
        return "a", size if size != "line" else ""
    if style == "b" and cols >= BLOCK + 90 and lines >= 25:
        return "b", "side"
    if cols >= 116 and lines >= 30:
        return "a", "full"
    return "a", "compact" if cols >= 78 and lines >= 24 else ""


def logo_ends() -> tuple:
    """(foot, crown edge) of the small logo, as (column, row) cells: where the stream may end."""
    trunk = [x for x in range(len(LOGO[-1])) if LOGO[-1][x] in "ts"]
    crowns = [x for line in LOGO[:5] for x, ink in enumerate(line) if ink == "L"]
    return (sum(trunk) / len(trunk) / 2, len(LOGO) / 2 + .3), ((max(crowns) + 1) / 2 + .8, 1.2)


def stream(rows: list, start: tuple, end: tuple, bow: float, count: int = 420) -> list:
    """The V's break turning into the logo: chips from `start` to `end` (column, row), rising first, then bowed
    `bow` columns toward the logo. Big and dense at the break, few and small on the way, gathering at the logo.
    Each chip has a cell of its own, on the way no two share an edge, and only blank cells take one."""
    rng = random.Random(23)
    (x0, y0), (x1, y1) = start, end
    y0 -= .7  # a dark gap between the break and its first chips
    cx, cy = x0 + bow, y1
    rows = [list(row) for row in rows]
    taken = set()
    for _ in range(count):
        t = rng.random()
        if rng.random() > .1 + 1.2 * (1 - t) ** 3 + 1.1 * t ** 5:
            continue
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
        spread = .6 + 2.2 * (1 - abs(2 * t - 1))  # wide on the way, narrow where it leaves and where it gathers
        c, r = round(x + rng.uniform(-spread, spread)), round(y + rng.uniform(-.45, .45) * (.4 + spread / 2))
        apart = {(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)} if .3 < t < .85 else set()  # loose on the way
        if not (0 <= r < len(rows) and 0 <= c < 400) or ({(r, c)} | apart) & taken:
            continue
        rows[r] += [BLANK] * (c + 1 - len(rows[r]))
        if rows[r][c][0:2] != (" ", None):
            continue
        taken.add((r, c))
        glyphs = "▛▜▙▟▀▄" if t < .12 else "▀▄▌▐▚▞" if t < .3 else "▘▝▖▗" if t < .5 else "·▪" if t < .8 else "▘▝▖▗▪"
        tone = ramp((ramp(STREAM, t), DARK), .15 * (1 - abs(2 * t - 1)))
        rows[r][c] = (rng.choice(glyphs), tone, rows[r][c][2])
    return rows


def body(style: str, size: str, info: list, have: dict, cols: int) -> list:
    """Every row above the menu; with a picture, the stream from the V's break into the logo."""
    if style == "b":
        left = boot_text(info, have)
        rows = [pad(left[r] if r < len(left) else [], BLOCK) + row for r, row in enumerate(cells_of(size))]
        col, row = load("start_art_cells").BREAK[size]
        return stream(rows, (BLOCK + col, row), logo_ends()[1], 0)
    rows = header(info, cols) + (cells_of(size) if size else [])
    if not size:
        return rows
    col, row = load("start_art_cells").BREAK[size]
    return stream(rows, (col, 6 + row), logo_ends()[0], 1)


def sgr(colour: tuple, layer: int, truecolor: bool) -> str:
    if truecolor:
        return f"{layer};2;{colour[0]};{colour[1]};{colour[2]}"
    r, g, b = (0 if c < 48 else 1 if c < 115 else (c - 35) // 40 for c in colour)
    return f"{layer};5;{16 + 36 * r + 6 * g + b}"


def paint(row: list, truecolor: bool, plain: bool = False) -> str:
    """One row as ANSI text (`plain`: no escapes), its trailing blanks dropped."""
    while row and row[-1][0] == " " and not row[-1][2]:
        row = row[:-1]
    if plain:
        return "".join(ch for ch, _, _ in row)
    out, now = [], (None, None)
    for ch, fg, bg in row:
        want = (fg if ch != " " else now[0], bg)
        if want != now:
            codes = ["0"] + ([sgr(want[0], 38, truecolor)] if want[0] else [])
            codes += [sgr(bg, 48, truecolor)] if bg else []
            out.append(f"\x1b[{';'.join(codes)}m")
            now = want
        out.append(ch)
    return "".join(out) + ("\x1b[0m" if now != (None, None) else "")


def has_truecolor(env) -> bool:
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION"):
        return True
    if env.get("TERM_PROGRAM") in ("iTerm.app", "vscode", "WezTerm", "ghostty"):
        return True
    return os.name == "nt" or any(x in env.get("TERM", "") for x in ("direct", "kitty"))


def enable_ansi(stream) -> bool:
    """Windows consoles read escapes only after ENABLE_VIRTUAL_TERMINAL_PROCESSING."""
    if os.name != "nt" or not stream.isatty():
        return True
    import ctypes, msvcrt
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    mode = ctypes.c_uint32()
    return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4))


def write(stream, rows: list, env, end: str = "\n") -> None:
    plain = bool(env.get("NO_COLOR"))
    out = "\n".join(paint(row, has_truecolor(env), plain) for row in rows) + end
    try:
        out.encode(stream.encoding or "ascii")
        fits = plain or enable_ansi(stream)
    except (UnicodeError, LookupError):
        fits = False
    stream.write(out if fits else "Vibecode.md\n")
    stream.flush()


def pressed() -> str:
    """One key of a terminal: up, down, enter, esc or the character."""
    if os.name == "nt":
        import msvcrt
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
    else:
        import termios, tty
        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            key = os.read(fd, 8).decode("utf-8", "replace")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        if key in ("\x1b[A", "\x1bOA"):
            return "up"
        if key in ("\x1b[B", "\x1bOB"):
            return "down"
    return {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x03": "esc"}.get(key, key)


def choose(count: int, at: int, read, redraw) -> int | None:
    """Arrows move, a number picks at once, Enter takes the chosen, Esc is None."""
    while True:
        try:
            key = read()
        except (KeyboardInterrupt, EOFError):
            return None
        if key == "esc":
            return None
        if key == "enter":
            return at
        if key.isdigit() and 1 <= int(key) <= count:
            redraw(int(key) - 1)
            return int(key) - 1
        if key in ("up", "down"):
            at = (at + (1 if key == "down" else -1)) % count
            redraw(at)


def two_steps(projects: list, envs: list, preset, read, draw) -> tuple | None:
    """The project, then the CLI; Esc in step 2 goes back. `preset(row)`: its CLI; `draw(step, at, row)`."""
    at = 0
    while True:
        draw(1, at, None)
        seen = [at]

        def moved(index):
            seen[0] = index
            draw(1, index, None)

        at = choose(len(projects), at, read, moved)
        if at is None:
            return None
        row = projects[at]
        start = envs.index(preset(row))
        draw(2, start, row)
        picked = choose(len(envs), start, read, lambda index: draw(2, index, row))
        if picked is not None:
            return row, envs[picked]


def wanted(stream, env) -> bool:
    """Only a person at a terminal sees it."""
    if env.get("VIBECODE_ART", "").lower() in ("0", "off", "no") or env.get("NO_COLOR") or env.get("CI"):
        return False
    return env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty()


def show(folder=None, engine: str = None, stream=None, env=None) -> None:
    """The start's call: draws the logo and picture when `wanted`; no failure here may stop the start."""
    try:
        stream, env = stream or sys.stdout, os.environ if env is None else env
        if wanted(stream, env):
            cols, lines = shutil.get_terminal_size()
            style, size = layout(STYLE, cols, lines)
            write(stream, body(style, size, facts(folder, engine), {}, cols), env)
    except Exception:  # decoration only
        pass


def preview(style: str, size: str, folder: pathlib.Path, stream, env) -> None:
    """The whole screen with the launcher's own CLI list and default; a pick starts nothing."""
    cli = load("vibecode_cli")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        have = dict(zip(cli.ENVS, pool.map(cli.version_of, cli.ENVS)))
    default = cli.default_env(folder, have)
    projects = sample_rows(folder, cli.deployed(folder))
    cols, lines = shutil.get_terminal_size()
    style, size = layout(style, cols, lines, size)
    plain = bool(env.get("NO_COLOR"))
    live = not plain and env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty()
    top = header(facts(folder), cols) if plain else body(style, size, facts(folder), have, cols)

    values = [have[e] or "missing: " + cli.INSTALL[e] for e in have]
    inner = min(cols - 2, max(58, max(map(len, values)) + 20))
    shown = max(1, min(SHOWN, len(projects), lines - len(top) - 2))
    height = max(shown, len(have))
    width = BLOCK + 90 if style == "b" else 116 if size == "full" else 78 if size == "compact" else cols
    indent = [BLANK] * max(0, (min(width, cols) - inner - 2) // 2)

    def preset(row):
        return row["env"] if have.get(row["env"]) else default

    def box(step, at, row):
        if step == 1:
            keys = "" if live else f" default: {projects[at]['name']} "
            rows = project_menu(projects, at, inner, shown, height, keys)
        else:
            keys = "" if live else f" default: {list(have)[at]} "
            rows = cli_menu(have, cli.INSTALL, list(have)[at], row["name"], inner, height, keys)
        return [indent + line for line in rows]

    if not live:
        write(stream, top + box(1, 0, None), env)
        return
    drawn = []

    def draw(step, at, row):
        # no newline after the last row: a window of exactly this height keeps its top row
        if drawn:
            stream.write(f"\x1b[{height + 1}A\r")
            write(stream, box(step, at, row), env, end="")
        else:
            write(stream, top + box(step, at, row), env, end="")
            drawn.append(True)

    picked = two_steps(projects, list(have), preset, pressed, draw)
    stream.write("\n")
    if picked is None:
        stream.write("nothing started\n")
        return
    row, chosen = picked
    if not have[chosen]:
        stream.write(f"{chosen} is missing (`{chosen} --version` does not run); get it: {cli.INSTALL[chosen]}\n")
    else:
        stream.write(f"preview only: vibecode would now start {chosen} in {clean(row['name'])}\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    asked = dict(zip(args[::2], args[1::2]))
    bad = len(args) % 2 or set(asked) - {"--size", "--style"}
    if bad or asked.get("--size", "full") not in ("full", "compact", "line") or asked.get("--style", "a") not in ("a", "b"):
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="strict", encoding="utf-8")
    preview(asked.get("--style", STYLE), asked.get("--size", ""), pathlib.Path.cwd(), sys.stdout, os.environ)
