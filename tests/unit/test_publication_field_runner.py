"""R10.49.38 uses its reviewed Ubuntu checker; issued .31 tools must stay isolated."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_ubuntu_field_4927 as field
    from scripts import publication_field_runner as runner
    from scripts import ubuntu_room
finally:
    sys.path.pop(0)


def test_current_checker_embeds_the_complete_html_guard_and_shutdown_checks(tmp_path):
    tool = tmp_path / "QA38.pyz"
    cli = [sys.executable, "-IB", runner.__file__, tool]
    subprocess.run(cli, check=True)
    assert subprocess.run(cli, capture_output=True).returncode != 0
    assert tool.read_bytes() == runner.program()
    assert sha256(tool.read_bytes()).hexdigest() == runner.RUNNER != field.prep.RUNNER
    with ZipFile(tool) as kit:
        install = kit.read("tests/isolated/test_python_institution_install.py")
        assert b"from test_python_lesson_export import _expected_course_shell" in install
        assert b"_running_installation(run, source)" in install and b"portal_shutdown" in install
        path = tmp_path / "lab.py"
        path.write_bytes(kit.read("tests/isolated/test_python_lesson_export.py"))
        expected = runpy.run_path(str(path))["_expected_course_shell"]
        assert expected(b"_LEARNER_SAVE _EDITOR_PENDING").hex() == (
            "ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270")
        assert expected(b"_LEARNER_SAVE") != expected(b"_EDITOR_PENDING")
        assert sha256(kit.read("qa-requirements.txt")).hexdigest() == field.prep.offline.LOCK_PINS["qa-requirements.txt"]


def test_source_drift_stops_rebuild(monkeypatch):
    original = runner.pack._source
    monkeypatch.setattr(runner.pack, "_source",
                        lambda root, name: original(root, name) + (b"\n" if name.endswith("lesson_export.py") else b""))
    with pytest.raises(ValueError, match="R10.49.38"):
        runner.program()


@pytest.mark.parametrize("cpu,arch,wrong", [("amd64", "x86_64", "aarch64"), ("arm64", "aarch64", "x86_64")])
def test_runner_server_and_report_all_bound_to_the_same_cpu_release(tmp_path, cpu, arch, wrong):
    with ZipFile(BytesIO(field.preparation(38, arch=cpu))) as pkg:
        for filename in ("__main__.py", "classroom.py"):
            data = pkg.read(filename)
            assert field.pack._literal(data, "RUNNER") == runner.RUNNER
            assert field.pack._literal(data, "SERVERS") == field.RELEASES[38]
            assert field.prep.RUNNER.encode() not in data
        assert field.pack._literal(pkg.read("__main__.py"), "TARGET") == f"ubuntu-{cpu}"
        assert f'require(arch == "{cpu}"'.encode() in pkg.read("classroom.py")
        template = pkg.read("START.html")
        tool = tmp_path / "field_result.py"
        tool.write_bytes(pkg.read(tool.name))
    cfg = json.loads(template.split(b'id="config">')[1].split(b"</script>")[0])
    assert cfg["tool"] == runner.RUNNER and cfg["servers"] == field.RELEASES[38]
    assert cfg["ubuntu_arch"] == arch
    assert cfg["transfers"] == (field.ubuntu_arm_field.BUNDLES if cpu == "arm64" else field.prep.BUNDLES)
    render = runpy.run_path(str(tool))["page"]
    evidence = dict(arch=arch, os="Ubuntu 24.04 LTS", started_utc="2026-12-26T01:00:00+00:00",
                    python="3.12.5", runs=[dict(checks=cfg["checks"])], runner_sha256=runner.RUNNER)
    for edition, pin in field.RELEASES[38].items():
        record = dict(evidence, kit_sha256=pin)
        assert b'id="examples">[{' in render(template, record)
        for patch in (dict(arch=wrong), dict(runner_sha256=field.prep.RUNNER),
                      dict(kit_sha256=field.RELEASES[31][edition])):
            with pytest.raises(ValueError):
                render(template, {**record, **patch})


@pytest.mark.parametrize("cpu", ("amd64", "arm64"))
def test_wrong_runner_and_legacy_comparator_never_enter_publication_archive(tmp_path, cpu):
    dest = tmp_path.resolve()
    prior_tool = dest / "QA3.pyz"
    prior_tool.write_bytes(field.pack._archive(field.pack.issued_files(field.pack.ROOT)))
    assert sha256(prior_tool.read_bytes()).hexdigest() == field.prep.RUNNER
    guide = dest / "README.md"
    guide.write_text("R10.49.38 x86-64" if cpu == "amd64" else "R10.49.38 ARM64")
    with pytest.raises(ValueError, match="--review"):
        field.archive(dest, prior_tool, None, guide, target=38, arch=cpu, review=dest)
    with pytest.raises(field.prep.offline.Stop, match="QA3.pyz"):
        field.archive(dest, prior_tool, None, guide, target=38, arch=cpu)


@pytest.fixture(scope="module")
def released(tmp_path_factory):
    """Use the actual CPU-specific graders and dependency ZIPs. No Docker or network."""
    output = ROOT.parent / "output"
    prior = output / "Autograde-Ubuntu-Field-R10.49.31.zip"
    site = output / "Autograde-Python-Institution-R10.49.38/server"
    if not (prior.is_file() and site.is_dir() and os.name == "posix"):
        pytest.skip("Needs the approved .31 Ubuntu kit, .38 server pair and POSIX permissions")
    base = tmp_path_factory.mktemp("ubuntu-38").resolve()
    tool = base / "QA38.pyz"
    tool.write_bytes(runner.program())
    with ZipFile(prior) as old:
        prefix = prior.stem
        for cpu, label in (("amd64", "x86-64"), ("arm64", "ARM64")):
            dest = base / cpu
            dest.mkdir()
            raw = old.read(f"{prefix}/{cpu}/{prefix}-{cpu}.zip")
            assert sha256(raw).hexdigest() == ubuntu_room.KITS[cpu]
            installer = dest / "grader.pyz"
            with ZipFile(BytesIO(raw)) as previous:
                installer.write_bytes(previous.read("grader.pyz"))
            guide = dest / "GUIDE.md"
            guide.write_text(f"R10.49.38 {label}")
            archive = dest / "sample.zip"
            args = (site, tool, installer, guide)
            sha = field.build(*args, archive, target=38, arch=cpu)
            assert sha == sha256(field.archive(*args, target=38, arch=cpu)).hexdigest()
            with ZipFile(archive) as kit:
                assert not set(field.PRACTICE_COMPARISON).intersection(kit.namelist())
                assert kit.read("QA3.pyz") == tool.read_bytes()
                for name in ("QA3.pyz", "prepare.pyz", "server/standard.tar.gz", "server/google.tar.gz"):
                    kit.extract(name, dest)
            for edition, pin in ubuntu_room.BUNDLES[cpu].items():
                bundle = old.read(f"{prefix}/offline/{edition}/ubuntu-{cpu}.zip")
                assert sha256(bundle).hexdigest() == pin
                (dest / (edition + ".zip")).write_bytes(bundle)
    return base


@pytest.mark.parametrize("cpu,wrong", [("amd64", "arm64"), ("arm64", "amd64")])
@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_release_cli_checks_every_offline_member_and_refuses_mixed_bundles(released, cpu, wrong, edition, other):
    folder = released / cpu
    command = [sys.executable, "-ISB", folder / "prepare.pyz", "--verify-only", "--edition", edition, "--bundle"]
    for wrong_file in (folder / f"{other}.zip", released / wrong / f"{edition}.zip"):
        denied = subprocess.run([*command, wrong_file], cwd=folder, capture_output=True, timeout=60)
        assert denied.returncode == 1 and not denied.stdout and b"SHA-256" in denied.stderr
    reply = subprocess.check_output([*command, folder / f"{edition}.zip"], cwd=folder, timeout=60)
    assert json.loads(reply) == dict(mode="verify-only", production_approved=False, target=f"ubuntu-{cpu}",
                                     release="R10.49.38", edition=edition, sha256=ubuntu_room.BUNDLES[cpu][edition],
                                     npm_tarballs=68, wheels=17 if edition == "standard" else 25)
