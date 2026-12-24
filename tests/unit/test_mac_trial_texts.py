"""Offline tests for the review-only companion to the pinned Mac catalog."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def texts():
    path = Path(__file__).resolve().parents[2] / "scripts/collect_mac_trial_texts.py"
    spec = importlib.util.spec_from_file_location("texts", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_source_changes_rejected_before_unpacking(texts, monkeypatch):
    monkeypatch.setattr(texts.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"new archive"))
    with pytest.raises(ValueError):
        texts.fetch("fontkit_npm")
    with pytest.raises(ValueError):
        texts.fetch("oss_template")


def test_changed_comment_or_author_cannot_supply_project_proof(texts, monkeypatch):
    issue = dict(html_url=texts.COMMENT, author_association="MEMBER", body="edited", updated_at="new",
                 user=dict(login="other"))
    monkeypatch.setattr(texts.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps(issue)))
    with pytest.raises(ValueError):
        texts.fetch("comment")
    issue["author_association"] = "NONE"
    texts.SOURCES["comment"] = texts.SOURCES["comment"][0], "a" * 64
    with pytest.raises(ValueError):
        texts.fetch("comment")


@pytest.fixture
def inputs(texts, tmp_path, monkeypatch):
    path = tmp_path / "catalog.json"
    rows = [dict(name=n, version=v, evidence=dict(scope="declaration", sources=[dict(sha256=h)]))
            for n, (v, _, _, h, _) in texts.PACKAGES.items()]
    rows += [dict(name=n, version="0.0.1", evidence=dict(scope="unlinked"))
             for n in ("client-only", "client-only", "server-only")]
    path.write_text(json.dumps({"components": rows}))
    monkeypatch.setattr(texts, "CATALOG", texts.digest(path.read_bytes()))
    monkeypatch.setattr(texts, "TEMPLATE", texts.digest(b"template"))
    texts.SOURCES["fontkit"] = (texts.SOURCES["fontkit"][0], texts.digest(b"later notice"))
    monkeypatch.setattr(texts, "collect", lambda: {texts.FILES["fontkit"]: b"later notice",
                                                  texts.FILES["oss_template"]: b"template"})
    return path, tmp_path / "evidence"


def test_offline_check_rejects_added_content_and_does_not_close_any_item(texts, inputs, monkeypatch):
    path, target = inputs
    texts.run(path, target, False)
    report = json.loads((target / "sources.json").read_bytes())
    assert len(report["entries"]) == 2 and len(report["unlinked"]) == 3
    assert all(row["review_required"] for row in report["entries"] + report["unlinked"])
    assert not report["production_approved"] and not report["license_review_complete"]
    assert not any(row["notice_in_release"] for row in report["entries"])
    monkeypatch.setattr(texts, "collect", lambda: pytest.fail("network"))
    texts.run(path, target, True)
    with pytest.raises(FileExistsError):
        texts.run(path, target, False)
    (target / "other.txt").touch()
    with pytest.raises(ValueError):
        texts.run(path, target, True)


def test_notice_source_manifest_binds_the_exact_catalog_even_for_unchanged_dependencies(texts, inputs, monkeypatch):
    path, _ = inputs
    previous = path.read_bytes()
    original = previous + b"\n"
    patch = original + b"\n"
    current = patch + b"\n"
    before = current + b"\n"
    after = before + b"\n"
    monkeypatch.setattr(texts, "CATALOG_1046", texts.digest(original))
    monkeypatch.setattr(texts, "CATALOG_1046_1", texts.digest(patch))
    monkeypatch.setattr(texts, "CATALOG_1047", texts.digest(current))
    monkeypatch.setattr(texts, "CATALOG_1048", texts.digest(before))
    monkeypatch.setattr(texts, "CATALOG_1048_1", texts.digest(after))
    for data in (previous, original, patch, current, before, after):
        assert texts.manifest(data)["catalog_sha256"] == texts.digest(data)
    with pytest.raises(ValueError):
        texts.manifest(after + b" ")


@pytest.mark.parametrize("changed", ["catalog", "sources.json", "oss-ninja-MIT-template.txt", "fontkit-project-LICENSE.txt"])
def test_offline_check_rejects_one_byte_change(texts, inputs, changed):
    path, target = inputs
    texts.run(path, target, False)
    with (path if changed == "catalog" else target / changed).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError):
        texts.run(path, target, True)
