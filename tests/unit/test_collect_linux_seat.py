"""Only matching installation and real seat checks can create an Ubuntu handoff."""
from hashlib import sha256
from copy import deepcopy
import json
from zipfile import ZipFile

import pytest

from scripts.ide import collect_linux_seat as kit
from scripts.ide import seat_receipts, verify_windows_portal as wsl


@pytest.fixture
def evidence(tmp_path):
    folder = tmp_path / "trial"
    folder.mkdir()
    archive = kit.probe["ARCHIVE"]
    for name in kit.probe["FILES"]:
        (folder / name).write_bytes(b"test")
    code = sha256(b"test").hexdigest()
    identity = dict(status="unsigned-trial", licenseReviewComplete=False, baseArchiveSha256=kit.BASE_PIN,
                    extensionVersion=kit.VERSION, payloadSha256=kit.PAYLOAD, platform="linux-x64",
                    archiveSha256=code, vsixSha256="a"*64)
    (folder / "trial.json").write_text(json.dumps(identity))
    (folder / (archive + ".sha256")).write_text(f"{code}  {archive}\n")
    sums = folder / "SHA256SUMS"
    sums.write_text("".join(f"{kit.probe['sha'](folder / name)}  {name}\n" for name in sorted(kit.probe["FILES"])))
    pin = kit.probe["sha"](sums)
    classroom = dict(synthetic=True, deployment_ready=False, installation="fresh-and-recheck",
                     status="unsigned-trial", launch="x11", archiveSha256=code, classroomSha256=pin,
                     vsixSha256="a"*64, readyChecks=3, ubuntuImage="ubuntu", image="grader",
                     result=dict(version=kit.VERSION, scores=[60, 100], previousBest=60, localRequests=0,
                                 feedback=["main.py:1:8", "main.py:3"], material=dict(downloaded=1, reused=1),
                                 practiceExamples=True, syntheticSemesterExport=True))
    gui = dict(extension=kit.VERSION, passed=True, synthetic=True, production_approved=False, scratch_removed=True,
               linux_ide_sha256=code, linux_sums_sha256=pin, ubuntu_image="ubuntu", image="grader",
               client="linux-x64-x11", students=2, empty_after_exit=3, clean_exits=2, interrupted_exits=1,
               saved_dirty_editor=True, replacement_restore=True, unique_receipts=5, scores=[],
               operator_zip="standard", archive_sha256=seat_receipts.SERVERS["disabled"],
               api_outcomes={"classroom-poll 200": 9},
               classroom_polling={"mode": "disabled", "scopes": [
                   dict(session=n, workspace=w, disabled_404=0, command_ok=6 if n == 1 else 1,
                        continued_ms=22000 if n == 1 else 0) for n, w in seat_receipts.LINUX_SCOPES]})
    for i, (seat, score, best) in enumerate([("A", 60, None), ("A", 100, 60), ("A", 60, 100),
                                             ("B", 100, None), ("A", 100, 100)], 1):
        raw = b"\x89PNG\r\n\x1a\n" + bytes([i])
        path = tmp_path / f"score-{i}.png"
        path.write_bytes(raw)
        gui["scores"].append(dict(seat=seat, score=score, previous_best=best, capture=path.name,
                                  sha256=sha256(raw).hexdigest()))
    return folder, identity, pin, classroom, gui


@pytest.mark.parametrize("where,key,value", [
    (1, "licenseReviewComplete", True), (1, "baseArchiveSha256", "a"*64), (1, "platform", "macos"),
    (3, "image", "other"), (3, "ubuntuImage", "other"), (3, "synthetic", 1),
    (3, "readyChecks", 2), (3, "deployment_ready", True), (3, "vsixSha256", "unknown"),
    (4, "passed", False), (4, "production_approved", True), (4, "linux_ide_sha256", "b"*64),
    (4, "empty_after_exit", 2), (4, "interrupted_exits", 0), (4, "unique_receipts", 4),
    (4, "scores", []), (4, "scratch_removed", False), (4, "replacement_restore", False),
])
def test_stale_release_or_incomplete_run_is_rejected(evidence, where, key, value):
    evidence[where][key] = value
    with pytest.raises(ValueError):
        kit.verify(*evidence[1:])


@pytest.mark.parametrize("key,value", [("capture", "../score-1.png"), ("seat", "B"),
                                        ("score", 100), ("previous_best", 60)])
def test_wrong_resubmission_or_untrusted_capture(evidence, key, value):
    evidence[4]["scores"][2][key] = value
    with pytest.raises(ValueError):
        kit.verify(*evidence[1:])


def legacy_summary(gui):
    old = deepcopy(gui)
    old["archive_sha256"] = seat_receipts.SERVERS["legacy"]
    old["classroom_polling"]["mode"] = "legacy"
    old["api_outcomes"]["screen-share disabled 404"] = 4
    for row in old["classroom_polling"]["scopes"]:
        row["disabled_404"] = 1
    return old


