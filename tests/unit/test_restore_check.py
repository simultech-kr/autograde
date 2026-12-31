"""Offline comparison page, pinned ZIP readers, reproducibility and synthetic archives."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX delivery builder", allow_module_level=True)

from scripts import build_restore_check as builder

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/guide/restore-check.html"
sys.path.insert(0, str(ROOT / "tests/isolated"))
try:
    from restore_check_samples import sample
finally:
    sys.path.pop(0)


def test_delivered_page_matches_offline_inputs_and_browser_checks():
    data = builder.render()
    assert data == PAGE.read_bytes()
    digest = builder.emit(PAGE, check=True)
    for name in ("guide", "exports"):
        result = json.loads((ROOT / "docs/testing/assets/grade191" / (name + ".json")).read_bytes())
        assert result["page_sha256"] == digest and result["passed"] is True
        assert result["synthetic"] is True and result["production_approved"] is False
        assert result["external_requests"] == 0 and result["temporary_removed"] is True
    html = data.decode()
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    for rule in ("default-src 'none'", "connect-src 'none'", "worker-src blob:", "form-action 'none'"):
        assert rule in html
    assert html.count('type="file"') == 2
    assert "unsafe-inline" not in html and "unsafe-eval" not in html
    assert not re.search(r"\b(?:src|href|action)=|<form\b|@@|\blocalStorage\b|\bsessionStorage\b", html)


def test_build_is_exclusive_and_check_never_creates_or_rewrites(tmp_path):
    target = tmp_path.resolve() / "page.html"
    with pytest.raises(FileNotFoundError):
        builder.emit(target, True)
    assert not target.exists()
    assert builder.emit(target) == sha256(PAGE.read_bytes()).hexdigest()
    target.write_bytes(b"other")
    with pytest.raises(FileExistsError):
        builder.emit(target)
    with pytest.raises(ValueError):
        builder.emit(target, True)
    assert target.read_bytes() == b"other"


@pytest.mark.parametrize("name", builder.READERS)
def test_rejects_unreviewed_reader(tmp_path, monkeypatch, name):
    folder = tmp_path.resolve()
    for reader in builder.READERS:
        data = (builder.SEMESTER / reader).read_bytes()
        (folder / reader).write_bytes(data + (b" " if reader == name else b""))
    monkeypatch.setattr(builder, "SEMESTER", folder)
    with pytest.raises(ValueError, match="판독기"):
        builder.render()


@pytest.mark.parametrize("name,extra", [("worker.js", "</Script>"), ("page.js", "</script>"),
                                        ("page.html", "@@STYLE@@"), ("page.html", "@@MISSING@@"),
                                        ("page.css", "</style>")])
def test_malformed_template_does_not_produce_a_page(tmp_path, monkeypatch, name, extra):
    folder = tmp_path.resolve()
    for asset in builder.UI.iterdir():
        if asset.is_file():
            (folder / asset.name).write_bytes(asset.read_bytes() + (extra.encode() if asset.name == name else b""))
    monkeypatch.setattr(builder, "UI", folder)
    with pytest.raises(ValueError):
        builder.emit(folder / "guide.html")
    assert not (folder / "guide.html").exists()


def test_does_not_write_through_an_alias(tmp_path):
    link = tmp_path.resolve() / "alias"
    link.symlink_to(tmp_path.resolve(), target_is_directory=True)
    with pytest.raises(ValueError):
        builder.emit(link / "new.html")
    assert not (tmp_path / "new.html").exists()
    file = link.parent / "alias.html"
    file.symlink_to(PAGE)
    with pytest.raises(ValueError):
        builder.emit(file, True)


@pytest.mark.parametrize("policy", ["best", "latest"])
def test_equal_grades_are_insufficient_to_confirm_a_restoration(policy):
    def read(fault):
        with ZipFile(BytesIO(sample(policy, "after", fault))) as z:
            return z.read("grades.csv"), json.loads(z.read("manifest.json")), {
                name: z.read(name) for name in z.namelist() if name.endswith("/main.py")}
    grades, manifest, raw = read(None)
    for fault in ("changed", "corrupt"):
        other, doc, changed = read(fault)
        assert grades == other and raw != changed
        assert (manifest == doc) == (fault == "corrupt")
    assert read("course")[1]["course_key"] != manifest["course_key"]
    assert len(raw) == 40
