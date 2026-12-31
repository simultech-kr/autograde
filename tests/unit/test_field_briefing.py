"""Exercise the packaged Ubuntu result viewer without Docker, a server or external files."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_ubuntu_field_4927 as field, field_briefing as briefing, field_result
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu field kit")
evidence = runpy.run_path(str(Path(__file__).with_name("test_ubuntu_classroom_4927.py")))["evidence"]


def record(edition="standard", workers=4, *, target=29):
    data = evidence(edition, arch="amd64", workers=workers)
    data.update(arch="x86_64", kit_sha256=field.RELEASES[target][edition])
    data["runs"][0]["checks"] = dict.fromkeys(briefing.CHECKS, True)
    return data


@pytest.fixture(params=[29, 30, 31])
def tool(tmp_path, request):
    path = tmp_path.resolve() / "prepare.pyz"
    path.write_bytes(field.preparation(request.param))
    return path


@pytest.mark.parametrize("version,verifier,launcher", [
    (27, "00cd8bed0a0c06498338b6dbc654fa21de7b9f52a0bed6d5356dfed5e43a4be8",
     "7231ebb28123f5daf762bc586f1e22e017ad58bfba57d67674b0cb168bd575fb"),
    (28, "260d2d54b024c392bc2cbdbb57aa7202dee1703c78248b1c024d7e85af4586fb",
     "f5d54cd5eee08e4098c1ea81be34af27bc9ab648120fdb3c59750fd8d4a9595e"),
    (29, "f53fdcec51d9e0513b6a7b0298f35c9bb6bee448114fe01132af4f17eea525ac",
     "3134e962888df6e7808a9f4483ee667e45e0b3524aeea5590d8238075944e2b7"),
    (30, "60866c05e552c789d1fb34f6ef4270fbf8ff0fd79a1ecae9c913358db22335a9",
     "362064ee265d4da6e3898f28b960cc177ce7dd05e7b38e66171b71a0718f9509"),
])
def test_previously_distributed_field_programs_unchanged(version, verifier, launcher):
    assert sha256(field.classroom_source(version)).hexdigest() == verifier
    assert sha256(field.preparation(version)).hexdigest() == launcher


def test_reviewed_feedback_classroom_examples_are_both_native_mac_results():
    page = briefing.faculty_report(target=30)
    assert sha256(page).hexdigest() == 'd7f03f388daa24cc9ed594218a057fbdb8c29d1404eb3578df5ad442e1dd6c60'
    records = json.loads(page.split(b'id="examples">')[1].split(b"</script>")[0])
    assert [briefing.identity(row, target=30) for row in records] == [
        ("standard", "arm64", 4), ("google", "arm64", 4)]
    assert all(item["os"] == 'Darwin' and not item['production_approved'] for item in records)
    assert not any(pin.encode() in page for pin in field.RELEASES[29].values())
    with pytest.raises(ValueError, match="버전"):
        briefing.faculty_report(target=31)


def test_classroom_record_identity_distinguishes_practice_from_earlier_releases():
    current = briefing.render(target=31)
    config = json.loads(current.split(b'id="config">')[1].split(b'</script>')[0])
    assert config["servers"] == field.RELEASES[31]
    assert config["transfers"] == field.prep.BUNDLES
    assert b'id="examples">[]</script>' in current
    assert b"checkSelection(m)" in current
    for prior in (29, 30):
        with pytest.raises(ValueError, match="R10.49.31"):
            briefing.render([record(target=prior)], target=31)
        assert b"checkSelection(m)" not in briefing.render(target=prior)
        assert all(pin.encode() not in current for pin in field.RELEASES[prior].values())
    with pytest.raises(ValueError, match="버전"):
        briefing.render(target=32)


def test_arm_field_is_separate_and_the_browser_cannot_read_the_other_platform():
    pins = dict(standard="c" * 64, google="d" * 64)
    amd = briefing.render(target=31)
    arm = briefing.render(target=31, ubuntu_arm_bundles=pins)
    assert b"ubuntu-amd64.zip" not in arm and b"ubuntu-arm64.zip" not in amd
    assert b"Ubuntu 24.04 ARM64" in arm and b"Ubuntu 24.04 x86-64" in amd
    config = json.loads(arm.split(b'id="config">')[1].split(b'</script>')[0])
    assert config["transfers"] == pins and config["ubuntu_arch"] == "aarch64"
    assert arm == briefing.render(target=31, ubuntu_arm_bundles=dict(reversed(tuple(pins.items()))))
    x86 = record(target=31)
    linux_arm = dict(x86, arch="aarch64", image_platform="linux/arm64",
                     image_sha256=field.prep.grader.IMAGES["arm64"])
    assert b'id="examples">[{' in briefing.render([linux_arm], target=31, ubuntu_arm_bundles=pins)
    with pytest.raises(ValueError, match="CPU"):
        briefing.render([linux_arm], target=31)
    with pytest.raises(ValueError, match="CPU"):
        briefing.render([x86], target=31, ubuntu_arm_bundles=pins)
    for invalid in ({}, {"standard": pins["standard"]}, dict(pins, google="z"*64),
                    dict(pins, google=pins["standard"]), dict(pins, extra="e"*64), field.prep.BUNDLES):
        with pytest.raises(ValueError, match="ARM64"):
            briefing.render(target=31, ubuntu_arm_bundles=invalid)
    with pytest.raises(ValueError, match="ARM64"):
        briefing.render(target=30, ubuntu_arm_bundles=pins)


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_packaged_result_rejects_a_different_cpu_before_publishing(arch):
    with ZipFile(BytesIO(field.preparation(31, arch=arch))) as bundle:
        viewer = bundle.read("START.html")
        renderer = {}
        exec(compile(bundle.read("field_result.py"), "field_result.py", "exec"), renderer)
    emit = renderer["page"]
    x86 = record(target=31)
    arm = dict(x86, arch="aarch64", image_platform="linux/arm64",
               image_sha256=field.prep.grader.IMAGES["arm64"])
    correct, other = (arm, x86) if arch == "arm64" else (x86, arm)
    result = emit(viewer, correct)
    assert json.loads(result.split(b'id="examples">')[1].split(b"</script>")[0]) == [correct]
    with pytest.raises(ValueError, match="환경"):
        emit(viewer, other)


def release(tool):
    with ZipFile(tool) as bundle:
        pins = field.pack._literal(bundle.read("__main__.py"), "SERVERS")
    version, = [k for k, v in field.RELEASES.items() if pins == v]
    return version


def test_embedded_shell_policy_and_examples(tool):
    version = release(tool)
    with ZipFile(tool) as bundle:
        assert bundle.read("START.html") == briefing.render(target=version)
        assert bundle.read("classroom.py") == field.classroom_source(version)
    first = record(target=version)
    mac = dict(first, os="Darwin", arch="arm64", image_platform="linux/arm64",
               image_sha256=field.prep.grader.IMAGES["arm64"])
    rows = [first, record("google", target=version), record(workers=8, target=version)]
    if version < 31:
        rows.append(mac)
    for values in ([], rows):
        page = briefing.render(values, target=version)
        assert f"field-{version}".encode() in page and f"autograde-test-{version}-".encode() in page
        assert f"R10.49.{version}".encode() in page
        assert b"default-src 'none'" in page and b"form-action 'none'" in page and b"base-uri 'none'" in page
        for tag in (b"style", b"script"):
            body, = re.findall(rb"<" + tag + rb">(.*?)</" + tag + rb">", page, re.S)
            assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page
        assert json.loads(page.split(b'id="examples">')[1].split(b"</script>")[0]) == values
        assert b"@@" not in page
    with pytest.raises(ValueError, match="중복"):
        briefing.render([first, dict(first, python="3.12.99")], target=version)
    with pytest.raises(ValueError, match=f"R10.49.{version}"):
        briefing.render([record(target=29 if version == 30 else 30)], target=version)


@pytest.mark.parametrize("problem", ["unknown", "extra", "missing", "version", "machine", "image", "worker", "student",
                                     "submission", "approval", "future", "restore"])
def test_only_reviewed_complete_anonymous_examples(problem):
    data = record()
    run = data["runs"][0]
    metrics = run["web_capacity"]
    if problem == "unknown":
        data["student_id"] = "not-for-export"
    elif problem == "extra":
        run["checks"]["private-label"] = True
    elif problem == "missing":
        del run["checks"]["teaching"]
    elif problem == "version":
        data["kit_sha256"] = field.RELEASES[28]["standard"]
    elif problem == "machine":
        data["os"] = "Darwin"
    elif problem == "image":
        data["image_sha256"] = field.prep.grader.IMAGES["arm64"]
    elif problem == "worker":
        metrics["workers"] = 5
    elif problem == "student":
        metrics["cross_student_denials"] = 0
    elif problem == "submission":
        metrics["submissions"] = 39
    elif problem == "approval":
        data["production_approved"] = True
    elif problem == "future":
        data["started_utc"] = "2099-01-01T00:00:00Z"
    else:
        del metrics["restore"]
    with pytest.raises(ValueError):
        briefing.render([data])


@pytest.mark.parametrize("args", [("--workers", "3", "--rehearse", "new"), ("--workers", "8", "--verify-only"),
                                  ("--workers", "4", "--cache", "cache")])
def test_cli_rejects_worker_count_before_installation(tool, args):
    result = subprocess.run([sys.executable, "-ISB", tool, "--edition", "standard", "--bundle", "absent", *args],
                            cwd=tool.parent, capture_output=True, timeout=15)
    assert result.returncode == 2 and not result.stdout and b"--workers" in result.stderr
    assert not (tool.parent / "new").exists() and not (tool.parent / "cache").exists()


# Run the real packaged CLI, report validation, and HTML writer. Stub only the
# installation, host probes, and QA3 process which would require a Linux PC.
FAKE_ROOM = r"""
import json, os, runpy, sys
from datetime import datetime, timezone
from pathlib import Path
sys.argv = sys.argv[1:]
sys.path.insert(0, sys.argv[0])
room = runpy.run_path(sys.argv[0])['main'].__globals__
lab = room['classroom']
lab.platform.freedesktop_os_release = lambda: {'PRETTY_NAME': 'Ubuntu 24.04 LTS'}
lab.platform.machine = lambda: 'x86_64'
lab.platform.python_version = lambda: '3.12.6'
lab.preflight = lambda: ('amd64', dict(os.environ))
read = lab.read
lab.read = lambda path, size, pin=None: b'test' if pin else read(path, size)
room.update(pinned=lambda *a: b'test', locks=lambda *a: {}, activate=lambda *a, **kw: None)
def synthetic(cmd, **kw):
    data = json.load(sys.stdin)
    assert cmd[cmd.index('--workers') + 1] == str(data["runs"][0]["web_capacity"]["workers"])
    report = Path(cmd[cmd.index('--report') + 1])
    data['started_utc'] = datetime.now(timezone.utc).isoformat()
    report.write_text(json.dumps(data))
    return 0
