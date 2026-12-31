"""In-memory formatting and negative cases. These are not field measurement records."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX offline operator console", allow_module_level=True)

from scripts import build_field_engine as build
from scripts.portal_installer import field_compare as tool

PIN = sha256(build.bundle()).hexdigest()
BASE = Path(__file__).resolve().parents[2] / "docs/testing/assets/seat116/arm64"


def synthetic(directory):
    directory.mkdir()
    data = json.loads((BASE / "standard/summary.json").read_bytes())
    data["engine_sha256"] = PIN
    data["trial"]["timing"]["receipt_to_publication_seconds"]["p95"] = 12.345
    (directory / "summary.json").write_bytes(build.app.trial._encode(data))
    (directory / "verified.json").write_bytes(build.app.trial._encode(
        {k: v for k, v in data.items() if k != "scratch_removed"}))
    (directory / "RESULT.html").write_bytes(build.app.result_page(data, "standard", "arm64", PIN))
    return directory


@pytest.mark.parametrize("a,b,expected", [
    (10, 1, "90.0% 단축"), (1, 10, "900.0% 증가"), (0, 0, "변화 없음"), (0, 1, "1.000초 증가"),
    (1, 0, "100.0% 단축"), (1, 1.00001, "0.1% 미만 증가"), (0.001, 100, "99.999초 증가"),
])
def test_improvements_and_regressions(a, b, expected):
    assert tool.change(a, b) == expected


def test_compare_packaged_no_server(tmp_path):
    home = tmp_path.resolve()
    build.publish(home, check=False)
    folder, saved = synthetic(home / "dedicated"), home / "results.html"
    command = [sys.executable, "-ISB", home / build.NAME / build.COMPARE,
               "--baseline", BASE / "standard", "--dedicated", folder, "--output", saved]
    subprocess.run(command, cwd=home, capture_output=True, check=True)
    text = saved.read_text()
    assert "68.573초" in text and "12.345초" in text and "82.0% 단축" in text
    assert "default-src 'none'" in text and not any(k in text for k in ("<script", "https://", "sha256:"))
    assert text.count('<th scope="row">') == 12
    assert subprocess.run(command, cwd=home, capture_output=True).returncode != 0
    assert saved.read_text() == text


@pytest.mark.parametrize("change", ["folder", "existing", "symlink", "reversed", "edition", "header",
                                    "damaged", "missing", "other-tool", "output-link", "inside"])
def test_never_mix_operators_or_overwrite(change, tmp_path):
    home = tmp_path.resolve()
    dedicated = synthetic(home / "dedicated")
    baseline = BASE / ("google" if change == "edition" else "standard")
    target = home / "result.html"
    sentinel = home / "keep.txt"
    sentinel.write_text("preserved")
    if change == "folder":
        target = home
    if change == "existing":
        target.write_text("preserved")
    if change == "symlink":
        target.symlink_to(sentinel)
    if change == "reversed":
        baseline, dedicated = dedicated, baseline
    if change == "header":
        (dedicated / "RESULT.html").write_text("<script>altered</script>")
    if change == "damaged":
        (dedicated / "summary.json").write_text("{}")
    if change == "missing":
        (dedicated / "verified.json").unlink()
    if change == "output-link":
        (home / "link").symlink_to(home)
        target = home / "link" / "result.html"
    if change == "inside":
        target = dedicated / "comparison.html"
    with pytest.raises((ValueError, OSError, build.app.Stop, build.app.engine.Failure)):
        tool.save(baseline, dedicated, target, PIN if change != "other-tool" else "d" * 64)
    assert sentinel.read_text() == "preserved"
    if change == "existing":
        assert target.read_text() == "preserved"
    elif change not in ("folder", "symlink"):
        assert not target.exists()
