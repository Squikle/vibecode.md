"""The review pack's pages (`review-pack.py`): at most `cap` characters each, `pack.md`, `pack-2.md`, ...; a diff
runs on over a page's end, a line longer than `LINE` is cut."""

LINE = 1_000  # a longer diff line is cut
PAGES = "\x00pages\x00"  # filled in once the pages are counted


class Pages:
    """The pack in pages of at most `cap` characters: `pack.md`, `pack-2.md`, ...; a diff runs on over a page's end."""

    def __init__(self, cap: int, title: str):
        self.cap, self.title, self.pages, self.size = cap - 120, title, [[]], [0]  # 120: room for the filled names

    def room(self) -> int:
        return self.cap - self.size[-1]

    def put(self, line: str) -> None:
        line = line if len(line) <= LINE else line[: LINE - 10] + " ... (cut)"
        self.pages[-1].append(line)
        self.size[-1] += len(line) + 1

    def turn(self) -> None:
        self.pages.append([])
        self.size.append(0)
        self.put(f"# {self.title}, page {len(self.pages)} of {PAGES} (after the one before it)")

    def lines(self, parts: list[str]) -> None:
        """Each part's lines (a diffstat or a report's part is many: only a single line is cut at `LINE`)."""
        for line in (line for part in parts for line in part.split("\n")):
            if len(line) + 1 > self.room():
                self.turn()
            self.put(line)

    def diff(self, head: str, lines: list[str], whole: bool = False, reserve: int = 0) -> bool:
        """One file's diff; `whole` (the tests and docs) only where it fits in the page's room with `reserve` to
        spare, else False."""
        need = len(head) + 20 + sum(min(len(l), LINE) + 1 for l in lines)
        if whole and need + reserve > self.room():
            return False
        if need > self.room() and self.room() < len(head) + 400:  # a long one starts on a new page, not on a scrap
            self.turn()
        for line in ["", head, "````diff"]:
            self.put(line)
        for line in lines:
            if min(len(line), LINE) + 8 > self.room():
                self.put("````")
                self.turn()
                for more in ["", f"{head} (continued)", "````diff"]:
                    self.put(more)
            self.put(line)
        self.put("````")
        return True

    def texts(self) -> list[str]:
        names = f"{len(self.pages)} page{'s' if len(self.pages) > 1 else ''}" + (
            f" (`pack.md`, then `pack-2.md` .. `pack-{len(self.pages)}.md` beside it)" if len(self.pages) > 1 else "")
        return ["\n".join(p).replace(PAGES, names if i == 0 else str(len(self.pages))) + "\n"
                for i, p in enumerate(self.pages)]


def page_name(n: int) -> str:
    return "pack.md" if n == 1 else f"pack-{n}.md"