room['guard'].run = synthetic
room['main']()
"""


@pytest.mark.parametrize("workers,invalid", [(None, None), (4, None), (8, None), (4, "check"), (8, "private")])
def test_rehearsal_writes_only_the_verified_record(tool, workers, invalid):
    dest = tool.parent / "result"
    # Adjacent files must not be imported or used as the result template.
    (tool.parent / "field_result.py").write_text("raise RuntimeError('external module')")
    (tool.parent / "START.html").write_text("external template")
    data = record("google", workers or 4, target=release(tool))
    if invalid == "check":
        data["runs"][0]["checks"]["private-marker"] = True
    if invalid == "private":
        data["student"] = "private-marker"
    cmd = [sys.executable, "-ISB", "-c", FAKE_ROOM, tool, "--edition", "google", "--bundle", "stub", "--rehearse", dest]
    if workers:
        cmd += ["--workers", str(workers)]
    proc = subprocess.run(cmd, input=json.dumps(data).encode(), capture_output=True, cwd=tool.parent, timeout=20)
    html = dest / "RESULT.html"
    assert (dest / "report.json").is_file(), proc.stderr
    if invalid:
        assert proc.returncode == 1 and not html.exists() and b"private-marker" not in proc.stdout + proc.stderr
        assert "모의 수업 통과" not in proc.stdout.decode()
        return
    assert proc.returncode == 0 and b"RESULT.html" in proc.stdout, proc.stderr
    assert "모의 수업 통과" in proc.stdout.decode()
    checked = json.loads((dest / "report.json").read_bytes())
    # The embedded START.html is the authoritative template even if the source
    # tree or a neighboring copy of START.html changed while the test ran.
    page = html.read_bytes()
    payload = page.split(b'id="examples">')[1].split(b"</script>")[0]
    assert json.loads(payload) == [checked]
    with ZipFile(tool) as bundle:
        assert page.replace(payload, b"[]") == bundle.read("START.html")
    assert not html.stat().st_mode & 0o077 and str(tool.parent).encode() not in page


@pytest.mark.parametrize("kind", ["existing", "linked", "directory"])
def test_report_writer_refuses_reuse_and_aliases(monkeypatch, tool, kind):
    monkeypatch.setattr(sys, "argv", [str(tool)])
    directory = tool.parent / "dest"
    directory.mkdir()
    protected = tool.parent / "keeper"
    protected.write_bytes(b"untouched")
    if kind == "directory":
        alias = tool.parent / "alias"
        alias.symlink_to(directory)
        directory = alias
    elif kind == "existing":
        (directory / "RESULT.html").write_bytes(b"existing")
    else:
        (directory / "RESULT.html").symlink_to(protected)
    with pytest.raises(ValueError, match="START.html"):
        field_result.finish(directory, record())
    assert protected.read_bytes() == b"untouched"
    if kind == "existing":
        assert (directory / "RESULT.html").read_bytes() == b"existing"
    if kind == "directory":
        assert not (directory / "RESULT.html").exists()
