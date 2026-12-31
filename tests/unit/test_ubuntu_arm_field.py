"""Exercise the ARM-only field kit offline. Optional real inputs use AUTOGRADE_ARM_FIELD_DIR."""
from hashlib import sha256, sha512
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
    from scripts import build_ubuntu_field_4927 as field, ubuntu_arm_field as arm
finally:
    sys.path.pop(0)

prep = field.prep
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu field tool requires POSIX")


def test_arm_archive_specializes_both_stages_without_modifying_amd64(tmp_path, monkeypatch):
    baseline = field.preparation(31)
    with ZipFile(BytesIO(field.preparation(31, arch="arm64"))) as kit:
        main = kit.read("__main__.py")
        assert field.pack._literal(main, "TARGET") == arm.TARGET
        assert field.pack._literal(main, "BUNDLES") == arm.BUNDLES
        assert field.pack._literal(main, "SERVERS") == arm.policy.PRACTICE
        assert b'grader.GRADERS["arm64"]' in main and b'grader.prepare(stage, "arm64"' in main
        assert b"amd64" not in main and b"Autograde-Compare" not in main
        page = kit.read("START.html")
        config = json.loads(page.split(b'id="config">')[1].split(b"</script>")[0])
        assert config["ubuntu_arch"] == "aarch64" and config["transfers"] == arm.BUNDLES
        assert config["ubuntu_bundle"] == "ubuntu-arm64.zip"
        tool = tmp_path / "offline.py"
        tool.write_bytes(kit.read("prepare_offline_classroom.py"))
    offline = runpy.run_path(str(tool))
    assert offline["TARGETS"] == {arm.TARGET: arm.SPEC}
    for origin, pin in arm.MANIFESTS.items():
        assert offline["MANIFEST_PINS_4918"][origin][arm.TARGET] == pin
    assert arm.TARGET not in prep.offline.TARGETS and field.preparation(31) == baseline
    monkeypatch.setattr(sys, "platform", "linux")
    release = dict(ID="ubuntu", VERSION_ID="24.04")
    monkeypatch.setattr(offline["platform"], "freedesktop_os_release", lambda: release)
    monkeypatch.setattr(offline["platform"], "machine", lambda: "x86_64")
    with pytest.raises(offline["Stop"]):
        offline["host"]()
    monkeypatch.setattr(offline["platform"], "machine", lambda: "aarch64")
    assert offline["host"]() == arm.TARGET
    release["VERSION_ID"] = "22.04"
    with pytest.raises(offline["Stop"]):
        offline["host"]()


@pytest.mark.parametrize("arch,wrong,expected", [("arm64", "x86_64", "ARM64"), ("amd64", "aarch64", "x86-64")])
def test_classroom_cli_refuses_wrong_cpu_before_probing_tools(tmp_path, monkeypatch, arch, wrong, expected):
    tool = tmp_path / "classroom.py"
    with ZipFile(BytesIO(field.preparation(31, arch=arch))) as archive:
        tool.write_bytes(archive.read("classroom.py"))
    offline = runpy.run_path(str(tool))
    preflight = offline["preflight"]
    monkeypatch.setattr(offline["sys"], "platform", "linux")
    monkeypatch.setattr(offline["os"], "geteuid", lambda: 1000)
    monkeypatch.setattr(offline["platform"], "freedesktop_os_release", lambda: dict(ID="ubuntu", VERSION_ID="24.04"))
    monkeypatch.setattr(offline["platform"], "machine", lambda: wrong)
    monkeypatch.setitem(preflight.__globals__, "check_clock", lambda: None)
    monkeypatch.setitem(preflight.__globals__, "find_spec", lambda _: None)
    with pytest.raises(offline["Stop"], match=expected):
        preflight()
    monkeypatch.setattr(offline["platform"], "machine", lambda: "aarch64" if arch == "arm64" else "x86_64")
    with pytest.raises(offline["Stop"], match="venv"):
        preflight()


def test_arm_release_and_comparator_cannot_be_swapped(tmp_path):
    for target in (27, 28, 29, 30):
        with pytest.raises(ValueError):
            field.preparation(target, arch="arm64")
    with pytest.raises(ValueError, match="--review"):
        field.archive(tmp_path, None, None, None, target=31, review=tmp_path, arch="arm64")
    with pytest.raises(ValueError, match="--review"):
        field.archive(tmp_path, None, None, None, target=31, arch="amd64")
    assert set(arm.BUNDLES.values()).isdisjoint(prep.BUNDLES.values())
    with pytest.raises(prep.offline.Stop):
        arm.packages({"qa-requirements.txt": b"", "server-requirements.txt": b"",
                      "uv.lock": b"package = []", "package-lock.json": b'{"packages":{}}'})


