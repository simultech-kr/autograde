"""Keep the .54 handbook intact and bind the .55 handbook to its own trial."""
import os
from pathlib import Path
import re
import sys

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Internal server distribution uses POSIX", allow_module_level=True)

from scripts import build_portal_trial as trial


MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", trial.ROOT.parent / "output")).resolve()


def test_role_copy_is_bound_to_the_right_trial_without_changing_handout_logic():
    original = trial.guide_bytes()
    assert original == trial.guide_bytes(54) == trial.GUIDE.read_bytes()
    assert trial.digest(original) == "595b7f0a4b8d538dd56a9b2a1a7667c7688aee642eec9bea7f18d237e7cbaaf5"
    revised = trial.guide_bytes(55)
    assert trial.digest(revised) == "32a2ff5f5c49fbcf3c6a1cf6f72bad5cc7fe97e9359214025154363c121e25ae"
    for pattern in (rb"<script>.*?</script>", rb"<style>.*?</style>", rb"<meta [^>]+>",
                    rb'<article id="student".*?</article>', rb"<template .*?</template>"):
        frozen = re.findall(pattern, original, re.S)
        assert frozen and re.findall(pattern, revised, re.S) == frozen
    page = revised.decode()
    assert "R10.49.53" not in page and '<span id="release">R10.49.55</span>' in page
    teacher, operator = (re.search(f'<article id="{role}".*?</article>', page, re.S)[0]
                         for role in ("teacher", "operator"))
    assert "앱 코드 또는 복구 코드" in teacher and "수업 메뉴" in teacher
    for phrase in ("R10.49.54에서 갱신", "R10.49.55 갱신 ZIP", "인증 앱 등록 시작", "관리 이력", "담당 분반 추가"):
        assert phrase in operator and phrase not in teacher


@pytest.mark.parametrize("value", [53, 61, 60.0, "60", 59.0, "59", 58.0, "58", 57.0, 56.0, 55.0, "55", "56", "57", True, None])
def test_unreviewed_or_ambiguous_versions_rejected(value, tmp_path):
    with pytest.raises(ValueError):
        trial.check(tmp_path, number=value)
    with pytest.raises(ValueError):
        trial.guide_bytes(value)


def test_guide_generation_authenticates_input_and_output(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        original = tmp_path.resolve() / "first-class.html"
        original.write_bytes(trial.guide_bytes() + b" ")
        patch.setattr(trial, "GUIDE", original)
        with pytest.raises(ValueError, match="지문"):
            trial.guide_bytes(55)
    monkeypatch.setattr(trial, "_account_guide", lambda data: data)
    with pytest.raises(ValueError, match="지문"):
        trial.guide_bytes(55)


def test_earlier_update_rejected_before_assembly(tmp_path):
    root = tmp_path.resolve()
    media = root / "media"
    media.mkdir()
    old = media / trial.spec.UPDATE
    old.write_bytes(b"example")
    with pytest.raises(ValueError, match="파일명"):
        trial.assemble(media, root / "new", update=old, number=55)
    assert list(root.iterdir()) == [media]
    assert old.read_bytes() == b"example"


def test_wrong_guide_prevents_otherwise_valid_trial_layout(tmp_path):
    root = tmp_path.resolve()
    spec = trial.selected(55).release
    for kind, names in (("Server", {"SHA256SUMS", "START.html", *(spec.DELIVERIES.keys() - {spec.UPDATE})}),
                        ("Portal-Update", {spec.UPDATE}), ("Guide", {"START.html"})):
        dest = trial.folder(root, kind, 55)
        dest.mkdir()
        for name in names:
            (dest / name).write_bytes(trial.guide_bytes() if kind == "Guide" else b"stub")
    with pytest.raises(ValueError, match="START.html"):
        trial.check(root, number=55)


def test_issued_guide_matches_the_new_trial_and_update(tmp_path):
    guide = trial.folder(MEDIA, "Guide", 55) / "START.html"
    if not guide.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply institutional .55 trial media")
    assert guide.read_bytes() == trial.guide_bytes(55)
    spec = trial.selected(55).release
    checked = trial.check(MEDIA, number=55)
    assert checked["release"] == spec.VERSION == "R10.49.55"
    assert checked["verified_artifacts"] == 7 and checked["review_pending"] == 43
    assert checked["guide_sha256"] == trial.digest(guide.read_bytes())
    assert not any(checked[k] for k in ("signed", "production_approved", "redistribution_approved"))
    trial.recover(trial.folder(MEDIA, "Portal-Update", 55) / spec.UPDATE, tmp_path.resolve(), number=55)
    for edition, pin in spec.ARCHIVES.items():
        trial.verified(tmp_path.resolve() / f"Autograde-Operations-{edition}-trial.tar.gz", pin, 16 << 20)
