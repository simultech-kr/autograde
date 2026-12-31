"""A server update is not a full new installation or a developer source handoff."""
from html.parser import HTMLParser
import os
from pathlib import Path
import re

import pytest

if os.name != "posix":
    pytest.skip("Institutional source checks use POSIX file handles", allow_module_level=True)

from scripts import check_institution_release as audit
from scripts.receipt_source import institution as app
from scripts.receipt_source import repository as repo


def media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Original update media not supplied")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


class Handoff(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        options = dict(attrs)
        assert tag not in ("script", "form", "iframe", "base", "object")
        assert not any(k.startswith("on") for k in options)
        if "id" in options:
            assert options["id"] not in self.ids
            self.ids.add(options["id"])
        if tag == "a":
            self.links[options["href"]] = "download" in options


def test_handoff_only_includes_the_two_administrator_zips(tmp_path):
    output = tmp_path.resolve() / "new"
    source = media()
    proof = audit.copy_evaluation(source, 62, output)
    assert proof["internal_only"] and proof["includes_source_bundle"] is False
    assert proof["includes_server_source"] and proof["includes_private_grading_material"]
    assert proof["files"] == 6 and proof["kits"] == 2
    assert proof["sha256"]["SHA256SUMS"] == app.HANDOFF
    content = {p.name: p.read_bytes() for p in output.iterdir()}
    assert content == app.delivery(source)
    assert content.keys() == {"START.html", "UPDATE.md", "REPLACEMENT.md", "SHA256SUMS", *app.ISSUED}
    assert sum(map(len, content.values())) == proof["bytes"]
    assert {n: repo.digest(data) for n, data in content.items()} == proof["sha256"]
    nav = Handoff()
    nav.feed(content["START.html"].decode())
    assert {k for k in nav.links if k.startswith("#")} == {"#main", "#upgrade", "#replacement", "#verify"}
    assert {k[1:] for k in nav.links if k.startswith("#")} <= nav.ids
    assert {k for k in nav.links if not k.startswith("#")} == set(content) - {"START.html"}
    assert {k for k, download in nav.links.items() if download} == app.ISSUED.keys()
    for name in ("START.html", "UPDATE.md"):
        assert "서버·웹 소스 코드" in content[name].decode()
    guide = content["UPDATE.md"].decode()
    restore = next(line for line in guide.splitlines() if line.startswith("| 기존 .62 수업을 새 장비에 복원 |"))
    assert "(REPLACEMENT.md)" in restore and ".62 빈 서버" in restore
    assert "| 기존 수업이 없는 최초 설치 |" in guide
    for name in ("UPDATE.md", "REPLACEMENT.md"):
        assert set(re.findall(r"\]\(([^)]+)\)", content[name].decode())) <= set(content)
    with pytest.raises(ValueError):
        app.copy(source, output)
    assert content == {p.name: p.read_bytes() for p in output.iterdir()}


@pytest.mark.parametrize("fault", ["missing", "link", "bytes"])
def test_missing_or_changed_input_cannot_publish_an_admin_folder(tmp_path, fault):
    root = tmp_path.resolve()
    source, output = root / "original", root / "output"
    entry = source / Path(app.spec.UPDATE).stem / app.spec.UPDATE
    entry.parent.mkdir(parents=True)
    if fault == "link":
        entry.symlink_to(root / "missing")
    if fault == "bytes":
        entry.write_bytes(b"other version")
    with pytest.raises((OSError, ValueError)):
        app.copy(source, output)
    assert not output.exists()


def test_copy_rechecks_both_originals_before_publishing(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    source = root / "source"
    source.mkdir()
    rows = iter([{"known": b"old"}, {"known": b"replaced"}])
    monkeypatch.setattr(app, "delivery", lambda _: next(rows))
    with pytest.raises(ValueError, match="원본"):
        app.copy(source, root / "staged")
    assert list(root.iterdir()) == [source]


def test_verify_update_has_no_implicit_product_approval():
    result = audit.verify(media(), 62)
    assert result["release"] == "R10.49.62" and result["update_only"]
    assert result["internal_media_verified"] and result["issued"] == app.ISSUED
    assert result["runtime"] == {"checkout_compared": False}
    assert result["matched_cases"] == 43 and result["update_cases"] == 8
    assert result["reconstructed_profiles"] == 6 and result["tools_require_separate_review"]
    assert all(result[k] is False for k in (
        "production_approved", "signed", "license_review_complete", "redistribution_approved"))


def test_source_edits_are_reported_without_revealing_contents(monkeypatch):
    original = audit.builder.snapshot
    key = "src/autograde/platform_http.py"

    def changed(*args, **kwargs):
        selected, head, dirty = original(*args, **kwargs)
        return dict(selected, **{key: "0" * 64}), head, dirty

    monkeypatch.setattr(audit.builder, "snapshot", changed)
    with pytest.raises(audit.SourceDrift) as caught:
        app.compare_checkout(audit)
    assert key in caught.value.modules and "0" * 64 not in str(caught.value)


def test_no_outputs_on_unreviewed_guide(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "HANDOFF", "0" * 64)
    output = tmp_path.resolve() / "copy"
    with pytest.raises(ValueError, match="화면"):
        app.copy(media(), output)
    assert not output.exists()
