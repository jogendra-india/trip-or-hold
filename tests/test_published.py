"""What the README claims must be what the result files say, and the files must play back."""

import glob
import re
from pathlib import Path

import pytest

from triporhold.results import load, table, verify

ROOT = Path(__file__).parent.parent
FILES = sorted(glob.glob(str(ROOT / "results" / "*.jsonl")))


@pytest.mark.parametrize("path", FILES, ids=lambda p: Path(p).stem)
def test_result_file_plays_back(path):
    assert verify(path) == []
    assert not [r for r in load(path)[1].values() if "error" in r]


def test_readme_table_matches_the_files():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    shown = re.search(r"<!-- table -->\n(.*?)\n<!-- /table -->", text, re.S).group(1)
    for path in FILES:
        settings, rows = load(path)
        line = table([(settings["operator"], rows.values())]).splitlines()[-1]
        assert line in shown
