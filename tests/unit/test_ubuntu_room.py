"""Portable handoff checks. No system services or identity information are required."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import ubuntu_room as room, ubuntu_arm_field as arm, ubuntu_prepare_4927 as x86
from scripts import build_ubuntu_field_4927 as field
from scripts import build_ubuntu_room as delivery


def test_release_uses_the_two_verified_dependency_sets():
    assert room.BUNDLES == {"amd64": x86.BUNDLES, "arm64": arm.BUNDLES}
    assert room.VERSION == "R10.49.31"
    assert len(set(room.KITS.values())) == 2
    assert len({v for bundles in room.BUNDLES.values() for v in bundles.values()}) == 4


def test_combined_record_is_only_the_four_real_ubuntu_trials():
    raw = delivery.measurement_page()
    embedded = raw.split(b'id="examples">', 1)[1].split(b"</script>", 1)[0]
    rows = json.loads(embedded)
    assert len(rows) == 4
    assert "가상 머신" in raw.decode()
    assert {delivery.field_briefing.identity(item, target=31) for item in rows} == {
        (edition, "aarch64", workers) for edition in ("standard", "google") for workers in (4, 8)
    }
    assert all(item["synthetic"] and not item["production_approved"] for item in rows)


def test_does_not_relabel_a_trial_if_its_source_is_changed(monkeypatch):
    monkeypatch.setitem(delivery.MEASUREMENTS, ("standard", 4), delivery.MEASUREMENTS["google", 4])
    with pytest.raises(ValueError, match="standard-ubuntu-4"):
        delivery.measurement_page()


@pytest.mark.parametrize("cpu,arch", [("amd64", "x86_64"), ("arm64", "aarch64")])
def test_hardware_detection_refuses_wrong_os_or_account(monkeypatch, cpu, arch):
    monkeypatch.setattr(room.sys, "platform", "linux")
    monkeypatch.setattr(room.sys, "version_info", (3, 12, 1))
    info = {"ID": "ubuntu", "VERSION_ID": "24.04"}
    monkeypatch.setattr(room.platform, "freedesktop_os_release", lambda: info)
    monkeypatch.setattr(room.platform, "machine", lambda: arch)
    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)
    assert room.target() == cpu
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    with pytest.raises(ValueError, match="sudo"):
        room.target()
    info.update(ID="debian")
    with pytest.raises(ValueError, match="24.04"):
        room.target()
    info.update(ID="ubuntu", VERSION_ID="22.04")
    with pytest.raises(ValueError, match="24.04"):
        room.target()


@pytest.fixture
def media(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "오프라인 수업"
    cpu = "arm64"
    kit = root / cpu / f"Autograde-Ubuntu-Field-{room.VERSION}-{cpu}.zip"
    kit.parent.mkdir(parents=True)
    with ZipFile(kit, "x") as z:
        z.writestr("prepare.pyz", b"verified")
    source = root / "offline" / "standard" / "ubuntu-arm64.zip"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"source")
    monkeypatch.setitem(room.KITS, cpu, sha256(kit.read_bytes()).hexdigest())
    monkeypatch.setitem(room.BUNDLES[cpu], "standard", sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(room, "target", lambda: cpu)
    monkeypatch.setattr(Path, "home", lambda: root)
    return root, kit, source


def options(rehearse=False, install=False, workers=None):
    return SimpleNamespace(edition="standard", rehearse=rehearse, install_grader=install, workers=workers)


@pytest.fixture
def portable(media, monkeypatch):
    root, kit, bundle = media
    with ZipFile(kit, "a") as inner:
        inner.writestr("START.html", b"preview")
        inner.writestr("README.md", b"guide")
    monkeypatch.setattr(room, "KITS", {"arm64": sha256(kit.read_bytes()).hexdigest()})
    digest = sha256(bundle.read_bytes()).hexdigest()
    monkeypatch.setattr(room, "BUNDLES", {"arm64": {"standard": digest}})
    return root, root / "offline", root / "room.zip"


def test_reproducible_portable_delivery_preserves_existing_output(portable):
    kits, offline, dest = portable
    digest = delivery.build(*portable)
    assert delivery.build(*portable, check=True) == digest
    assert delivery.build(kits, offline, kits / "copy.zip") == digest
    with pytest.raises(FileExistsError):
        delivery.build(*portable)
    assert sha256(dest.read_bytes()).hexdigest() == digest
    with ZipFile(dest) as archive:
        prefix = delivery.NAME + "/"
        sums = archive.read(prefix + "SHA256SUMS").decode().splitlines()
        assert len(sums) == len(archive.namelist()) - 1 == 8
        for line in sums:
            expected, name = line.split("  ")
            assert sha256(archive.read(prefix + name)).hexdigest() == expected


@pytest.mark.parametrize("change", ["extra", "missing", "modified", "source"])
def test_portable_delivery_rejects_incomplete_or_changed_bytes(portable, change):
    kits, offline, dest = portable
    delivery.build(*portable)
    if change == "source":
        (offline / "standard/ubuntu-arm64.zip").write_bytes(b"changed")
        output = kits / "bad.zip"
        with pytest.raises(ValueError):
            delivery.build(kits, offline, output)
        assert not output.exists()
    else:
        original = dest.rename(kits / "good.zip")
        with ZipFile(original) as archive, ZipFile(dest, "x") as edited:
            for info in archive.infolist():
                data = archive.read(info)
                if info.filename.endswith("/check-lab.py"):
                    if change == "missing":
                        continue
                    if change == "modified":
                        data = data[:-1] + b"!"
                edited.writestr(info, data)
            if change == "extra":
                edited.writestr(delivery.NAME + "/unlisted", b"?")
    with pytest.raises((ValueError, KeyError)):
        delivery.build(*portable, check=True)


@pytest.mark.parametrize("problem", ["kit", "archive", "swapped", "missing", "link"])
def test_rejects_bad_media_before_execution(media, problem, monkeypatch):
    root, kit, archive = media
    monkeypatch.setattr(room.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected machine access"))
    if problem in ("kit", "archive"):
        f = kit if problem == "kit" else archive
        f.write_bytes(f.read_bytes()[:-1] + b"!")
    elif problem == "swapped":
        archive.write_bytes(b"google")
    else:
        src = archive.rename(archive.with_suffix(".saved"))
        if problem == "link":
            archive.symlink_to(src)
    with pytest.raises(ValueError, match="원본"):
        room.execute(root, options(True, True))


@pytest.mark.parametrize("case", ["check", "rehearsal", "verify-failure", "wrong-receipt", "failed",
                                  "missing-result", "existing"])
def test_execution_sequence_requires_complete_results_and_does_not_reuse_output(media, case, monkeypatch):
    root, _, _ = media
    commands = []
    spaces = []
    fallback = root / "autograde-test-31-standard-stamp-suffix"
    monkeypatch.setattr(room, "datetime", SimpleNamespace(now=lambda: SimpleNamespace(strftime=lambda _: "stamp")))
    monkeypatch.setattr(room.secrets, "token_hex", lambda _: "suffix")

    def run(cmd, *, cwd, **kwargs):
        commands.append(cmd)
        spaces.append(cwd)
        assert cwd != root and (cwd / "prepare.pyz").read_bytes() == b"verified"
        assert cmd[:3] == [room.sys.executable, "-ISB", cwd / "prepare.pyz"]
        if len(commands) == 1:
            assert cmd[-1] == "--verify-only"
            assert "--install-grader" not in cmd
            record = dict(mode="verify-only", edition="standard", sha256=room.BUNDLES["arm64"]["standard"],
                          release=room.VERSION, target="ubuntu-amd64" if case == "wrong-receipt" else "ubuntu-arm64",
                          wheels=17, npm_tarballs=68)
            return SimpleNamespace(returncode=int(case == "verify-failure"), stdout=json.dumps(record))
        assert cmd[-5:] == ["--install-grader", "--workers", "8", "--rehearse", fallback]
        fallback.mkdir()
        (fallback / "report.json").write_bytes(b"{}")
        if case != "missing-result":
            (fallback / "RESULT.html").write_bytes(b"complete")
        return SimpleNamespace(returncode=int(case == "failed"))

    monkeypatch.setattr(room.subprocess, "run", run)
    if case == "existing":
        fallback.mkdir()
        (fallback / "RESULT.html").write_bytes(b"old")
    if case in {"wrong-receipt", "existing", "missing-result"}:
        with pytest.raises(ValueError):
            room.execute(root, options(True, True, 8))
    else:
        assert room.execute(root, options() if case == "check" else options(True, True, 8)) == int(
            case in {"verify-failure", "failed"})
    assert not any(p.exists() for p in spaces)
    assert len(commands) == (2 if case in {"rehearsal", "failed", "missing-result"} else 1)
    if case == "existing":
        assert (fallback / "RESULT.html").read_bytes() == b"old"


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_actual_field_media_has_correct_pins_and_launch_program(arch, tmp_path):
    path = os.environ.get("AUTOGRADE_UBUNTU_ROOM")
    if not path:
        pytest.skip("Supply the complete field media for byte-level validation")
    root = Path(path)
    assert (root / "check-lab.py").read_bytes() == Path(room.__file__).read_bytes()
    for edition in ("standard", "google"):
        work = tmp_path.resolve() / edition
        work.mkdir()
        bundle = room.stage(root, work, arch, edition)
        source = work / "prepare.pyz"
        assert source.read_bytes() == field.preparation(31, arch=arch)
        with ZipFile(source) as z:
            assert z.read("START.html") == (work / "START.html").read_bytes()
        assert sha256(bundle.read_bytes()).hexdigest() == room.BUNDLES[arch][edition]
        assert sha256((work / "grader.pyz").read_bytes()).hexdigest() == x86.grader.GRADERS[arch]
