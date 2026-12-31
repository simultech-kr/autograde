"""Release checks for the offline recovery-progress transition, without an installation or service."""
from hashlib import sha256
from html import unescape
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Server maintenance requires POSIX", allow_module_level=True)

from scripts import build_login_update as previous, build_retry_update as kit
from scripts.portal_update import login_release as prior, retry_release as release


def test_historical_artifacts_stay_identical():
    assert sha256(kit.builder.package()).hexdigest() == "b70eb666cfea9c9ee5da92ab626c4b5eda841932f9e8d9c4f2f764e8728f4283"
    historical = previous.files()
    assert sha256(historical[previous.NAME]).hexdigest() == previous.PIN
    assert sha256(historical["START.html"]).hexdigest() == "1435ae6cb67d09d83d06366d267f3734a2dac4a56a3c38c6084d1ca4a6f42ace"
    assert sha256(historical["SHA256SUMS"]).hexdigest() == "8d405aaede753055014856c955ad519f7584f9f31acf968593cb96f5d32d310f"
    assert release.COMMITS[1] == prior.COMMITS[2]
    assert release.COMMITS[2] == "08ca712571a036d0ac16b06d9bd3724ca4dbce2a"
    assert release.TRANSITION == "retry-d833beb51633-08ca712571a0"
    assert release.REVERSE == "retry-08ca712571a0-d833beb51633"
    for edition in ("standard", "google"):
        assert release.INSTALLERS[edition, 1] == prior.INSTALLERS[edition, 2]
        assert release.PAYLOADS[edition, 2] != release.PAYLOADS[edition, 1]
    with ZipFile(BytesIO(kit.package())) as archive:
        assert archive.read("progress_release.py") == Path(release.__file__).read_bytes()
        assert all(name.endswith(".py") for name in archive.namelist())
        assert all(b"98d4db2c0858" not in archive.read(name) for name in archive.namelist())
        assert b"08ca712571a0" in archive.read("__main__.py")


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("field", ["EXAMPLES", "INSTALLERS", "PAYLOADS"])
def test_cannot_repin_the_installed_release(edition, field, monkeypatch):
    monkeypatch.setitem(getattr(release, field), (edition, 1), "1" * 64)
    with pytest.raises(ValueError, match="직전 설치판"):
        kit.package()


def test_rejects_manifest_mixup_and_wrong_direction(monkeypatch):
    with monkeypatch.context() as patch:
        old = {e: k for k, (e, n) in release.RELEASES.items() if n == 1}
        for edition, other in (("google", "standard"), ("standard", "google")):
            patch.setitem(release.RELEASES, old[edition], (other, 1))
        with pytest.raises(ValueError, match="직전 설치판"):
            kit.package()
    monkeypatch.setattr(release, "TRANSITION", release.REVERSE)
    with pytest.raises(ValueError, match="갱신·복귀"):
        kit.package()


def test_offline_guide_covers_both_editions_and_distinguishes_grading_from_upgrade_recovery():
    page = kit.guide()
    assert page.count(kit.NAME) == page.count(kit.PIN) == 2
    assert prior.COMMITS[1][:12] not in page and "로그인 혼잡" not in page
    for edition in ("standard", "google"):
        assert release.INSTALLERS[edition, 2] in page
        assert release.INSTALLERS[edition, 1] not in page
    assert "<script" not in page.lower() and "src=" not in page.lower()
    anchors = re.findall(r'id="([^"]+)"', page)
    assert len(anchors) == len(set(anchors))
    links = set(re.findall(r'href="([^"]+)"', page))
    assert {"#grading", "#recover"} <= links <= {"#" + anchor for anchor in anchors}
    teacher = page.split('<section id="grading">', 1)[1].split("</section>", 1)[0]
    for text in ("재제출을 요청하지 마세요", "최대 50건", "전체 요청이 취소", "공개 대기",
                 "최근 채점 복구 내역", "상태 새로고침", "확인 필요만 보기"):
        assert text in teacher
    assert "classroom_update" not in teacher
    commands = re.findall(r"<pre><code>(.*?)</code></pre>", page, re.S)
    assert any("classroom_update recover-upgrade" in code for code in commands)
    for code in commands:
        subprocess.run(["/bin/bash", "-n"], input=unescape(code), text=True, check=True)


def test_rebuild_and_verify_without_overwriting(tmp_path):
    parent = tmp_path.resolve()
    target = parent / "갱신 도구"
    cmd = [sys.executable, "-ISB", kit.builder.ROOT / "scripts/build_retry_update.py", "--output", target]
    pin = f"{kit.PIN}  {kit.NAME}\n".encode()
    assert subprocess.run(cmd, check=True, capture_output=True).stdout == pin
    assert subprocess.run(cmd + ["--check"], check=True, capture_output=True).stdout == pin
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert set(p.name for p in target.iterdir()) == {kit.NAME, "START.html", "SHA256SUMS"}
    guide = target / "START.html"
    page = guide.read_bytes()
    assert page == kit.guide().encode()
    assert (target / "SHA256SUMS").read_bytes() == pin + f"{sha256(page).hexdigest()}  START.html\n".encode()
    assert all(not p.stat().st_mode & 0o077 for p in (target, *target.iterdir()))
    program = target / kit.NAME
    assert program.read_bytes() == kit.package() and sha256(program.read_bytes()).hexdigest() == kit.PIN
    usage = subprocess.run([sys.executable, "-ISB", program, "--help"], capture_output=True, check=True).stdout
    assert b"08ca712571a0" in usage and b"98d4db2c0858" not in usage
    alias = parent / "alias"
    alias.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError):
        kit.build(alias, check=True)
    with pytest.raises(ValueError):
        kit.build(alias / "new")
    guide.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.build(target, check=True)
    assert guide.read_bytes() == b"changed"
    guide.write_bytes(page)
    program.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.build(target, check=True)
    assert program.read_bytes() == b"changed"


def test_changed_tool_is_never_published(monkeypatch, tmp_path):
    path = tmp_path.resolve() / "tool"
    monkeypatch.setattr(kit.builder, "package", lambda profile: b"unreviewed")
    with pytest.raises(ValueError, match="검증된 버전"):
        kit.build(path)
    assert not path.exists()


def test_direction_checks_from_the_exact_offline_program(tmp_path):
    tool = tmp_path.resolve() / kit.NAME
    tool.write_bytes(kit.package())
    # Run only the command validation functions isolated from the checkout.
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from operator_checks import check_route, verify_result
for version, action in [(1, 'upgrade'), (2, 'rollback')]:
    check_route(version, 2, action + '-plan', False)
    check_route(version, 2, action, True)
    try:
        check_route(version, 2, action, False)
    except ValueError:
        pass
    else:
        raise AssertionError('Missing backup accepted')
    report = dict(status='upgraded' if version == 1 else 'rolled-back')
    verify_result(action, report, version, 3-version)
    assert report['installed_version'] == ('08ca712571a0' if version == 1 else 'd833beb51633')
    try:
        verify_result(action, report, version, version)
    except ValueError:
        pass
    else:
        raise AssertionError('False success accepted')
"""
    subprocess.run([sys.executable, "-ISB", "-c", code, tool], cwd=tool.parent, check=True)
