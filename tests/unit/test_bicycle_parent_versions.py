"""Version relationships stay separate from unconfirmed standalone versions."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import bicycle_parent_versions as parent
finally:
    sys.path.pop(0)


@pytest.fixture(scope="module")
def inputs():
    output = ROOT.parent / "output"
    review = Path(os.environ.get("AUTOGRADE_TEST_PARENT_REVIEW",
                                 output / "Autograde-Python-Delivery-Review-1.10-R10.49.41"))
    reference = output / "Autograde-Python-Review-R10.49.32"
    if not review.is_dir() or not reference.is_dir():
        pytest.skip("Requires reviewed .41 and .32 originals")
    return review, reference


def test_offline_joins_are_exact_and_do_not_upgrade_unknowns(inputs, tmp_path):
    rows, _, _ = parent.resolve(*inputs)
    assert len(rows) == 15 and len({r["name"] for r, *_ in rows}) == 8
    assert all(not row["version"] and not prior["version"] for row, _, prior, *_ in rows)
    python = {p["id"] for _, p, *_ in rows if p["name"] == "CPython"}
    assert python == {"part-0002", "part-0418"}
    data = parent.render(*inputs)
    assert data == parent.render(*inputs)
    text = data.decode()
    assert text.count("| 미확인 |") == 15 and text.count("**후속 확인**") == 8
    assert "판매·재배포 미승인" in text and "독립 버전이 새로 확인된 항목은 0건" in text
    for row, host, prior, kind, source in rows:
        assert all(token in text for token in [row["id"], row["evidence"], prior["code"], host["id"],
                                               host["version"], source, kind, prior["remaining"]])
    target = tmp_path.resolve() / "검토.md"
    assert parent.publish(target, data) == sha256(target.read_bytes()).hexdigest()


@pytest.mark.parametrize("change", ["duplicate", "source", "wrong-host", "host-version", "promote", "prior"])
def test_changed_unconfirmed_rows_refused(inputs, change):
    review, base = inputs
    components = json.loads((review / "review.json").read_bytes())["components"]
    history = json.loads((base / "review.json").read_bytes())["rows"]
    row = next(r for r in components if r["id"] == "part-0417")
    host = next(r for r in components if r["id"] == "part-0418")
    prior = next(r for r in history if r["name"] == row["name"])
    if change == "duplicate":
        history.append(deepcopy(prior))
    elif change == "source":
        row["evidence"] = "1" * 64
    elif change == "wrong-host":
        host["group"] = "mac-grader"
    elif change == "host-version":
        host["version"] = ""
    elif change == "promote":
        row["version"] = host["version"]
    else:
        prior["version"] = "comparison"
    with pytest.raises(ValueError):
        parent.relate(components, history)


def test_rejects_untrusted_manifests_before_parsing(tmp_path):
    (tmp_path / "SHA256SUMS").write_text("")
    (tmp_path / "review.json").write_text("not JSON")
    with pytest.raises(ValueError, match="SHA256SUMS"):
        parent.resolve(tmp_path, tmp_path)


def test_rejects_writing_over_report_or_unapproved_extension(tmp_path):
    path = tmp_path.resolve() / "review.md"
    parent.publish(path, b"original")
    for dest in (path, path.with_suffix(".py")):
        with pytest.raises(ValueError):
            parent.publish(dest, b"changed")
    assert path.read_bytes() == b"original"
