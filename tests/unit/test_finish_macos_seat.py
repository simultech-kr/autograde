"""The final kit must explain the current seat behavior and preserve the original JS."""
import hashlib
import json
import os
from zipfile import ZipFile

import pytest

from scripts.ide import finish_macos_seat as kit

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac delivery uses private POSIX paths and modes")


def test_seat_guide_distinguishes_window_close_and_interrupted_work():
    html = kit.guide().decode()
    assert kit.VERSION in html and kit.PROGRESS_VERSION not in html
    assert "앱이 계속 실행될 수 있습니다" not in html
    assert "취소" in html and "서버 저장 확인됨" in html and "포털에서도 로그아웃" in html
    assert "다음 학생" in html and "기존 접수 확인" in html and "같은 답안 새로 제출" in html


def test_recovery_guide_is_versioned_and_keeps_the_existing_close_instructions():
    html = kit.guide(extension=kit.Extension.RECOVERY).decode()
    assert "0.5.46" in html and kit.VERSION not in html and kit.PROGRESS_VERSION not in html
    assert "마지막 창을 닫으면" in html and "서버 저장 확인됨" in html
    assert "채점 중단 · 접수 유지" in html and "기존 접수번호" in html and "내 점수" in html
    assert "웹에서 제출한 답안" in html and "기존 접수 확인" in html
    assert "제출 확인창" in html and "학습 홈의 <b>이번 제출 결과 확인</b>" in html
    assert "결과 창에 <b>결과 다시 확인</b>" in html
    assert "현재 답안 새로 제출" in html and "같은 답안 새로 제출" in html
    assert "채점 중단 · 접수 유지" not in kit.guide().decode()


def test_old_and_new_seat_evidence_cannot_be_mixed(tmp_path):
    original = dict(passed=True, production_approved=False, synthetic=True, extension="0.5.46")
    summary = dict(original, scratch_removed=True)
    (tmp_path / "verified.json").write_text(json.dumps(original))
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    with pytest.raises(ValueError):
        kit._proof(tmp_path)
    assert kit._proof(tmp_path, extension=kit.Extension.RECOVERY) == summary


@pytest.mark.parametrize("version", ["0.5.45", "0.5.46"])
def test_correct_version_with_the_other_vsix_pin_is_rejected_before_reading_trials(tmp_path, version):
    selected = kit.EXTENSIONS[version]
    alternate, = (other for other in kit.Extension if other is not selected)
    pin = "a" * 64
    report = dict(passed=True, scratch_removed=True, production_approved=False, signing="ad-hoc",
                  extension=version, archive_sha256=pin, base_sha256=kit.MAC_PIN, vsix_sha256=alternate.pin,
                  editor_privacy=kit.COMPACT, runtime_files=245, updated_files=kit.PATCH, mac_cdhash="b" * 64)
    with pytest.raises(ValueError):
        kit.verify(report, tmp_path, pin, extension=selected)


@pytest.mark.parametrize("case", ["valid", "extra", "missing", "modified", "prefix", "untrimmed", "patch", "size"])
def test_all_compiled_modules_must_match(tmp_path, case, monkeypatch):
    base = "Contents/Resources/editor/app/out/"
    suffix = b"//# sourceMappingURL=data:application/json;base64,AAAA\n"
    original = {"a.js": b"keep\n" + suffix, "b.js": b"intact", "c.js": b"before"}
    current = {"a.js": b"keep\n", "b.js": b"intact", "c.js": b"after"}
    monkeypatch.setattr(kit, "PATCH", {base + "c.js": hashlib.sha256(b"after").hexdigest()})
    monkeypatch.setattr(kit, "COMPACT", {"removedInlineMaps": 1, "removedMapBytes": len(suffix)})
    if case == "extra":
        current["extra.js"] = b"extra"
    if case == "missing":
        del current["a.js"]
    if case == "modified":
        current["b.js"] = b"changes"
    if case == "prefix":
        current["a.js"] = b"kept\n"
    if case == "untrimmed":
        current["a.js"] = original["a.js"]
    if case == "patch":
        current["c.js"] = b"unexpected"
    if case == "size":
        original["a.js"] += b"more"
    paths = [tmp_path / "a.zip", tmp_path / "b.zip"]
    for path, files in zip(paths, [original, current], strict=True):
        with ZipFile(path, "w") as archive:
            for name, data in files.items():
                archive.writestr(kit.APP + base + name, data)
    if case == "valid":
        assert kit.compare_editor(*paths) == {"modules": 3, "removed_bytes": len(suffix), "removed_maps": 1,
                                                 "changed_code": 1}
    else:
        with pytest.raises(ValueError):
            kit.compare_editor(*paths)