def test_arm_build_checks_every_native_and_common_member_before_publish(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for name in ("standard.tar.gz", "QA3.pyz"):
        (root / name).write_bytes(name.encode())
    monkeypatch.setitem(arm.policy.PRACTICE, "standard", sha256(b"standard.tar.gz").hexdigest())
    monkeypatch.setattr(prep, "RUNNER", sha256(b"QA3.pyz").hexdigest())
    monkeypatch.setattr(prep, "locks", lambda *_: {})
    package = prep.offline.Package
    shared = package("wheels/shared.whl", "", sha256(b"public").hexdigest(), "sha256")
    native = package("npm/native/linux-arm64.tgz", "", sha512(b"arm").hexdigest(), "sha512")
    monkeypatch.setattr(arm, "packages", lambda _: (b"listing", [shared, native]))
    monkeypatch.setattr(prep.offline, "fetch", lambda *_: pytest.fail("local build accessed network"))
    common = root / "ubuntu-amd64.zip"
    target = root / "ubuntu-arm64.zip"
    local = root / "linux-arm64.tgz"

    def build():
        return arm.build(root, root / "QA3.pyz", common, target, edition="standard", native=root)

    local.write_bytes(b"x86")
    for payload in (b"renamed", b"public"):
        with ZipFile(common, "w") as z:
            prep.offline.write_member(z, shared.member, payload)
        monkeypatch.setitem(prep.BUNDLES, "standard", sha256(common.read_bytes()).hexdigest())
        with pytest.raises(prep.offline.Stop, match="지문 불일치") as problem:
            build()
        assert (native if payload == b"public" else shared).member in str(problem.value)
        assert not target.exists()
    local.write_bytes(b"arm")
    with pytest.raises(prep.offline.Stop, match="SHA-256"):
        build()  # Correct per-member hashes alone cannot authorize a new ZIP.
    assert not target.exists()
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        for key, value in [(prep.offline.MANIFEST, b"listing"), (shared.member, b"public"), (native.member, b"arm")]:
            prep.offline.write_member(z, key, value)
    monkeypatch.setitem(arm.BUNDLES, "standard", sha256(raw.getvalue()).hexdigest())
    assert build() == arm.BUNDLES["standard"] and target.read_bytes() == raw.getvalue()
    with pytest.raises(prep.offline.Stop):
        build()
    assert target.read_bytes() == raw.getvalue()


@pytest.fixture(scope="module")
def actual(tmp_path_factory):
    name = os.environ.get("AUTOGRADE_ARM_FIELD_DIR")
    if not name:
        pytest.skip("Set AUTOGRADE_ARM_FIELD_DIR to a folder with both final kits, armdeps/incoming and prior/QA3.pyz")
    base = Path(name).resolve(strict=True)
    server = Path(os.environ.get("AUTOGRADE_ARM_FIELD_SERVERS", ROOT.parent / "output/Autograde-Python-Portal-Practice/server"))
    common = Path(os.environ.get("AUTOGRADE_ARM_FIELD_OFFLINE", ROOT.parent / "output/Autograde-Ubuntu-Field-R10.49.30/offline"))
    native = base / "armdeps/incoming"
    runner = base / "prior/QA3.pyz"
    work = tmp_path_factory.mktemp("field-kits").resolve()
    for arch in ("arm64", "amd64"):
        root = work / arch
        (root / "server").mkdir(parents=True)
        archive = base / f"final/{arch}/Autograde-Ubuntu-Field-R10.49.31-{arch}.zip"
        with ZipFile(archive) as kit:
            review = field.comparison(31, arch)
            assert set(field.PRACTICE_COMPARISON).intersection(kit.namelist()) == set(review)
            assert kit.read("prepare.pyz") == field.preparation(31, arch=arch)
            assert kit.read("classroom.py") == field.classroom_source(31, arch=arch)
            for key in ("prepare.pyz", "grader.pyz", "QA3.pyz", "server/standard.tar.gz", "server/google.tar.gz",
                        "README.md", *review):
                (root / key).write_bytes(kit.read(key))
        assert (root / "QA3.pyz").read_bytes() == runner.read_bytes()
    bundles = {"arm64": {}, "amd64": {}}
    for edition in arm.BUNDLES:
        old = common / edition / "ubuntu-amd64.zip"
        dest = work / (edition + ".zip")
        assert arm.build(server, runner, old, dest, edition=edition, native=native) == arm.BUNDLES[edition]
        with ZipFile(old) as amd, ZipFile(dest) as aarch:
            added = set(aarch.namelist()) - set(amd.namelist())
            assert len(added) == 5
            for name in added:
                assert aarch.read(name) == (native / Path(name).name).read_bytes()
        bundles["arm64"][edition] = dest
        bundles["amd64"][edition] = old
    return work, bundles


@pytest.mark.parametrize("arch,other", [("amd64", "arm64"), ("arm64", "amd64")])
def test_real_builder_rejects_wrong_cpu_guide_and_grader(actual, arch, other):
    work, _ = actual
    root = work / arch
    options = dict(target=31, arch=arch, review=root if arch == "amd64" else None)
    with pytest.raises(prep.offline.Stop, match="grader.pyz SHA-256"):
        field.archive(root / "server", root / "QA3.pyz", work / other / "grader.pyz", root / "README.md", **options)
    with pytest.raises(ValueError, match="CPU"):
        field.archive(root / "server", root / "QA3.pyz", root / "grader.pyz", work / other / "README.md", **options)


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
@pytest.mark.parametrize("arch,wrong", [("amd64", "arm64"), ("arm64", "amd64")])
def test_packaged_installer_accepts_only_the_paired_architecture_and_edition(actual, edition, other, arch, wrong):
    work, bundles = actual
    root = work / arch
    expected = arm.BUNDLES if arch == "arm64" else prep.BUNDLES
    args = [sys.executable, "-ISB", root / "prepare.pyz", "--verify-only", "--edition", edition, "--bundle"]
    for bad in (bundles[arch][other], bundles[wrong][edition]):
        result = subprocess.run([*args, bad], capture_output=True, timeout=60)
        assert result.returncode == 1 and not result.stdout
        assert b"SHA-256" in result.stderr and b"Traceback" not in result.stderr
    ok = subprocess.run([*args, bundles[arch][edition]], capture_output=True, timeout=60, check=True)
    assert json.loads(ok.stdout) == dict(target="ubuntu-" + arch, edition=edition, release="R10.49.31",
                                         mode="verify-only", sha256=expected[edition], npm_tarballs=68,
                                         production_approved=False, wheels=25 if edition == "google" else 17)