@pytest.mark.parametrize("problem", [
    None, "source", "wrong_server", "windows_tested", "wslg_tested", "sandbox", "image",
    "wsl_zip_sha256", "client", "linux_sums_sha256", "scratch_removed", "capture",
    "screen_share_supported", "share_request",
])
def test_sealed_wsl_portal_recheck_is_read_only(evidence, tmp_path, monkeypatch, problem):
    archive = tmp_path / wsl.build.BUNDLE
    archive.write_bytes(b"fixture")
    monkeypatch.setattr(wsl.build, "EXPECTED", sha256(b"fixture").hexdigest())
    delivery = wsl.build.delivery
    current = evidence[-1]
    current.update(client="wsl2-x64-x11", wsl_zip_sha256=wsl.build.EXPECTED, windows_tested=False,
                   wslg_tested=False, screen_share_supported=False, sandbox="user-namespace",
                   ubuntu_image=wsl.GUEST, image=wsl.GRADER,
                   linux_ide_sha256=delivery.PINS[delivery.seat.LINUX],
                   linux_sums_sha256=sha256(delivery.sums(delivery.PINS)).hexdigest())
    old = legacy_summary(current)
    if problem != "share_request":
        del old["api_outcomes"]["screen-share disabled 404"]
        for row in old["classroom_polling"]["scopes"]:
            row["disabled_404"] = 0
    if problem == "source":
        archive.write_bytes(b"repacked")
    elif problem == "wrong_server":
        old = current
    elif problem and problem not in ("capture", "share_request"):
        old[problem] = not old[problem] if type(old[problem]) is bool else "unexpected"
    for name, report in (("new", current), ("old", old)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "summary.json").write_text(json.dumps(report))
        for file in tmp_path.glob("score-*.png"):
            (folder / file.name).write_bytes(file.read_bytes())
    if problem == "capture":
        (tmp_path / "old/score-3.png").write_bytes(b"changed")

    def snapshot():
        return {file: file.read_bytes() for file in tmp_path.rglob("*") if file.is_file()}

    before = snapshot()
    if problem:
        with pytest.raises(ValueError):
            wsl.verify(archive, tmp_path / "new", tmp_path / "old")
    else:
        result = wsl.verify(archive, tmp_path / "new", tmp_path / "old")
        assert result["checks"]["legacy"]["disabled_404"] == 0
        assert result["checks"]["disabled"]["disabled_404"] == 0
        assert result["production_approved"] is result["wslg_tested"] is False
    assert snapshot() == before


@pytest.mark.parametrize("problem", ["continued", "missing", "count", "unexpected", "pin",
                                     "repeated", "inactive", "clock", "bool", "old_mode"])
def test_both_servers_and_complete_scopes_are_required(evidence, problem):
    _, identity, pin, classroom, current = evidence
    gui = legacy_summary(current)
    rows = gui["classroom_polling"]["scopes"]
    if problem == "continued":
        rows[0]["continued_ms"] = 15001
    elif problem == "missing":
        rows.pop()
    elif problem == "count":
        gui["api_outcomes"]["classroom-poll 200"] -= 1
    elif problem == "unexpected":
        gui["api_outcomes"]["screen-share 200"] = 1
    elif problem == "pin":
        gui["archive_sha256"] = current["archive_sha256"]
    elif problem == "repeated":
        rows[-1]["disabled_404"] += 1
    elif problem == "inactive":
        rows[1]["command_ok"] = 0
    elif problem == "clock":
        rows[-1]["continued_ms"] = -1
    elif problem == "bool":
        rows[0]["disabled_404"] = True
    else:
        gui["classroom_polling"]["mode"] = "disabled"
    with pytest.raises(ValueError):
        kit.verify(identity, pin, classroom, gui, policy="legacy")


def test_handoff_omits_private_files_and_keeps_existing_output(tmp_path, evidence):
    folder, _, pin, classroom, gui = evidence
    (folder / "private.log").write_text("private")
    one, two, out = tmp_path / "demo.json", tmp_path / "gui.json", tmp_path / "delivery"
    one.write_text(json.dumps(classroom))
    two.write_text(json.dumps(gui))
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps(legacy_summary(gui)))
    with pytest.raises(ValueError):
        kit.collect(folder, pin, one, two, out, legacy_gui=two)
    assert not out.exists()
    result = kit.collect(folder, pin, one, two, out, legacy_gui=legacy)
    assert "0.5.41" in (out / "START.html").read_text() and "공유 시작" in (out / "START.html").read_text()
    name = next(iter(out.glob("*.zip"))).name
    assert set(result["files"]) == {name, "START.html"}
    assert {p.name for p in out.iterdir()} == {name, "START.html", "SHA256SUMS"}
    with ZipFile(out / name) as z:
        assert {n.split("/")[1] for n in z.namelist()} == kit.probe["FILES"] | {"SHA256SUMS"}
    with pytest.raises(FileExistsError):
        kit.collect(folder, pin, one, two, out, legacy_gui=legacy)
    (tmp_path / "score-4.png").write_bytes(b"edited")
    with pytest.raises(ValueError):
        kit.collect(folder, pin, one, two, tmp_path / "mismatch", legacy_gui=legacy)
    assert not (tmp_path / "mismatch").exists()
