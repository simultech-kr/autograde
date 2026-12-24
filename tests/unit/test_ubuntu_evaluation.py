"""Synthetic Linux installation evidence. No Docker, npm or network access."""
from base64 import b64encode
import io
import json
import os
from pathlib import Path
import re
import runpy
import sys
import tarfile
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_ubuntu_evaluation as ubuntu, ubuntu_grader_materials as amd
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
base = ubuntu.base
faculty = ubuntu.faculty
fixtures = runpy.run_path(str(Path(__file__).with_name("test_faculty_handoff.py")))
digest, encoded, zipped = fixtures["digest"], fixtures["encoded"], fixtures["zipped"]
NOTICE = "notices/npm/0001/0001.txt"
SHARED = "notices/browser/notice.txt"
ARM_ONLY = "notices/arm64/arm64.txt"
NATIVE = {"@next/swc-linux-arm64-gnu", "@img/sharp-linux-arm64", "@img/sharp-libvips-linux-arm64"}


def _report(folder, record):
    files = {"index.html": b"Ubuntu", "inventory.json": encoded(record)}
    if record["passed"]:
        files["components.cdx.json"] = ubuntu.inspector.encode(ubuntu.inspector.cyclonedx(record))
    checks = "".join(f"{digest(data)}  {name}\n" for name, data in files.items()).encode()
    folder.mkdir()
    for name, data in {**files, "SHA256SUMS": checks}.items():
        (folder / name).write_bytes(data)
    return digest(checks)


def _server(kit, monkeypatch):
    grader = zipped({"README.md": b"grader", "inventory.json": encoded(dict(
        os="linux", arch="arm64", missing_notices=[], python_version="3.12.14",
        archive_sha256=digest(b"runtime"))), "python.tar": b"runtime"})
    sample = faculty.STUDENT_SAMPLE.encode()
    station = zipped({"station_runner.py": f"SOURCE_SHA256 = '{digest(faculty.RUNNER_SOURCE.encode())}'".encode(),
                      "portal_station_browser.py": sample})
    files = {base.KIT: kit, base.GRADER: grader, faculty.STATION: station, base.INSPECTOR: b"inspect",
             base.RUNNER: b"runner"}
    for key, value in files.items():
        monkeypatch.setitem(faculty.PINS, key, digest(value))
    browser = dict(group="학생 실습실", name="Pyodide", version="1", notices=[SHARED], status="checked",
                   path=ubuntu.reference.LAB + "!/" + ubuntu.reference.PAGE, sha256=ubuntu.reference.PAGE_SHA256)
    grader_notice = dict(group="격리 채점기", name="ARM-only", version="1", notices=[ARM_ONLY], status="checked",
                         path=base.GRADER + "!/python.tar", sha256=digest(b"runtime"))
    prior = dict(release=faculty.RELEASE, image_platform="linux/arm64", kit_sha256=digest(kit),
                 public_python="3.12.7", grader_python="3.12.14",
                 grader_sha256=digest(grader), files={SHARED: digest(b"common"), ARM_ONLY: digest(b"ARM-only")},
                 components=[browser, grader_notice, dict(name="Darwin-only", group="기관 서버", notices=["notices/prior.txt"])])
    files.update({"review.json": encoded(prior), SHARED: b"common", ARM_ONLY: b"ARM-only", "notices/prior.txt": b"Darwin-only",
                  "installed/inventory.json": b"Darwin-only", "secret.txt": b"Darwin-only"})
    return zipped({faculty.NAME + "/" + name: data for name, data in files.items()})


