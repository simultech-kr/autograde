"""Check the offline classwork checklist with pinned installers, synthetic Next assets and saved route flags."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("On-site verification requires POSIX files.", allow_module_level=True)

import test_gradebook_site as fixture
from test_history_site import _cli as run_cli
from scripts import build_classwork_site as site
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import classwork_release as release


def test_checker_pins_are_bound_to_the_new_pair_only(tmp_path):
    previous = tmp_path.resolve() / site.prior.FOLDER
    old = site.prior.build(previous)
    assert old["zip_sha256"] == "e761ea2ee8a181519a29b1044127a2bb76f5f5a0bef0e83e94ebecad3268d042"
    assert site.VERSION == release.COMMITS[2][:12] and site.prior.VERSION == release.COMMITS[1][:12]
    folder = tmp_path.resolve() / site.FOLDER
    received = site.build(folder)
    assert received == site.build(folder, check=True)
    assert site.pack(folder, check=True) == (received["zip_sha256"], folder.with_suffix(".zip").name)
    assert received["zip_sha256"] == "0ad92d1c52d6426ca8e47a8a92c5e1e71836805e5a410cae47662140edc14718"
    assert received["verified"] and not received["production_approved"]
    assert sha256((folder / site.COMMAND).read_bytes()).hexdigest() == site.PIN
    assert site.prior.build(previous, check=True) == old
    with pytest.raises(ValueError):
        site.build(previous, check=True)
    with ZipFile(folder.with_suffix(".zip")) as archive:
        expected = site.files()
        assert set(expected) == {"START.html", "SHA256SUMS", site.COMMAND}
        assert archive.namelist() == sorted(site.FOLDER + "/" + name for name in expected)
        for name, body in expected.items():
            assert archive.read(site.FOLDER + "/" + name) == body
            assert site.prior.VERSION.encode() not in body and site.prior.COMMAND.encode() not in body
            if name != "SHA256SUMS":
                assert f"{sha256(body).hexdigest()}  {name}\n".encode() in expected["SHA256SUMS"]
    html = expected["START.html"]
    assert b"default-src 'none'" in html
    for tag in (b"script", b"style"):
        text, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", html, re.S)
        pin = b64encode(sha256(text).digest())
        assert html.count(tag + b"-src 'sha256-" + pin + b"'") == 1
    with ZipFile(BytesIO(expected[site.COMMAND])) as cli:
        assert cli.namelist() == ["__main__.py"]
        program = cli.read("__main__.py")
    for digest, (_, step) in release.RELEASES.items():
        assert (digest.encode() in program) == (step == 2)
    assert all(name.encode() in html and text.encode() in html for name, text in site.TASKS)
    assert "SQLite 스키마 29를 유지합니다".encode() in html
    assert "DB가 29로 이전".encode() not in html
    assert "변경 없음".encode() in html and "변경 있음".encode() in html
    assert "다른 탭에서 같은 학생의 마감을".encode() in html
    assert "재확인이 나오면 멈추세요".encode() in html
    assert html.index(site.TASKS[0][0].encode()) < html.index(site.TASKS[1][0].encode())
    assert "‘마감 후 공개’로 설정한 별도 과제".encode() in html
    assert html.index("분반 마감 전에 두 학생 모두 제출".encode()) < html.index("그다음 첫 학생만 45분 연장".encode())
    assert all((pin[:16].encode() in html and pin.encode() in program)
               for pin in site.MANIFESTS.values())


@pytest.mark.parametrize("member", ["START.html", "SHA256SUMS", site.COMMAND, "extra", "archive"])
def test_never_overwrites_or_accepts_unreviewed_files(tmp_path, member):
    folder = tmp_path.resolve() / site.FOLDER
    with pytest.raises((ValueError, OSError)):
        site.build(folder, check=True)
    assert not list(tmp_path.iterdir())
    site.build(folder)
    item = folder.with_suffix(".zip") if member == "archive" else folder / member
    item.write_bytes(b"preserve")
    for check in (False, True):
        with pytest.raises((ValueError, OSError)):
            site.build(folder, check=check)
        assert item.read_bytes() == b"preserve"


def test_predecessor_template_changes_must_be_reviewed(monkeypatch):
    original = site.prior._template
    monkeypatch.setattr(site.prior, "_template", lambda name: original(name) + b" ")
    with pytest.raises(ValueError):
        site.files()


@pytest.fixture(scope="module", params=["standard", "google"])
def room(request):
    edition = request.param
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    kits = Path(location or site.ROOT.parent / "output") / ("Autograde-Portal-Review-" + site.VERSION)
    if not location and not kits.is_dir():
        pytest.skip("Supply the classwork review ZIPs for this fixture.")
    if not (site.ROOT / "web/node_modules/next/package.json").is_file():
        pytest.skip("This fixture requires the reviewed web dependencies.")
    raw = (kits / "candidate/portal" / f"Autograde-Portal-{edition}.zip").read_bytes()
    assert sha256(raw).hexdigest() == release.INSTALLERS[edition, 2]
    files = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    assert sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == site.MANIFESTS[edition]
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    assert release.RELEASES[sha256(canonical).hexdigest()] == (edition, 2)
    with TemporaryDirectory(prefix="ag-field-classwork-") as scratch:
        temp = Path(scratch).resolve()
        old, folder = temp / site.prior.FOLDER, temp / site.FOLDER
        site.prior.build(old)
        site.build(folder)
        root = temp / "시험 수업"
        root.mkdir(mode=0o700)
        (root / "run").mkdir()
        (root / "data").mkdir(mode=0o700)
        (root / "data/state.sqlite3").write_text(fixture.PRIVATE)
        for key, data in files.items():
            if key.startswith("source/"):
                path = temp / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        # Use the trusted repository's copy_source and synthetic Next outputs.
        # No dependencies are installed and no code from the fixture is imported.
        subprocess.run([sys.executable, "-ISB", "-c", fixture.REFERENCE, temp / "source", root],
                       cwd=site.ROOT, check=True, timeout=45)
        with ZipFile(root / "source" / fixture.site.WHEEL) as wheel:
            for key in wheel.namelist():
                if key.startswith("autograde/"):
                    path = root / fixture.APP / key.removeprefix("autograde/")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(wheel.read(key))
        yield root, edition
    assert not os.path.lexists(scratch)


def _cli(root, edition, raw=None, kit=site):
    return run_cli(root, edition, raw, kit=kit)


def test_matching_edition_and_diagnostic_inputs_are_read_only(room):
    root, edition = room
    before = fixture._snapshot(root)
    local = _cli(root, edition)
    assert local["installation"] == "verified" and local["routes"] == "not_checked" and local["ok"]
    assert _cli(root, edition, kit=site.prior)["installation"] == "release"
    assert _cli(root, "google" if edition == "standard" else "standard")["installation"] == "edition"
    saved = json.loads((site.ROOT / "docs/testing/assets/grade218" / (edition + ".json")).read_bytes())
    assert saved["passed"] and saved["target_sha256"] == release.INSTALLERS[edition, 2]
    assert saved["stale_report_rejected"] and saved["report_update"]["report_only_warning"]
    assert saved["resubmissions"]["stale_archive_rejected"] and saved["final_state"]["schema"] == 29
    response = dict(ok=True, result=dict(saved["routes"][-1], production_ready=False))
    assert _cli(root, edition, json.dumps(response).encode()) == dict(local, routes="passed", internal=[], https=[])
    response["ok"] = False
    response["result"]["https"]["api_route"] = False
    response["result"]["api_route_guidance"] = fixture.PRIVATE
    assert _cli(root, edition, json.dumps(response).encode()) == dict(
        local, ok=False, routes="failed", internal=[], https=["api_route"])
    response["result"]["internal"]["student_portal"] = False
    assert _cli(root, edition, json.dumps(response).encode()) == dict(
        local, ok=False, routes="failed", internal=["student_portal"], https=["api_route"])
    assert _cli(root, edition, b"{}")["routes"] == "invalid"
    assert fixture._snapshot(root) == before


def test_interrupted_upgrade_is_not_reported_as_a_working_installation(room):
    root, edition = room
    pending = root / "run/upgrade.json"
    with pending.open("x") as stream:
        stream.write(fixture.PRIVATE)
    try:
        before = fixture._snapshot(root)
        row = _cli(root, edition, json.dumps(fixture._response()).encode())
        assert row["installation"] == "state" and not row["ok"] and row["routes"] == "not_checked"
        assert fixture._snapshot(root) == before
    finally:
        pending.unlink()


@pytest.mark.parametrize("name, stage", [
    ("source/src/autograde/assignment_admin.py", "source"),
    ("source/src/autograde/backup_report_health.py", "source"),
    ("source/src/autograde/backup_health.py", "source"),
    (fixture.APP + "/instructor_web.py", "python"),
    (fixture.APP + "/backup_report_health.py", "python"),
    (fixture.APP + "/deployment_backup.py", "python"),
    ("source/src/autograde/instructor_student_deadlines.py", "source"),
    (fixture.APP + "/student_deadlines.py", "python"),
    (fixture.APP + "/instructor_student_deadlines.py", "python"),
    ("source/web/.next/BUILD_ID", "web"),
])
def test_rejects_changed_files_even_with_successful_routes(room, name, stage):
    root, edition = room
    with fixture._replace(root / name, fixture.PRIVATE.encode()):
        row = _cli(root, edition, json.dumps(fixture._response()).encode())
        assert row["installation"] == stage and not row["ok"] and row["routes"] == "not_checked"
