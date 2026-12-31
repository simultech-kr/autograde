"""Exercise the actual .42 handoff from fresh locations, including the offline checks."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import pack_classroom_shared as kit


@pytest.fixture(scope="module")
def handoff(tmp_path_factory):
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output"))
    server = root / "Autograde-Python-Institution-R10.49.42"
    if not server.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the reviewed institutional pair")
    work = tmp_path_factory.mktemp("setup42").resolve()
    target = work / (kit.NAME + ".zip")
    digest = kit.pack(server, target)
    assert digest == "c2558fe388d81292f84313ddaa13aef6a3e3a7630532143f177415aa1ef45d02"
    second = work / "repeat" / target.name
    second.parent.mkdir()
    assert kit.pack(server, second) == digest
    with pytest.raises(ValueError):
        kit.pack(server, target)
    return target


def test_recorded_material_is_separate_from_shared_ip_scenario():
    doc = kit.walkthrough()
    assert doc.count("<article ") == 6
    assert doc.count('src="data:image/png;base64,') == 5
    assert "R10.49.41 자료" in doc and "R10.49.42 · 동작 안내" in doc
    assert "40명이 한꺼번에" not in doc and "한 번만 다시 시도" in doc
    assert 'href="START.html#lab"' in doc


def test_guide_and_tools_verified_before_output(handoff):
    with ZipFile(handoff) as archive:
        assert len(archive.namelist()) == 12
        files = {name.removeprefix(kit.NAME + "/"): archive.read(name) for name in archive.namelist()}
    sums = files.pop("SHA256SUMS")
    assert sums == "".join(f"{sha256(data).hexdigest()}  {key}\n" for key, data in sorted(files.items())).encode()
    assert files["Python-Class.html"] == kit.walkthrough().encode()
    guide = files["START.html"].decode()
    for item in ("신규 설치 전용", "Retry-After: 2", "burst=160 delay=40", "한 번만", "portal_drafts",
                 "기존 설치에서는 이 파일로 갱신하거나", "공식 제출", "수동 저장·삭제"):
        assert item in guide
    assert "R10.49.40" not in guide and "__GUIDE__" not in guide and "__PREPARE__" not in guide
    assert "$(cd .. && pwd -P)/server" in files["recovery/RECOVER.md"].decode()
    assert b"../../scripts/" not in files["recovery/RECOVER.md"]
    assert all(files["recovery/" + name] == (kit.SCRIPTS / name).read_bytes() for name in kit.RECOVERY)


def test_prior_server_or_bad_input_cannot_create_current_zip(tmp_path, handoff):
    local = tmp_path.resolve()
    with ZipFile(handoff) as archive:
        archive.extractall(local)
    source = local / kit.NAME
    path = source / "server/standard.tar.gz"
    path.write_bytes((source / "server/google.tar.gz").read_bytes())
    with pytest.raises(ValueError, match="Unreviewed release file"):
        kit.pack(source, local / handoff.name)
    assert not (local / handoff.name).exists()
    prior = kit.ROOT.parent / "output/Autograde-Python-Institution-R10.49.41"
    if prior.exists():
        with pytest.raises(ValueError, match="Unreviewed release file"):
            kit.pack(prior, local / handoff.name)
        assert not (local / handoff.name).exists()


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
    assert release["trial"] and not release["production_approved"] and release["source_files"] == 425
    installed = (root / "source/config/nginx-autograde-portal.conf.example").read_text()
    for key in ("zone=portal_drafts:2m rate=32r/s", "burst=160 delay=40", "error_page 429 = @practice_draft_busy",
                'add_header Retry-After "2" always;', "location @practice_draft_busy"):
        assert key in installed
    sentinel = root / "local"
    sentinel.write_bytes(b"preserve")
    assert prepare(edition).returncode and sentinel.read_bytes() == b"preserve"
    for option in ("--output", "--check"):
        result = json.loads(subprocess.check_output(
            [sys.executable, "-ISB", "python_source_4942.py", "--server", base / "server", option, work / "copy"],
            cwd=base / "recovery", timeout=60))
        assert result["ok"] and result["version"] == "R10.49.42"
        assert result["source_files"] == 422 and result["restored_files_checked"]
