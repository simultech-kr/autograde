"""Exercise the actual .44 handoff from fresh locations, including the offline checks."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import pack_quiz_classroom as kit


@pytest.fixture(scope="module")
def handoff(tmp_path_factory):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output"))
    server = root / "Autograde-Python-Institution-R10.49.44"
    if not server.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the reviewed institutional pair")
    work = tmp_path_factory.mktemp("setup44").resolve()
    target = work / (kit.NAME + ".zip")
    digest = kit.pack(server, target)
    assert digest == "6980f82c12539871d1139d290cd7daabacc087a57a9190a58306317e55d8a7dc"
    second = work / "repeat" / target.name
    second.parent.mkdir()
    assert kit.pack(server, second) == digest
    with pytest.raises(ValueError):
        kit.pack(server, target)
    return target


def test_walkthrough_uses_verified_problem_and_all_six_captures():
    import base64
    import html
    import re

    doc = kit.walkthrough()
    images = re.findall(r'src="data:image/png;base64,([^"]+)"', doc)
    assert [sha256(base64.b64decode(image, validate=True)).hexdigest() for image in images] == list(kit.IMAGES.values())
    assert doc.count('<section class="tour">') == 6
    assert "Mac 시연판 1.13" in doc and 'href="START.html#course"' in doc
    assert "직전 제출과 코드 비교" in doc and "70점 이상" in doc
    assert "R10.49.42" not in doc and "자전거" not in doc
    for key, expected in (("attempt", [2, 0, 5]), ("revision", [2, 0, 3])):
        match, = re.findall(r'<textarea id="' + key + r'"[^>]*>(.*?)</textarea>', doc, re.S)
        values = {"THRESHOLD": 70}
        exec("def demo(scores):\n" + html.unescape(match), values)
        assert [values["demo"](scores) for scores in ([68, 70, 75, 0], [0], [71, 72, 69, 70, 70, 75])] == expected


def test_guide_and_tools_verified_before_output(handoff):
    with ZipFile(handoff) as archive:
        assert len(archive.namelist()) == 12
        files = {name.removeprefix(kit.NAME + "/"): archive.read(name) for name in archive.namelist()}
    sums = files.pop("SHA256SUMS")
    assert sums == "".join(f"{sha256(data).hexdigest()}  {key}\n" for key, data in sorted(files.items())).encode()
    assert files["Python-Class.html"] == kit.walkthrough().encode()
    guide = files["START.html"].decode()
    for item in ("신규 설치 전용", "Retry-After: 2", "burst=160 delay=40", "한 번만", "portal_drafts",
                 "공식 제출", "수동 저장·삭제", "Autograde-Ubuntu-Field-R10.49.44", "Mac 시연판 1.13",
                 "최장 연속 통과", "공개 최고점", "990003", "본인 확인 코드", "재제출"):
        assert item in guide
    for item in ("R10.49.42", "자전거", "__GUIDE__", "extra_minutes", "세 문제 묶기", "__PREPARE__"):
        assert item not in guide and item not in files["README.md"].decode()
    assert "$(cd .. && pwd -P)/server" in files["recovery/RECOVER.md"].decode()
    assert b"../../scripts/" not in files["recovery/RECOVER.md"]
    assert all(files["recovery/" + name] == (kit.SCRIPTS / name).read_bytes() for name in kit.RECOVERY)


def test_wrong_edition_or_symlink_cannot_create_zip(tmp_path):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output"))
    original = root / "Autograde-Python-Institution-R10.49.44"
    if not original.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the reviewed institutional pair")
    target = tmp_path.resolve() / (kit.NAME + ".zip")
    source = target.parent / "pair"
    shutil.copytree(original, source)
    first, second = source / "server/standard.tar.gz", source / "server/google.tar.gz"
    shutil.copyfile(second, first)
    with pytest.raises(ValueError, match="Unreviewed release file"):
        kit.pack(source, target)
    assert not target.exists()
    first.unlink()
    first.symlink_to(original / "server/standard.tar.gz")
    with pytest.raises(ValueError, match="Expected one local release file"):
        kit.pack(source, target)
    assert not target.exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_prepare_each_edition_and_verify_recovery(tmp_path, handoff, edition):
    if not all(shutil.which(tool) for tool in ("bash", "tar")):
        pytest.skip("Needs POSIX extraction tools")
    work = tmp_path.resolve() / "새 시험 장비"
    with ZipFile(handoff) as archive:
        archive.extractall(work)
    base = work / kit.NAME
    doc = base / "recovery/RECOVER.md"
    original = doc.read_bytes()

    def prepare(label):
        return subprocess.run(["bash", "prepare.sh", label], cwd=base, env={"PATH": os.environ["PATH"]},
                              capture_output=True, timeout=30)

    assert prepare("other").returncode == 2 and not (base / "installation").exists()
    doc.write_bytes(original[:-1])
    assert prepare(edition).returncode and not (base / "installation").exists()
    doc.write_bytes(original)
    prepared = prepare(edition)
    assert prepared.returncode == 0
    root = base / "installation/Autograde-Institution-Python"
    assert Path(prepared.stdout.decode().splitlines()[-1]) == root / "START-HERE.md"
    release = json.loads((root / "RELEASE.json").read_bytes())
    assert release.get("google_client_available", False) == (edition == "google")
    assert release["trial"] and not release["production_approved"] and release["source_files"] == 428
    installed = (root / "source/config/nginx-autograde-portal.conf.example").read_text()
    for key in ("zone=portal_drafts:2m rate=32r/s", "burst=160 delay=40", "error_page 429 = @practice_draft_busy",
                'add_header Retry-After "2" always;', "location @practice_draft_busy"):
        assert key in installed
    sentinel = root / "local"
    sentinel.write_bytes(b"preserve")
    assert prepare(edition).returncode and sentinel.read_bytes() == b"preserve"
    for option in ("--output", "--check"):
        result = json.loads(subprocess.check_output(
            [sys.executable, "-ISB", "python_source_4944.py", "--server", base / "server", option, work / "copy"],
            cwd=base / "recovery", timeout=60))
        assert result["ok"] and result["version"] == "R10.49.44"
        assert result["source_files"] == 425 and result["restored_files_checked"]


def test_replacing_archive_and_rewriting_manifest_is_detected(tmp_path, handoff):
    with ZipFile(handoff) as archive:
        archive.extractall(tmp_path)
    base = tmp_path / kit.NAME
    manifest = base / "SHA256SUMS"
    shutil.copyfile(base / "server/google.tar.gz", base / "server/standard.tar.gz")
    manifest.write_text(manifest.read_text().replace(kit.PINS["server/standard.tar.gz"], kit.PINS["server/google.tar.gz"]))
    result = subprocess.run(["bash", "prepare.sh", "standard"], cwd=base, env={"PATH": os.environ["PATH"]},
                            capture_output=True, timeout=30)
    assert result.returncode == 1 and "원본과 다릅니다" in result.stderr.decode()
    assert not (base / "installation").exists()