@pytest.mark.parametrize("case", ["confirmed", "held", "busy", "missing", "changed", "open_file", "published"])
def test_verified_trial_must_match_cleanup_summary(tmp_path, case):
    record = {"passed": True, "production_approved": case == "published", "synthetic": True,
                  "extension": kit.VERSION, "saves": 1}
    summary = dict(record, scratch_removed=True)
    if case in ("held", "open_file"):
        summary.update(scratch_removed=False, retained_empty_directories=4 if case == "held" else 5)
    if case == "busy":
        summary.update(scratch_removed=False, busy_scratch=True)
    if case == "changed":
        summary.update(saves=True)
    if case != "missing":
        (tmp_path / "verified.json").write_text(json.dumps(record))
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    if case in ("confirmed", "held"):
        assert kit._proof(tmp_path) == summary
    else:
        with pytest.raises((ValueError, OSError)):
            kit._proof(tmp_path)


def test_unrelated_folder_is_never_modified(tmp_path):
    (tmp_path / "original").write_bytes(b"keep")
    with pytest.raises(ValueError):
        kit.finish(tmp_path, tmp_path, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path / "original"]
    assert (tmp_path / "original").read_bytes() == b"keep"


@pytest.mark.parametrize("problem", ["none", "other", "changed", "symlink"])
def test_partial_handoff_only_resumes_complete_known_files(tmp_path, problem):
    checks = tmp_path / "mac-check"
    checks.mkdir()
    existing = checks / "helper"
    if problem == "symlink":
        existing.symlink_to(tmp_path / "missing")
    else:
        existing.write_bytes(b"bad" if problem == "changed" else b"approved")
    if problem == "other":
        (checks / "unknown").write_bytes(b"keep")
    inode = existing.lstat().st_ino
    files = {"START.html": b"guide", "mac-check/helper": b"approved", "mac-check/test.command": b"test"}
    if problem == "none":
        kit.write_extras(tmp_path, files)
        assert (tmp_path / "START.html").read_bytes() == b"guide"
        assert (checks / "test.command").stat().st_mode & 0o100
    else:
        with pytest.raises((OSError, ValueError)):
            kit.write_extras(tmp_path, files)
        assert not (tmp_path / "START.html").exists()
    assert existing.lstat().st_ino == inode


def test_different_local_diagnostic_cannot_be_packed_as_the_approved_probe(tmp_path, monkeypatch):
    manifest = tmp_path / "SHA256SUMS"
    raw = b"verified"
    for name in kit.TOOLS:
        (tmp_path / name).write_bytes(raw)
    checks = "".join(f"{hashlib.sha256(raw).hexdigest()}  mac-check/{name}\n" for name in kit.TOOLS)
    manifest.write_text(checks)
    monkeypatch.setattr(kit, "MAC_LIST", hashlib.sha256(checks.encode()).hexdigest())
    assert len(kit.checked_probes(tmp_path, tmp_path)) == 3
    (tmp_path / kit.TOOLS[0]).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        kit.checked_probes(tmp_path, tmp_path)
    manifest.write_text(checks.replace(hashlib.sha256(raw).hexdigest(), hashlib.sha256(b"unexpected").hexdigest()))
    with pytest.raises(ValueError):
        kit.checked_probes(tmp_path, tmp_path)