def _inputs(tmp_path, monkeypatch, *, arch):
    root = tmp_path.resolve()
    kit, item = fixtures["sample"](faculty.RELEASE)
    monkeypatch.setattr(ubuntu.reference, "LAB_SHA256", digest(ubuntu.reference.LAB.encode()))
    monkeypatch.setattr(ubuntu, "COMMON", {"학생 실습실": 1, "격리 채점기": 1})
    archive = _server(kit, monkeypatch)
    (root / (faculty.NAME + ".zip")).write_bytes(archive)
    monkeypatch.setattr(ubuntu, "CARRIER", digest(archive))
    app = item["components"][0]
    app.update(dev=False, optional=False, ecosystem="python", path="lib/python3.12/site-packages/demo",
               version="0.1.0", license="")
    item["practice_lab"].update(path=ubuntu.reference.LAB, page=ubuntu.reference.PAGE)
    item["components"] = [app]
    rows = []
    for name in ("pip", "cffi"):
        row = dict(name=name, version="1.0", path="lib/python3.12/site-packages/" + name + "-1.0.dist-info",
                   manifest_sha256=digest(name.encode()), license="MIT")
        item["components"].append(dict(row, first_party=False, dev=False, optional=False, ecosystem="python",
                                       status="tool" if name == "pip" else "present"))
        machine = "x86_64" if arch == "amd64" else "aarch64"
        platform = "py3-none-any" if name == "pip" else "cp312-cp312-manylinux_2_28_" + machine
        rows.append(dict(row, notices=[], sha256=digest(name.encode()), wheel=f"{name}-1.0-{platform}.whl",
                         status="checked", group="설치 도구" if name == "pip" else "기관 서버"))
    monkeypatch.setattr(base.portal_notices_python, "_requirements", lambda _: {"cffi": ("1.0", {digest(b"cffi")})})
    native = {name.replace("arm64", "x64") for name in NATIVE} if arch == "amd64" else NATIVE
    packages = {"": {"dependencies": dict.fromkeys(native, "1.0")}}
    for n, name in enumerate(sorted(native)):
        path = "node_modules/" + name
        integrity = "sha512-" + b64encode(bytes(64)).decode()
        packages[path] = dict(version="1.0", integrity=integrity, license="MIT",
                              resolved=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-1.0.tgz")
        row = dict(name=name, version="1.0", path=path, manifest_sha256=digest(name.encode()), license="MIT",
                   integrity=integrity, dev=False, optional=False)
        item["components"].append(dict(row, first_party=False, ecosystem="npm", status="present"))
        rows.append(dict(row, group="웹 포털", sha256=digest(name.encode()), notices=[] if n else [NOTICE]))
    lock = encoded(dict(lockfileVersion=3, packages=packages))
    documents = base._documents
    monkeypatch.setattr(base, "_documents", lambda files: (documents(files)[0], lock))
    prefix = "AMD64_" if arch == "amd64" else ""
    for label in ("installed", "restored"):
        monkeypatch.setattr(ubuntu, prefix + "INSTALLED", _report(root / label, item))
    changed = dict(item, passed=False, changed_sources=["web/package.json"])
    monkeypatch.setattr(ubuntu, prefix + "CHANGED", _report(root / "differences", changed))
    record = dict(schema="autograde.ubuntu-materials.v1", inventory_sha256=digest(encoded(item)),
                  files={NOTICE: digest(b"license")}, components=rows)
    (root / NOTICE).parent.mkdir(parents=True)
    (root / NOTICE).write_bytes(b"license")
    (root / "index.json").write_bytes(encoded(record))
    monkeypatch.setattr(ubuntu, prefix + "MATERIALS", digest(encoded(record)))
    return dict(release=root, materials=root, reports=root)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    return _inputs(tmp_path, monkeypatch, arch="arm64")


def test_archive_uses_only_ubuntu_host_evidence_and_shared_artifacts(inputs):
    root = inputs["reports"]
    target = root / (ubuntu.NAME + ".zip")
    second = root / "other" / target.name
    second.parent.mkdir()
    result = ubuntu.build(target, **inputs)
    assert result == ubuntu.build(second, **inputs) and result["sha256"] == digest(second.read_bytes())
    with pytest.raises(ValueError):
        ubuntu.build(target, **inputs)
    with zipfile.ZipFile(target) as archive:
        files = {name.removeprefix(ubuntu.NAME + "/"): archive.read(name) for name in archive.namelist()}
    assert all(digest(files[name]) == pin for name, pin in faculty.PINS.items())
    assert files[NOTICE] == b"license" and files[SHARED] == b"common"
    assert files[ARM_ONLY] == b"ARM-only"
    assert "notices/prior.txt" not in files and "secret.txt" not in files
    assert "differences/components.cdx.json" not in files
    assert files["installed/components.cdx.json"] == files["restored/components.cdx.json"]
    report = json.loads(files["review.json"])
    assert report["host"] == "Ubuntu-24.04-arm64" and b"Darwin-only" not in files["review.json"]
    for data in (report, result):
        assert data["evaluation_only"] and not data["production_approved"] and not data["license_review_complete"]
        assert not data["publisher_signed"]
    page = files["START.html"].decode()
    assert "ubuntu.sh plan" in page and "ubuntu.sh install" in page and "sha256sum -c" in page
    assert "macOS" not in page and "macos.sh" not in page and "Apple Silicon" not in page
    assert 'href="restored/index.html"' in page and 'href="Autograde-Station.pyz"' in page
    assert all(link in files for link in re.findall(r'href="([^#"]+)"', page))
    lines = files.pop("SHA256SUMS").decode().splitlines()
    assert lines == [f"{digest(data)}  {name}" for name, data in sorted(files.items())]


@pytest.mark.parametrize("name", [faculty.NAME + ".zip", "installed/inventory.json", "installed/components.cdx.json",
                                  "restored/index.html", "differences/SHA256SUMS", "index.json", NOTICE])
def test_unverified_inputs_do_not_publish(inputs, name):
    root = inputs["reports"]
    (root / name).write_bytes(b"changed")
    target = root / (ubuntu.NAME + ".zip")
    with pytest.raises(ValueError):
        ubuntu.build(target, **inputs)
    assert not target.exists()


@pytest.mark.parametrize("fault", ["wheel", "hash", "swc", "missing", "manifest", "cross-host", "extra-file"])
def test_platform_and_notice_bindings_survive_index_repin(inputs, monkeypatch, fault):
    path = inputs["materials"] / "index.json"
    record = json.loads(path.read_bytes())
    rows = record["components"]
    if fault == "wheel":
        rows[1]["wheel"] = "cffi-1.0-cp312-cp312-macosx_11_0_arm64.whl"
    elif fault == "hash":
        rows[1]["sha256"] = "a" * 64
    elif fault == "swc":
        rows[-1]["name"] = "@next/swc-darwin-arm64"
    elif fault == "missing":
        rows.pop()
    elif fault == "manifest":
        rows[0]["manifest_sha256"] = "b" * 64
    elif fault == "cross-host":
        record["inventory_sha256"] = "a" * 64
    else:
        record["files"]["notices/../secret.txt"] = digest(b"private")
    path.write_bytes(encoded(record))
    monkeypatch.setattr(ubuntu, "MATERIALS", digest(encoded(record)))
    with pytest.raises(ValueError):
        ubuntu.assemble(**inputs)


@pytest.fixture
def amd_inputs(tmp_path, monkeypatch):
    params = _inputs(tmp_path, monkeypatch, arch="amd64")
    path = params["reports"] / amd.GRADER
    source = params["reports"] / amd.PIP_REVIEW
    guide = b"x86-64 grader"
    image = b"Linux x86-64 image"
    data = zipped({"README.md": guide, "python.tar": image, "inventory.json": encoded(dict(
        os="linux", arch="amd64", missing_notices=[], python_version="3.12.14", archive_sha256=digest(image)))})
    path.write_bytes(data)
    source.write_bytes(b"pip vendor evidence")
    monkeypatch.setattr(amd, "PIN", digest(data))
    with zipfile.ZipFile(params["reports"] / (faculty.NAME + ".zip")) as archive:
        raw_kit = archive.read(faculty.NAME + "/" + base.KIT)
    with tarfile.open(fileobj=io.BytesIO(raw_kit), mode="r:gz") as archive:
        wheel = json.loads(archive.extractfile("Autograde-Institution-Python/RELEASE.json").read())["wheel_sha256"]
    grading = encoded(dict(arch="x86_64", emulation=True, passed=True, production_approved=False, wheel_sha256=wheel,
                           image=f"docker.io/library/autograde-kit-python-312-{amd.MANIFEST[:16]}@sha256:{amd.MANIFEST}",
                           result=dict(code="ok", solution_score=100, negative_score=0, tests_per_answer=5)))
    (params["reports"] / "grading.json").write_bytes(grading)
    monkeypatch.setattr(ubuntu, "AMD64_GRADING", digest(grading))

    def reviewed_grader(grader_file, pip_review):
        assert grader_file == path and pip_review == source
        rows, texts = [], {}
        for i in range(142):
            notice = f"notices/graders/amd64/{i}.txt"
            texts[notice] = str(i).encode()
            rows.append(dict(name=f"package{i}", version="1", group="격리 채점기" if i < 124 else "pip 내장",
                             path=amd.GRADER + "!/python.tar", notices=[notice], sha256=digest(image), status="checked"))
        return {amd.GRADER: path.read_bytes(), "GRADER.md": guide}, rows, texts

    monkeypatch.setattr(amd, "reviewed_grader", reviewed_grader)
    return dict(params, arch="amd64", grader_file=path, pip_review=source)


def test_amd64_replaces_grader_guide_notices_and_architecture_in_every_link(amd_inputs):
    root = amd_inputs["reports"]
    path = root / (ubuntu.AMD64_NAME + ".zip")
    result = ubuntu.build(path, **amd_inputs)
    with zipfile.ZipFile(path) as archive:
        assert all(n.startswith(ubuntu.AMD64_NAME + "/") for n in archive.namelist())
        files = {n.removeprefix(ubuntu.AMD64_NAME + "/"): archive.read(n) for n in archive.namelist()}
    assert result["evaluation_only"] and result["sha256"] == digest(path.read_bytes())
    assert not result["production_approved"] and not result["license_review_complete"] and not result["publisher_signed"]
    assert files["GRADER.md"] == b"x86-64 grader" and files[amd.GRADER] == amd_inputs["grader_file"].read_bytes()
    assert files[SHARED] == b"common" and ARM_ONLY not in files and base.GRADER not in files
    assert files[NOTICE] == b"license" and all("arm64" not in n for n in files)
    report = json.loads(files["review.json"])
    assert report["host"] == "Ubuntu-24.04-amd64" and report["image_platform"] == "linux/amd64"
    assert digest(files["check-ubuntu.py"]) == ubuntu.AMD64_PREFLIGHT == report["host_check_sha256"]
    assert digest(files["grading.json"]) == ubuntu.AMD64_GRADING == report["grading_check_sha256"]
    assert report["grader_sha256"] == amd.PIN and report["groups"]["pip 내장"] == 18
    assert report["installed_report_sha256"] == report["restored_report_sha256"] == ubuntu.AMD64_INSTALLED
    assert report["drift_report_sha256"] == ubuntu.AMD64_CHANGED
    assert report["linux_materials_sha256"] == ubuntu.AMD64_MATERIALS
    assert "ARM-only" not in files["review.json"].decode() and "Darwin-only" not in files["review.json"].decode()
    page = files["START.html"].decode()
    for marker in ("Ubuntu 24.04 LTS x86-64", "에뮬레이션", "Docker Linux AMD64", "linux x86_64", "linux amd64", amd.GRADER,
                   "ARM64 서버에는 이 채점기를 설치할 수 없습니다", "기관 평가용 · 운영 미승인",
                   "libatomic.so.1", "libatomic1", "node --version", "python3 -ISB check-ubuntu.py", "준비 점검",
                   "정답은 100점, 오답은 0점", 'href="grading.json"',
                   'root=$(python3 -ISB', 'image=$(python3 -ISB', '["install_dir"]', '["runner_image"]'):
        assert marker in page
    assert page.index('nano "$profile"') < page.index('docker image inspect "$image"') < page.index("ubuntu.sh plan")
    assert base.GRADER not in page and "aarch64" not in page
    assert all(link in files for link in re.findall(r'href="([^#"]+)"', page))
    sums = files.pop("SHA256SUMS").decode().splitlines()
    assert sums == [f"{digest(data)}  {name}" for name, data in sorted(files.items())]


def test_replaced_amd64_host_tool_cannot_be_distributed(amd_inputs, monkeypatch):
    target = amd_inputs["reports"] / (ubuntu.AMD64_NAME + ".zip")
    monkeypatch.setattr(ubuntu, "AMD64_PREFLIGHT", "f" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        ubuntu.build(target, **amd_inputs)
    assert not target.exists()


@pytest.mark.parametrize("field,value", [("arch", "aarch64"), ("emulation", False), ("production_approved", True),
                                          ("wheel_sha256", "0"*64), ("image", "wrong"), ("solution_score", 95),
                                          ("negative_score", 1), ("tests_per_answer", 4), ("code", "timeout")])
def test_cannot_reuse_different_or_failed_grading_proof(amd_inputs, monkeypatch, field, value):
    file = amd_inputs["reports"] / "grading.json"
    record = json.loads(file.read_bytes())
    (record if field in record else record["result"])[field] = value
    file.write_bytes(encoded(record))
    monkeypatch.setattr(ubuntu, "AMD64_GRADING", digest(file.read_bytes()))
    with pytest.raises(ValueError, match="실채점"):
        ubuntu.assemble(**amd_inputs)


@pytest.mark.parametrize("fault", ["missing-pin", "arm-pin", "arm-output", "arm-arch", "arm-wheel", "invalid-grader",
                                   "no-grader", "invalid-arch", "extra-binary", "arm-notice", "guide", "missing-pip"])
def test_wrong_target_or_unreviewed_amd64_materials_never_publish(amd_inputs, monkeypatch, fault):
    target = amd_inputs["reports"] / (ubuntu.AMD64_NAME + ".zip")
    if fault == "missing-pin":
        monkeypatch.setattr(ubuntu, "AMD64_MATERIALS", "")
    elif fault == "arm-pin":
        monkeypatch.setattr(ubuntu, "AMD64_INSTALLED", ubuntu.INSTALLED)
    elif fault == "arm-output":
        target = target.with_name(ubuntu.NAME + ".zip")
    elif fault == "arm-arch":
        amd_inputs["arch"] = "arm64"
        target = target.with_name(ubuntu.NAME + ".zip")
    elif fault == "arm-wheel":
        path = amd_inputs["materials"] / "index.json"
        item = json.loads(path.read_bytes())
        row = item["components"][1]
        row["wheel"] = row["wheel"].replace("x86_64", "aarch64")
        path.write_bytes(encoded(item))
        monkeypatch.setattr(ubuntu, "AMD64_MATERIALS", digest(path.read_bytes()))
    elif fault == "invalid-grader":
        amd_inputs["grader_file"].write_bytes(b"changed")
    elif fault == "no-grader":
        del amd_inputs["grader_file"]
    elif fault == "invalid-arch":
        amd_inputs["arch"] = "x86_64"
    else:
        original = amd.reviewed_grader

        def changed(path, review):
            files, rows, texts = original(path, review)
            if fault == "extra-binary":
                files[base.GRADER] = b"ARM"
            elif fault == "arm-notice":
                rows[0]["path"] = base.GRADER + "!/python.tar"
            elif fault == "guide":
                files["GRADER.md"] = b"ARM"
            else:
                rows.pop()
            return files, rows, texts

        monkeypatch.setattr(amd, "reviewed_grader", changed)
    with pytest.raises(ValueError):
        ubuntu.build(target, **amd_inputs)
    assert not target.exists()


def test_cross_pinning_arm_host_evidence_as_amd64_still_detects_wrong_native_packages(inputs, monkeypatch):
    # Simulate an operator pinning ARM reports as x86 while retaining distinct
    # historical ARM pins. CPU detection must still use the observed SWC files.
    for tag in ("INSTALLED", "CHANGED", "MATERIALS"):
        monkeypatch.setattr(ubuntu, "AMD64_" + tag, getattr(ubuntu, tag))
        monkeypatch.setattr(ubuntu, tag, "a" * 64)
    with pytest.raises(ValueError, match="CPU"):
        ubuntu.assemble(**inputs, arch="amd64", grader_file=inputs["reports"] / amd.GRADER)


def test_unrelated_native_package_in_changed_snapshot_detected_even_if_repinned(amd_inputs, monkeypatch):
    folder = amd_inputs["reports"] / "differences"
    drift = json.loads((folder / "inventory.json").read_bytes())
    drift["components"].append(dict(name="@img/sharp-linux-arm64", status="present"))
    copy = folder.parent / "new"
    pin = _report(copy, drift)
    for path in copy.iterdir():
        path.replace(folder / path.name)
    monkeypatch.setattr(ubuntu, "AMD64_CHANGED", pin)
    with pytest.raises(ValueError, match="CPU"):
        ubuntu.assemble(**amd_inputs)
