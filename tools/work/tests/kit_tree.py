"""`WORK`: the folder of the tools under test, `tools/work`, this folder's parent: the kit's root copy (deployed by its
own templates, held equal to them by `skills/vibecode/scripts/tests/test_self_deploy.py`), always's tools beside
team's as a deployed project has them."""
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
