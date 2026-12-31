"""The offline instructor example is consistent with the displayed Python and signed-off trials."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
from pathlib import Path
import re

import pytest

from scripts import build_quiz_faculty as deck, build_quiz_room as room


def test_shared_teaching_screen_has_no_external_files_or_remote_actions():
    page = deck.faculty(deck.measurements()).decode()
    assert page.count('src="data:image/png;base64,') == 6
    assert all(x.startswith("#") for x in re.findall('href="([^"]*)"', page))
    assert "START.html" not in page and '<form' not in page and 'unsafe-inline' not in page
    assert "시험 결과 준비 중" not in page
    for key in ("script", "style"):
        source, = re.findall(f"<{key}>(.*?)</{key}>", page, flags=re.S)
        pin = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{key}-src 'sha256-{pin}'" in page
    assert page.count('<th scope="row">') == 4
    assert 'style-src' in page and "default-src 'none'" in page


@pytest.mark.parametrize("values,attempt,correction", [
    ([71, 72, 69, 70, 70, 75], 5, 3), ([71, 72, 70, 70, 70, 75], 6, 6),
    ([70], 1, 1), ([69, 68], 0, 0), ([75, 71, 69, 73], 3, 2)
])
def test_displayed_snippets_implement_the_two_different_rules(values, attempt, correction):
    page = deck.tour.walkthrough()
    # Only reviewed, digest-pinned snippets shipped with this project's instructor kit.
    for key, expected in (("attempt", attempt), ("revision", correction)):
        code, = re.findall(f'<textarea id="{key}"[^>]*>(.*?)</textarea>', page, re.S)
        namespace = {}
        exec("def longest_streak(scores):\n" + unescape(code),
             {"__builtins__": {"max": max}, "THRESHOLD": 70}, namespace)
        assert namespace["longest_streak"](values) == expected


def test_both_official_boot_pairs_required():
    base = Path(room.__file__).resolve().parent / "distribution_inputs/classroom-4944"
    with pytest.raises(ValueError, match="작업자"):
        room.measurement_page([base / "workers8"])
    runs = [base / "workers8", base / "workers4"]
    assert room.measurement_page(runs) == room.measurement_page(runs[::-1])
