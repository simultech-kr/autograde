"""The offline field handoff is testable without Docker, network or system setup."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_ubuntu_field_4927 as field
    from scripts.build_fast_classroom import ARCHIVES as classroom_archives
    from scripts.portal_update.lab_release import ARCHIVES as lab_archives
    from scripts.portal_update.ux_release import ARCHIVES as ux_archives
    from scripts.portal_update.next_release import ARCHIVES as portal_archives
finally:
    sys.path.pop(0)

prep = field.prep
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu field tool requires POSIX")


@pytest.mark.parametrize("version", [27, 28, 29, 30, 31, 38, 39, 40, 49, 50])
def test_real_cli_refuses_install_while_verifying_and_rejects_altered_release(tmp_path, version):
    tool = tmp_path / "prepare.pyz"
    tool.write_bytes(field.preparation(version))
    args = [sys.executable, "-ISB", tool, "--verify-only", "--edition", "google", "--bundle", tmp_path / "deps"]
    result = subprocess.run([*args, "--install-grader"], capture_output=True, timeout=20)
    assert result.returncode == 2 and not result.stdout and b"--install-grader" in result.stderr
    (tmp_path / "server").mkdir()
    (tmp_path / "server/google.tar.gz").write_bytes(b"old-release")
    result = subprocess.run(args, capture_output=True, timeout=20)
    assert result.returncode == 1 and not result.stdout and b"SHA-256" in result.stderr
    assert b"Traceback" not in result.stderr


@pytest.mark.parametrize("version", [27, 28, 29, 30, 31, 38, 39, 40, 49, 50])
def test_handoff_reproducible_self_contained_and_exclusive(tmp_path, monkeypatch, version):
    raw = {"standard.tar.gz": b"std", "google.tar.gz": b"google", "QA3.pyz": b"QA", "grader.pyz": b"amd"}
    reviewed = {name: pin.encode() for name, pin in field.comparison(version, "amd64").items()}
    raw.update(reviewed)
    settings = {"target": version, "review": tmp_path if reviewed else None}
    monkeypatch.setattr(prep, "pinned", lambda path, pin, size: raw[path.name])
    checked = []
    monkeypatch.setattr(prep, "locks", lambda kit, qa, ed: checked.append((kit, qa, ed)))
    guide = tmp_path / "guide.md"
    guide.write_text(f"R10.49.{version} x86-64")
    args = (tmp_path, tmp_path / "QA3.pyz", tmp_path / "grader.pyz", guide)
    target = tmp_path / "field.zip"
    digest = field.build(*args, target, **settings)
    assert checked == [(b"std", b"QA", "standard"), (b"google", b"QA", "google")]
    assert target.read_bytes() == field.archive(*args, **settings)
    if version == 27:
        assert target.read_bytes() == field.archive(*args)
    assert sha256(target.read_bytes()).hexdigest() == digest
    with ZipFile(target) as z:
        viewer = {"START.html"} if version >= 29 else set()
        assert set(z.namelist()) == {*viewer, *reviewed, "README.md", "SHA256SUMS", "QA3.pyz", "grader.pyz",
                                    "classroom.py", "prepare.pyz", "server/standard.tar.gz", "server/google.tar.gz"}
        sums = dict(row.split("  ")[::-1] for row in z.read("SHA256SUMS").decode().splitlines())
        assert sums == {name: sha256(z.read(name)).hexdigest() for name in z.namelist() if name != "SHA256SUMS"}
        with ZipFile(BytesIO(z.read("prepare.pyz"))) as p:
            if version >= 29:
                assert p.read("START.html") == z.read("START.html")
                viewer.add("field_result.py")
            for name, pin in reviewed.items():
                assert z.read(name) == pin
                assert name.encode() in p.read("__main__.py") and pin in p.read("__main__.py")
            assert set(p.namelist()) == {*viewer, "__main__.py", "classroom.py", "classroom_trial.py",
                                         "prepare_offline_classroom.py", "ubuntu_trial_guard_4920.py"}
            assert p.read("ubuntu_trial_guard_4920.py") == Path(prep.guard.__file__).read_bytes()
            assert p.read("classroom.py") == z.read("classroom.py")
            for name in ("__main__.py", "classroom.py"):
                source = p.read(name)
                assert field.pack._literal(source, "SERVERS") == field.RELEASES[version]
                assert f"R10.49.{version}".encode() in source
                for other in field.RELEASES.keys() - {version}:
                    assert f"R10.49.{other}".encode() not in source
                    assert all(pin.encode() not in source for pin in field.RELEASES[other].values())
                if version == 27:
                    original = prep if name == "__main__.py" else prep.classroom
                    assert source == Path(original.__file__).read_bytes()
            assert f'release="R10.49.{version}", mode="verify-only"'.encode() in p.read("__main__.py")
    with pytest.raises(prep.offline.Stop):
        field.build(*args, target, **settings)
    assert sha256(target.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("target", [28, 29, 30, 31, 38, 39, 40, 41, 44, 45, 46, 48, 49, 50])
def test_immutable_targets_reject_unknown_version_or_wrong_release(tmp_path, monkeypatch, target):
    assert field.RELEASES == {27: field.classroom_maintenance.CURRENT, 28: field.classroom_maintenance.RECEIPT,
                              29: field.classroom_maintenance.PORTAL, 30: field.classroom_maintenance.FEEDBACK,
                              31: field.classroom_web_policy.PRACTICE,
                              38: field.classroom_publication_policy.PUBLICATION,
                              39: field.classroom_performance_policy.PERFORMANCE,
                              40: field.classroom_transfer_policy.TRANSFER,
                              41: field.classroom_draft_policy.DRAFT,
                              44: field.QUIZ,
                              45: field.RECOVERY, 46: classroom_archives, 48: portal_archives,
                              49: lab_archives, 50: ux_archives}
    assert len({pin for pins in field.RELEASES.values() for pin in pins.values()}) == 30
    for unsupported in (32, 42, 43, 47, 51):
        with pytest.raises(ValueError, match="지원하지 않는"):
            field.preparation(unsupported)
    settings = {"target": target, "review": tmp_path if field.comparison(target, "amd64") else None}
    guide = tmp_path / "README.md"
    guide.write_text(f"R10.49.27\nR10.49.{target} is also available.")
    runner, grader = tmp_path / "QA3.pyz", tmp_path / "grader.pyz"

    def pin(path, expected, limit):
        if path.name in field.COMPARISON:
            assert expected == field.comparison(target, "amd64")[path.name]
            return b'checked review'
        if path == runner or path == grader:
            return b"checked tool"
        assert expected == field.RELEASES[target][path.name.split(".")[0]]
        if path.name == "google.tar.gz":
            raise prep.offline.Stop("wrong Google archive")
        return b"verified standard"

    monkeypatch.setattr(prep, "pinned", pin)
    monkeypatch.setattr(prep, "locks", lambda *a: {})
    dest = tmp_path / "target.zip"
    with pytest.raises(ValueError, match="설치 안내"):
        field.build(tmp_path, runner, grader, guide, dest, **settings)
    guide.write_text(f"R10.49.{target} x86-64")
    with pytest.raises(prep.offline.Stop, match="wrong Google archive"):
        field.build(tmp_path, runner, grader, guide, dest, **settings)
    assert not dest.exists()


def test_mixed_or_unreviewed_comparator_fails_before_packaging(tmp_path):
    with pytest.raises(ValueError, match="--review"):
        field.archive(tmp_path, None, None, None, target=29, review=tmp_path)
    with pytest.raises(ValueError, match="--review"):
        field.archive(tmp_path, None, None, None, target=30)
    (tmp_path / 'Autograde-Compare.pyz').write_bytes(b'wrong version')
    with pytest.raises(prep.offline.Stop, match="SHA-256"):
        field.archive(tmp_path, None, None, None, target=30, review=tmp_path)


@pytest.mark.parametrize("version,arch,digest", [
    (46, "arm64", "da7f05e19b8270e6074fbf6811cd8efa085b2b81b69cf0aa5e8fe724e6981933"),
    (46, "amd64", "6b654c76a0703771c919c9d070b2fd9c7fc223a09eda445bd2c2b34b83cd6553"),
    (48, "arm64", "eb3441fb8465b3f72192ac5c8de5f349d4de845fc2317aba348d8ae7d388245d"),
    (48, "amd64", "ff42d17944a89902d6d00744b38825b5bfd496374730d9a20b9adc90c2fbacb5"),
])
def test_issued_classroom_verifier_and_viewer_are_byte_identical(version, arch, digest):
    assert sha256(field.preparation(version, arch=arch)).hexdigest() == digest


@pytest.mark.parametrize("arch,machine", [("arm64", "aarch64"), ("amd64", "x86_64")])
def test_lab_archive_embeds_only_its_own_server_runner_and_architecture(arch, machine):
    runner = field.publication_field_runner.LAB_RUNNER
    assert runner == field.runner_hash(49) != field.runner_hash(48)
    assert field.comparison(49, arch) == {}
    bundle = field.ubuntu_arm_field.BUNDLES if arch == "arm64" else prep.BUNDLES
    with ZipFile(BytesIO(field.preparation(49, arch=arch))) as kit:
        for name in ("__main__.py", "classroom.py"):
            source = kit.read(name)
            assert field.pack._literal(source, "SERVERS") == lab_archives
            assert field.pack._literal(source, "RUNNER") == runner
            assert b"R10.49.49" in source and b"R10.49.48" not in source
        assert field.pack._literal(kit.read("__main__.py"), "BUNDLES") == bundle
        assert f'require(arch == "{arch}"'.encode() in kit.read("classroom.py")
        page = kit.read("START.html")
        config = json.loads(page.split(b'id="config">')[1].split(b"</script>")[0])
        assert config["servers"] == lab_archives and config["tool"] == runner
        assert config["ubuntu_arch"] == machine and config["transfers"] == bundle
        assert config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
        assert all(pin.encode() not in page for pin in (*portal_archives.values(), field.runner_hash(48)))
        assert b'id="examples">[]</script>' in page


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_exact_dependency_pack_for_selected_edition(tmp_path, monkeypatch, capsys, edition):
    (tmp_path / "server").mkdir()
    servers = {}
    bundles = {}
    for ed in prep.SERVERS:
        data = ed.encode()
        (tmp_path / "server" / f"{ed}.tar.gz").write_bytes(data)
        servers[ed] = sha256(data).hexdigest()
        bundles[ed] = sha256(b"bundle" + data).hexdigest()
    (tmp_path / "grader.pyz").write_bytes(b"grader")
    (tmp_path / "QA3.pyz").write_bytes(b"runner")
    monkeypatch.setattr(prep, "SERVERS", servers)
    monkeypatch.setattr(prep, "BUNDLES", bundles)
    monkeypatch.setattr(prep, "RUNNER", sha256(b"runner").hexdigest())
    monkeypatch.setitem(prep.grader.GRADERS, "amd64", sha256(b"grader").hexdigest())
    monkeypatch.setattr(prep, "locks", lambda kit, runner, ed: {})
    monkeypatch.setattr(prep.offline, "verify", lambda files, bundle: dict(production_approved=False))
    monkeypatch.setattr(prep, "activate", lambda *a: pytest.fail("verify-only called Docker"))
    args = SimpleNamespace(bundle=tmp_path / "bundle.zip", edition=edition, verify_only=True, rehearse=None)
    other = next(e for e in servers if e != edition)
    args.bundle.write_bytes(b"bundle" + other.encode())
    with pytest.raises(prep.offline.Stop, match="SHA-256"):
        prep.prepare(tmp_path, args)
    args.bundle.write_bytes(b"bundle" + edition.encode())
    prep.prepare(tmp_path, args)
    result = json.loads(capsys.readouterr().out)
    assert result == dict(release="R10.49.27", edition=edition, mode="verify-only", production_approved=False)
    (tmp_path / "grader.pyz").write_bytes(b"altered")
    with pytest.raises(prep.offline.Stop, match="grader.pyz"):
        prep.prepare(tmp_path, args)


@pytest.fixture
def activation(monkeypatch):
    monkeypatch.setattr(prep.sys, "version_info", (3, 12))
    monkeypatch.setattr(prep.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(prep.offline, "host", lambda: prep.TARGET)
    exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p: False if str(p) in ("/.dockerenv", "/run/.containerenv") else exists(p))
    monkeypatch.setattr(prep.grader, "local_environment", lambda: {"DOCKER_HOST": "unix:///test"})
    monkeypatch.setattr(prep.grader, "check_tools", lambda *a: None)
    monkeypatch.setattr(prep.offline, "verify", lambda *a: dict(target=prep.TARGET, wheels=17, npm_tarballs=68))
    monkeypatch.setattr(prep.offline, "probe", lambda *a: None)


@pytest.mark.parametrize("install", [False, True])
def test_activate_only_with_explicit_install_and_safe_shell_exports(tmp_path, monkeypatch, capsys, activation, install):
    cache = tmp_path / "cache ' $HOME"
    calls = []

    def check(stage, arch, flag, env):
        calls.append(((stage / "grader.pyz").read_bytes(), arch, flag, env))

    monkeypatch.setattr(prep.grader, "prepare", check)
    prep.activate({}, tmp_path / "pack", cache, b"bytes", install)
    assert calls == [(b"bytes", "amd64", install, {"DOCKER_HOST": "unix:///test"})]
    exports = shlex.split(capsys.readouterr().out)
    assert f"npm_config_cache={cache}/npm" in exports and "npm_config_offline=true" in exports
    assert "PIP_NO_INDEX=1" in exports
    with pytest.raises(prep.offline.Stop):
        prep.activate({}, tmp_path / "pack", cache, b"bytes", install)
    assert (cache / "verified.json").is_file() and len(calls) == 1


def test_failed_probe_does_not_emit_env_or_leave_partial_cache(tmp_path, monkeypatch, capsys, activation):
    cache = tmp_path / "new"

    def fail(*args):
        raise prep.grader.Stop("probe")

    monkeypatch.setattr(prep.grader, "prepare", fail)
    with pytest.raises(prep.grader.Stop, match="probe"):
        prep.activate({}, tmp_path / "pack", cache, b"bytes", True)
    assert not cache.exists() and not capsys.readouterr().out


def test_rehearsal_exclusive_embedded_import_and_existing_output_protected(tmp_path):
    tool = tmp_path / "prepare.pyz"
    tool.write_bytes(field.preparation())
    (tmp_path / "classroom.py").write_text("raise RuntimeError('external verifier loaded')")
    output = tmp_path / "previous"
    output.mkdir()
    (output / "report.json").write_bytes(b"preserved")
    args = [sys.executable, "-ISB", tool, "--edition", "standard", "--bundle", tmp_path / "deps",
            "--rehearse", output]
    for extra in (["--verify-only"], ["--cache", tmp_path / "cache"]):
        result = subprocess.run([*args, *extra], capture_output=True, cwd=tmp_path, timeout=20)
        assert result.returncode == 2 and b"--rehearse" in result.stderr
    result = subprocess.run([*args, "--install-grader"], capture_output=True, cwd=tmp_path, timeout=20)
    assert result.returncode == 1 and "새 경로" in result.stderr.decode()
    assert b"external verifier" not in result.stderr and not result.stdout
    assert (output / "report.json").read_bytes() == b"preserved"


@pytest.mark.parametrize("edition,install,failure", [
    ("standard", True, None), ("google", False, None),
    ("google", True, prep.classroom.Stop), ("standard", False, KeyboardInterrupt),
])
def test_rehearsal_temporary_offline_environment_and_retained_report(
        tmp_path, monkeypatch, capsys, activation, edition, install, failure):
    monkeypatch.setattr(prep, "pinned", lambda path, *a: path.name.encode())
    monkeypatch.setattr(prep, "locks", lambda *a: {})
    monkeypatch.setenv("npm_config_cache", "existing")
    monkeypatch.delenv("PIP_FIND_LINKS", raising=False)
    installed = []
    caches = []
    output = tmp_path / "reports"

    def probe(stage, arch, flag, env):
        installed.append((arch, flag))

    def runner(args, root, *, supervise):
        assert supervise is prep.guard.run
        assert installed == [("amd64", install)]
        assert root == tmp_path and args.output == output
        assert (args.edition, args.workers, args.run) == (edition, 4, True)
        cache = Path(os.environ["npm_config_cache"]).parent
        caches.append(cache)
        assert (cache / "verified.json").is_file()
        assert all(os.environ[key] == value for key, value in prep.offline.exports(cache).items())
        output.mkdir()
        (output / "report.json").write_bytes(b"current")
        if failure:
            raise failure("interrupted")

    monkeypatch.setattr(prep.grader, "prepare", probe)
    monkeypatch.setattr(prep.classroom, "rehearse", runner)
    args = SimpleNamespace(edition=edition, bundle=tmp_path / "deps", verify_only=False, rehearse=output,
                           install_grader=install)
    if failure:
        with pytest.raises(failure, match="interrupted"):
            prep.prepare(tmp_path, args)
    else:
        prep.prepare(tmp_path, args)
    assert len(caches) == 1 and not caches[0].parent.exists()
    assert os.environ["npm_config_cache"] == "existing" and "PIP_FIND_LINKS" not in os.environ
    assert not list(tmp_path.glob("*.env")) and "export " not in capsys.readouterr().out
    assert (output / "report.json").read_bytes() == b"current"
