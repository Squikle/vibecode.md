"""The kit is a project of its own: no file of it holds an address its code does not call or install from. A new one gets
a line in KEPT, with the file that calls it. Not `gate/hosts.py`: that is about the machines a gate runs on."""
import re
import unittest

import common

KEPT = {  # {a host outside this machine: the files that may name it}
    "a.com": ("guard/tests/test_outside.py",),  # made up: the guard is asked about it, nothing calls it
    "localhost.a.com": ("guard/tests/test_outside.py",),
}
MINE = re.compile(r"localhost|127\.0\.0\.1|\[::1\]|(.+\.)?example(\.\w+)?")  # this machine, and names nobody can own
HOST = re.compile(r"://(?:[^\s/@\"'`<>]*@)?(\[[\da-f:]+\]|\w[\w-]*(?:\.[\w-]+)+|localhost\b)"
                  r"|(?<![\w.@/-])((?:[a-z\d-]+\.)+(?:com|org|net|dev|ai))\b", re.I)


def hosts(text):
    return {(url or bare).lower() for url, bare in HOST.findall(text)}


class Hosts(unittest.TestCase):
    def test_each_address_is_one_the_kit_calls(self):
        found, read = {}, 0
        for path in sorted(p for p in common.HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            name, read = path.relative_to(common.HERE).as_posix(), read + 1
            for host in hosts(path.read_bytes().decode("utf-8", "replace")) if name != "tests/test_hosts.py" else ():
                if not MINE.fullmatch(host):
                    found.setdefault(host, []).append(name)
        self.assertGreater(read, 50)
        self.assertEqual({h: files for h, files in found.items() if not set(files) <= set(KEPT.get(h, ()))}, {})
        self.assertEqual(set(KEPT) - set(found), set(), "nothing names these any more: take them out of KEPT")

    def test_what_counts_as_an_address(self):
        for text, want in (("see https://docs.vendor.com/x", "docs.vendor.com"), ("pip install vendor.ai", "vendor.ai"),
                           ("git clone ssh://git@vendor.org:22/a", "vendor.org"), ("ws://10.1.2.3:80", "10.1.2.3"),
                           ("(vendor.net/kit)", "vendor.net"), ("common.py and kit.json", None), ("re.compile(r'://')", None)):
            with self.subTest(text=text):
                self.assertEqual(hosts(text), {want} if want else set())
        for host in ("localhost", "127.0.0.1", "[::1]", "x.example", "example.com"):
            with self.subTest(host=host):
                self.assertTrue(MINE.fullmatch(host))


if __name__ == "__main__":
    unittest.main()
