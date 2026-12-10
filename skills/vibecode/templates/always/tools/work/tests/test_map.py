"""`tools/work/map.py`: a file's outline with line numbers, a folder's exports, `--find`, on files written in the test.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MAP = Path(__file__).resolve().parents[1] / "map.py"
TS = """import { x } from "./x";

export interface Deps {
  load(id: string): void;
  name: string;
}

const SHARED = ["a"];

export class Frame {
  private readonly n = 1;
  constructor(private d: Deps) {}
  async start(): Promise<void> {
    if (this.n) return;
  }
  private follow<T>(s: T): void {}
}

export function frameDebug() {
  return { ghosts() {} };
}
"""
PY = '''"""A module."""
LIMIT = 3
_hidden = 1


class Store:
    def __init__(self):
        pass

    async def read(self):
        pass


def _helper():
    pass
'''


def run(*args, cwd):
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(MAP), *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", timeout=30)


class Map(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, files):
        for name, text in files:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8", newline="\n")

    def test_a_file_is_outlined_with_its_line_numbers(self):
        for name, text, expected in (
                ("frame.ts", TS, ["frame.ts: 21 lines", "    3  interface Deps", "    4    load", "    8  const SHARED",
                                  "   10  class Frame", "   12    constructor", "   13    start", "   16    follow",
                                  "   19  function frameDebug"]),
                ("store.py", PY, ["store.py: 15 lines", "    2  const LIMIT", "    6  class Store", "    7    __init__",
                                  "   10    read", "   14  def _helper"])):
            with self.subTest(name):
                self.put([(name, text)])
                done = run(name, cwd=self.root)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.splitlines(), expected)

    def test_a_folder_lists_each_source_file_with_its_exports_and_leaves_tests_out(self):
        self.put([("frame.ts", TS), ("store.py", PY), ("frame.test.ts", TS), ("node_modules/x.ts", TS)])
        done = run(str(self.root), cwd=self.root)
        self.assertEqual(done.stdout.splitlines(), ["frame.ts 21: Deps, Frame, frameDebug", "store.py 15: LIMIT, Store"])

    def test_find_names_each_symbols_file_line_and_declaration_and_says_when_one_is_unknown(self):
        long_ts = TS + "\nexport function wide(\n  a: number,\n  b: string,\n): void {}\n"
        self.put([("src/frame.ts", long_ts), ("tools/docs/store.py", PY), ("node_modules/x.ts", TS)])
        done = run("--find", "Frame", "start", "Store.read", "wide", "LIMIT", "Fram", "nope", cwd=self.root)
        self.assertEqual(done.returncode, 1, done.stderr)                  # a symbol was not found
        self.assertEqual(done.stdout.splitlines(), [
            "src/frame.ts:10  export class Frame {",
            "src/frame.ts:13  (Frame) async start(): Promise<void> {",
            "tools/docs/store.py:10  (Store) async def read(self):",
            "src/frame.ts:23  export function wide( a: number, b: string, ): void {}",
            "tools/docs/store.py:2  LIMIT = 3",
            "Fram: not found (close: Frame, frameDebug)",
            "nope: not found",
        ])


if __name__ == "__main__":
    unittest.main()
