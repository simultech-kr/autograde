"""A failed desktop check must never qualify an institutional Linux package."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import runpy
from unittest.mock import Mock
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
probe = runpy.run_path(str(ROOT / "scripts/ide/check-python-linux-trial.py"))
recipe = runpy.run_path(str(ROOT / "scripts/ide/package-linux-python-demo.py"))


def kit(root):
    identity = dict(status="unsigned-trial", platform="linux-x64", extensionVersion=probe["VERSION"],
                    archiveSha256=hashlib.sha256(b"sample").hexdigest(), vsixSha256="a"*64)
    for name in probe["FILES"]:
        (root / name).write_bytes(b"sample")
    archive = probe["ARCHIVE"]
    (root / (archive + ".sha256")).write_bytes(f"{identity['archiveSha256']}  {archive}\n".encode())
    (root / "trial.json").write_text(json.dumps(identity))
    sums = root / "SHA256SUMS"
    sums.write_text("".join(f"{probe['sha'](root / name)}  {name}\n" for name in sorted(probe["FILES"])))
    return probe["sha"](sums)


@pytest.mark.parametrize("change", ["swapped", "missing", "symlink", "duplicate", "outside", "wrong-pin"])
def test_recheck_installer_set_before_running_code(tmp_path, change):
    pin = kit(tmp_path)
    read = probe["inspect_inputs"]
    assert read(tmp_path, pin)["extensionVersion"] == probe["VERSION"]
    file = tmp_path / "install-python-demo.sh"
    sums = tmp_path / "SHA256SUMS"
    if change == "swapped":
        file.write_bytes(b"modified installer")
    elif change == "missing":
        file.unlink()
    elif change == "symlink":
        file.unlink()
        try:
            file.symlink_to(tmp_path / "START-HERE.md")
        except PermissionError:
            pytest.skip("Symbolic links unavailable on this QA station")
    elif change in ("duplicate", "outside"):
        extra = file.name if change == "duplicate" else "../test"
        sums.write_text(sums.read_text() + f"{probe['sha'](file)}  {extra}\n")
        pin = probe["sha"](sums)
    else:
        pin = "b"*64
    with pytest.raises(ValueError):
        read(tmp_path, pin)


def test_zip_is_reproducible_contains_only_student_inputs_and_refuses_overwrite(tmp_path):
    pin = kit(tmp_path)
    (tmp_path / "solution.py").write_text("never export")
    (tmp_path / "receipt.json").write_text("private QA record")
    name = "Autograde-Ubuntu-0.5.34-R9.4.zip"
    out = tmp_path / name
    write = probe["write_trial_zip"]
    write(tmp_path, pin, out)
    with zipfile.ZipFile(out) as z:
        expected = probe["FILES"] | {"SHA256SUMS"}
        assert set(z.namelist()) == {out.stem + "/" + path for path in expected}
        for path in expected:
            entry = z.getinfo(out.stem + "/" + path)
            assert entry.external_attr >> 16 == (0o100755 if path.endswith(".sh") else 0o100644)
            assert z.read(entry) == (tmp_path / path).read_bytes()
    with pytest.raises(ValueError):
        write(tmp_path, pin, out)
    second = tmp_path / "repeat" / name
    second.parent.mkdir()
    write(tmp_path, pin, second)
    assert out.read_bytes() == second.read_bytes()
    second.unlink()
    (tmp_path / "install-python-demo.sh").write_text("changed")
    with pytest.raises(ValueError):
        write(tmp_path, pin, second)
    assert not second.exists()


def test_x11_startup_text_is_not_a_classroom_request():
    read = probe["read_frame"]
    assert read(io.BytesIO(b'Starting dbus\n{"ignored":true}\nAG_SEAT {"ready":true}\n')) == {"ready": True}
    for incoming in (b"garbage\n", b"AG_SEAT []" + b" " * probe["LIMIT"], b"noise\n" * 35,
                     b"AG_SEAT (not-json)\n"):
        with pytest.raises(ValueError):
            read(io.BytesIO(incoming))


def test_only_ephemeral_student_api_may_receive_loopback_requests(monkeypatch):
    client = Mock()
    reply = client.return_value.getresponse.return_value
    reply.read.return_value = b"data"
    reply.status = 200
    reply.getheaders.return_value = [("Content-Length", "4"), ("Content-Type", "application/zip")]
    monkeypatch.setattr(probe["http"].client, "HTTPConnection", client)
    message = dict(method="GET", path="/v1/assignments", headers={"Host": "forbidden", "X-Demo": "ok"}, body="")
    for changes in ({"path": "https://other.example/v1/a"}, {"path": "/instructor"},
                    {"path": "//outside/v1/a"}, {"method": "CONNECT"}):
        with pytest.raises(ValueError):
            probe["student_request"](12345, message | changes)
    client.assert_not_called()
    result = probe["student_request"](12345, message)
    client.assert_called_once_with("127.0.0.1", 12345, timeout=30)
    client.return_value.request.assert_called_once_with("GET", "/v1/assignments", None, headers={"X-Demo": "ok"})
    assert result == dict(status=200, headers={"Content-Type": "application/zip"}, body="ZGF0YQ==")
    client.return_value.close.assert_called_once()


@pytest.mark.parametrize("invalid", [dict(previousBest=None), dict(scores=[60, 60]), dict(practiceExamples=1),
                                    dict(localRequests=False), dict(authorization="hidden"), dict(material={})])
def test_report_must_contain_only_the_full_success_result(invalid):
    report = dict(version=probe["VERSION"], scores=[60, 100], previousBest=60, localRequests=0,
                  feedback=["main.py:1:8", "main.py:3"], material={"downloaded": 1, "reused": 1}, practiceExamples=True)
    assert probe["validate_report"](report) == report
    with pytest.raises(ValueError):
        probe["validate_report"](report | invalid)


def test_linux_recipe_rejects_stale_python_checker(monkeypatch):
    files = {key: key.encode() for key in ("out/localPractice.js", "out/practiceExamples.js",
                                          "resources/local-practice-worker.mjs", "resources/local-python/runtime.json")}
    pins = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    read = Mock()
    read.return_value.stdout = json.dumps(pins)
    monkeypatch.setattr(recipe["subprocess"], "run", read)
    recipe["verify_practice_files"](files)
    for change in files:
        with pytest.raises(ValueError, match="practice files"):
            recipe["verify_practice_files"](files | {change: b"modified"})
