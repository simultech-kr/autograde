"""Offline transitive Babel review. No external artifacts or network required."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_babel_inputs as audit, collect_mac_babel_lineage as collector
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac classroom audit")


def test_reproduction_keeps_original_receipt_and_bundle_pins():
    prior = collector.read_receipt()
    assert collector.PIN == audit.RECEIPT
    assert prior["materials_sha256"] == audit.MATERIALS
    assert prior["files"]["packages-bundle.js"] == audit.JS
    assert prior["packages"] == 135
    assert audit.REVIEW == "79b9372d80252efca03a5869c200da9a162c831f9db41e6bff013ba72bbfcdfa"


@pytest.fixture
def review(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "reports"
    root.mkdir()
    pins = []
    for k in range(27):
        raw = f"Test notice {k}".encode()
        pins.append(audit.digest(raw))
        (root / (pins[-1] + ".txt")).write_bytes(raw)
    packages = [
        dict(name=f"test-{k}", version="1.0.0", url=f"https://registry.npmjs.org/test-{k}/archive.tgz",
             relationship="direct" if k < 17 else "transitive",
             notice=dict(sha256=pins[k % len(pins)]), modules=[{}] * (3 if k < 33 else 2))
        for k in range(129)
    ]
    report = dict(packages=packages, version=None, review_required=True, production_approved=False,
                  license_review_complete=False, outputs={"packages-bundle.js": audit.JS},
                  graph_sha256=audit.MATERIALS, original_receipt_sha256=audit.RECEIPT,
                  build_only=[dict(url="https://registry.npmjs.org/x")] * 6, runtime=[{}] * 2,
                  external=[{}] * 14, inputs={},
                  counts=dict(packages=129, direct=17, transitive=112, input_modules=291,
                              external=14, runtime=2, unique_texts=27))
    raw = audit.encode(report)
    monkeypatch.setattr(audit, "REVIEW", audit.digest(raw))
    (root / audit.FILE).write_bytes(raw)
    return root


def test_offline_read_never_executes_collector_or_changes_approval(review, monkeypatch, capsys):
    monkeypatch.setattr(audit, "collect", lambda *_: pytest.fail("offline invoked collector"))
    audit.main(["--verify", str(review)])
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["transitive"] == 112
    assert payload["license_review_complete"] is payload["production_approved"] is False
    assert str(review) not in json.dumps(payload)


@pytest.mark.parametrize("issue", ["report", "text", "missing", "extra", "symlink", "hardlink", "alias"])
def test_altered_report_and_files_fail_closed(review, issue):
    text = next(review.glob("*.txt"))
    if issue == "report":
        path = review / audit.FILE
        path.write_bytes(path.read_bytes().replace(b"test-0", b"test-X", 1))
    elif issue == "text":
        text.write_bytes(b"X" + text.read_bytes()[1:])
    elif issue == "missing":
        text.unlink()
    elif issue == "extra":
        (review / "extra.txt").touch()
    elif issue in ("symlink", "hardlink"):
        original = review.parent / "elsewhere"
        text.rename(original)
        if issue == "symlink":
            text.symlink_to(original)
        else:
            os.link(original, text)
    else:
        alias = review.parent / "alias"
        alias.symlink_to(review, target_is_directory=True)
        review = alias
    with pytest.raises(ValueError):
        audit.verify(review)


@pytest.mark.parametrize("issue", ["approval", "version", "missing", "external", "url", "duplicate"])
def test_reject_inconsistent_scope_even_if_a_new_report_is_pinned(review, issue):
    data = json.loads((review / audit.FILE).read_bytes())
    if issue == "approval":
        data["production_approved"] = True
    elif issue == "version":
        data["version"] = "16.4.6"
    elif issue == "missing":
        data["packages"].pop()
    elif issue == "external":
        data["external"].pop()
    elif issue == "duplicate":
        data["packages"][1]["name"] = data["packages"][0]["name"]
    else:
        data["packages"][0]["url"] = "https://registry.npmjs.org/test?synthetic_hint=local"
    with pytest.raises(ValueError):
        audit.check_scope(data)


def test_existing_directory_or_changed_rebuild_never_replaces_review(review, monkeypatch):
    monkeypatch.setattr(audit, "collect", lambda *_: pytest.fail("overwriting review"))
    with pytest.raises(ValueError):
        audit.main(["--root", str(review.parent), "--collect", str(review)])
    monkeypatch.setattr(audit, "collect", lambda *_: {audit.FILE: b"changed"})
    target = review.parent / "new"
    with pytest.raises(ValueError):
        audit.main(["--root", str(review.parent), "--collect", str(target)])
    assert not target.exists()
    assert audit.verify(review)["packages"] == 129
