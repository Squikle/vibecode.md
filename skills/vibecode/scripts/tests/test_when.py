"""Each `fromisoformat` caller's `when`: on 3.10 it reads what 3.11 does (a `Z` suffix, a fraction of any length), and
a plugin's or a CLI's caller turns a bad value into its named fallback. The kit's floor is 3.10: run this there too."""
import contextlib
import datetime
import importlib.util
import io
import itertools
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
FILES = {"kmap_found": "always/tools/kmap/kmap_found.py", "tour": "always/tools/work/tour.py",
         "tokens_since": "always/tools/work/tokens-since.py", "pacer": "opencode-global/plugins/pacer/pacer.py"}
sys.path.insert(0, str(TEMPLATES / "always/tools/kmap"))  # kmap_found imports kmap_parse


def load(name):
    spec = importlib.util.spec_from_file_location(f"when_{name}", TEMPLATES / FILES[name])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MODS = {name: load(name) for name in FILES}
AT = datetime.datetime(2026, 11, 24, 19, 50, tzinfo=datetime.timezone.utc).timestamp()
CASES = (("2026-11-24T19:50:00Z", AT), ("2026-11-24T19:50:00+00:00", AT),
         ("2026-11-24T19:50:00.226650+00:00", AT + 0.22665), ("2026-11-24T19:50:00.2266+00:00", AT + 0.2266),
         ("2026-11-24T19:50:00.5Z", AT + 0.5), ("soon", ValueError))


class When(unittest.TestCase):
    def test_each_when_reads_z_offsets_and_fractions_and_refuses_garbage(self):
        for (name, mod), (text, want) in itertools.product(MODS.items(), CASES):
            with self.subTest(module=name, text=text):
                if want is ValueError:
                    self.assertRaises(ValueError, mod.when, text)
                else:
                    self.assertAlmostEqual(mod.when(text).timestamp(), want, places=5)

    def test_a_bad_value_gets_its_named_fallback(self):
        err = io.StringIO()
        # no opencode on PATH: the `--since` check runs first, so its message comes, never NO_OPENCODE
        with contextlib.redirect_stderr(err), mock.patch.object(MODS["tokens_since"].oc_cli, "which", return_value=None):
            code = MODS["tokens_since"].main(["--since", "soon", "a=b"])
        for case, got, want in (("kmap epoch: 0.0", MODS["kmap_found"].epoch("soon"), 0.0),
                                ("kmap epoch: a Z", MODS["kmap_found"].epoch("2026-11-24T19:50:00Z"), AT),
                                ("pacer reset: None", MODS["pacer"].reset_at("soon"), None),
                                ("pacer reset: not a string", MODS["pacer"].reset_at(7), None),
                                ("pacer reset: a Z", MODS["pacer"].reset_at("2026-11-24T19:50:00Z"), AT),
                                ("tokens-since: exit 2", code, 2)):
            with self.subTest(case=case):
                self.assertEqual(got, want)
        self.assertIn("--since 'soon': not an ISO time", err.getvalue())

    def test_pacer_usage_reads_a_z_reset_and_drops_a_bad_one(self):
        """`usage()`'s `five_hour`/`seven_day` limits: the line that crashed on 3.10 (`fromisoformat` on the API's `Z`)."""
        body = {"five_hour": {"utilization": 5, "resets_at": "2026-11-24T19:50:00Z"}, "seven_day": {"resets_at": "soon"}}
        pacer = MODS["pacer"]
        with mock.patch.object(pacer, "token", return_value="t"), \
                mock.patch.object(pacer.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(body).encode())):
            u, err = pacer.usage()
        self.assertIsNone(err)
        self.assertEqual(u["h5"], {"pct": 5.0, "reset": AT})
        self.assertIsNone(u["d7"]["reset"])


if __name__ == "__main__":
    unittest.main()
