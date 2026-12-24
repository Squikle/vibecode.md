"""The page that `kit pack` writes: no longer than `cap` characters, but for what must be on it, and what did not fit is named on it with
the command that shows it."""
LINE = 1_000  # characters of one line; the rest of it is cut
ROW = 160  # room kept for the line that says how much was left out


class Paper:
    def __init__(self, cap):
        self.cap, self.out, self.size, self.over = cap, [], 0, 0

    def room(self):
        return self.cap - self.size

    def put(self, line):
        self.out.append(short(line))
        self.size += len(self.out[-1]) + 1

    def section(self, title, lines, how, most=None, keep=0):
        """A heading and its lines, as many as fit in `most` characters with `keep` left free behind them; then how to see the others."""
        lines = [x for line in lines for x in line.split("\n")]
        end = max(self.room() - keep if most is None else min(self.room() - keep, most), 0)
        need = [len(short(x)) + 1 for x in lines]
        self.put(""), self.put(f"## {title}")
        end -= len(title) + 5
        if sum(need) <= end:
            taken = len(lines)
        else:
            taken, end = 0, end - ROW
            while taken < len(lines) and need[taken] <= end:
                end -= need[taken]
                taken += 1
        for line in lines[:taken]:
            self.put(line)
        if taken < len(lines):
            self.put(f"({len(lines) - taken} more lines left out: {how})")

    def diff(self, head, lines, keep=0, must=False):
        """One file's diff, whole or not at all: False when it does not fit with `keep` left free behind it. One that `must` be there
        goes in with its long lines uncut, and does not count against the limit."""
        block = ["", head, "````diff", *lines, "````"]
        need = sum(len(x if must else short(x)) + 1 for x in block)
        if must:
            self.cap += need
            self.over += need
        elif need + keep > self.room():
            return False
        self.out += block if must else map(short, block)
        self.size += need
        return True

    def text(self):
        return "\n".join(self.out) + "\n"


def short(line):
    return line if len(line) <= LINE else line[:LINE - 30] + f" ... ({len(line) - LINE + 30} characters cut)"
