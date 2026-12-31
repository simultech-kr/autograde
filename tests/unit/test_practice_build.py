"""A truncated or skipped TAP run cannot be used to sign off a web build."""
import sys

import pytest

if sys.platform not in {"linux", "darwin"}:
    pytest.skip("POSIX packaging checks", allow_module_level=True)

from tests.isolated import check_practice_build as verifier


TAP = """TAP version 13
1..666
# tests 666
# suites 0
# pass 666
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms 24487.023166
"""


def test_passed():
    assert verifier.results(TAP)["pass"] == 666


@pytest.mark.parametrize("bad", [TAP.replace("666", "665"), TAP + "# pass 666\n", "",
                                 TAP.replace("# skipped 0\n", ""), TAP.replace("# cancelled 0", "# cancelled 3"),
                                 TAP.replace("# skipped 0", "# skipped 1"), TAP.replace("# pass 666", "# pass 665"),
                                 TAP.replace("# todo 0", "# todo 1"), TAP.replace("# fail 0", "# fail 1")])
def test_reject_incomplete_report(bad):
    with pytest.raises(ValueError):
        verifier.results(bad)
