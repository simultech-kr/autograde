"""Check the closed set of allowed differences from the source Mac app."""
from pathlib import Path
import sys
import pytest

if sys.version_info < (3, 11):
    pytest.skip("Mac packaging uses hashlib.file_digest", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_compact_mac as view
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("mistake", [None, "add", "remove", "change", "replace", "retained", "relabel"])
def test_only_expected_changes_allowed(mistake):
    c = view.compact
    original = {view.LAUNCHER: "old", view.SEAL: "old", "Contents/Info.plist": "old",
                "Contents/course": "lesson", c.MODULES + "kept": "run", c.MODULES + "omit": "dev"}
    current = {view.LAUNCHER: "new", view.SEAL: "new", "Contents/Info.plist": "new",
               "Contents/course": "lesson", c.MODULES+"kept": "run",
               c.RES+c.SCOPE: "scope", c.RES+"Notices.html": "license", c.RES+"QuizBrief.html": "guide"}
    if mistake is None:
        result = view.compare(original, current, {"kept"})
        assert (result["unchanged"], result["excluded"]) == (2, 1)
        return
    if mistake == "add":
        current["file"] = "extra"
    if mistake == "remove":
        del current["Contents/course"]
    if mistake == "change":
        current["Contents/course"] = "private"
    if mistake == "replace":
        current[c.MODULES+"kept"] = "edited"
    if mistake == "retained":
        current[c.MODULES+"omit"] = "dev"
    if mistake == "relabel":
        current[view.LAUNCHER] = "old"
    with pytest.raises(ValueError):
        view.compare(original, current, {"kept"})


def test_package_respects_scopes():
    assert view.package("@next/env/dist/index.js") == "@next/env"
    assert view.package("next/dist/compiled/client-only/index.js") == "next"
