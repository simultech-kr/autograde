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


def kit(root, version=probe["VERSION"]):
    files = probe["kit_files"](version)
    identity = dict(status="unsigned-trial", platform="linux-x64", extensionVersion=version,
                    archiveSha256=hashlib.sha256(b"sample").hexdigest(), vsixSha256="a"*64)
    for name in files:
        (root / name).write_bytes(b"sample")
    archive = probe["archive_name"](version)
    (root / (archive + ".sha256")).write_bytes(f"{identity['archiveSha256']}  {archive}\n".encode())
    (root / "trial.json").write_text(json.dumps(identity))
    sums = root / "SHA256SUMS"
    sums.write_text("".join(f"{probe['sha'](root / name)}  {name}\n" for name in sorted(files)))
    return probe["sha"](sums)


def test_historical_kit_requires_explicit_version_and_cannot_pass_current_packaging(tmp_path):
    pin = kit(tmp_path, "0.5.40")
    assert (tmp_path / "Autograde-IDE-0.5.40-linux-x64.tar.gz").is_file()
    read = probe["inspect_inputs"]
    assert read(tmp_path, pin, version="0.5.40")["extensionVersion"] == "0.5.40"
    with pytest.raises(ValueError, match="manifest entry"):
        read(tmp_path, pin)
    with pytest.raises(ValueError, match="manifest entry"):
        probe["write_trial_zip"](tmp_path, pin, tmp_path / "Autograde-Ubuntu-current.zip")
    with pytest.raises(ValueError):
        read(tmp_path, pin, version="../0.5.40")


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


def test_binary_transfer_does_not_consume_the_next_api_frame(tmp_path):
    path = tmp_path.resolve() / "binary"
    raw = b"\x00\nAG_SEAT {}\n" + b"\xff" * (1 << 20)
    path.write_bytes(raw)
    pipe = io.BytesIO()
    probe["stream_archive"](path, len(raw), hashlib.sha256(raw).hexdigest(), pipe)
    pipe.write(b'{"next":true}\n')
    assert pipe.getvalue() == raw + b'{"next":true}\n'


@pytest.mark.parametrize("size, digest", [(0, b"kit"), (2, b"kit"), (4, b"kit"), (3, b"old")])
def test_changed_or_partial_archive_cannot_start_the_student_api(tmp_path, size, digest):
    path = tmp_path.resolve() / "binary"
    path.write_bytes(b"kit")
    with pytest.raises(ValueError):
        probe["stream_archive"](path, size, hashlib.sha256(digest).hexdigest(), io.BytesIO())


def sealed_kit(folder):
    pin = kit(folder)
    name = probe["ARCHIVE"]
    short = probe["sha"](folder / name)[:8]
    path = folder / f"Autograde-Ubuntu-{probe['VERSION']}-{short}.zip"
    probe["write_trial_zip"](folder, pin, path)
    return path, pin


def test_zip_is_verified_and_streamed_without_creating_another_archive(tmp_path):
    folder = tmp_path.resolve()
    path, pin = sealed_kit(folder)
    before = set(folder.iterdir())
    identity, sums, size = probe["inspect_delivery"](path, probe["sha"](path))
    assert sums == pin and identity == probe["inspect_inputs"](folder, pin)
    pipe = io.BytesIO()
    probe["stream_archive"](path, size, identity["archiveSha256"], pipe,
                            member=path.stem + "/" + probe["ARCHIVE"])
    assert pipe.getvalue() == (folder / probe["ARCHIVE"]).read_bytes()
    assert before == set(folder.iterdir())


@pytest.mark.parametrize("problem", ["pin", "renamed", "mode", "extra", "changed", "compressed", "missing"])
def test_reject_unverified_student_zip_before_launch(tmp_path, problem):
    path, _ = sealed_kit(tmp_path.resolve())
    if problem == "renamed":
        path = path.rename(path.with_name("different.zip"))
    elif problem != "pin":
        original = path.rename(path.with_name("original.zip"))
        with zipfile.ZipFile(original) as source, zipfile.ZipFile(path, "x") as out:
            for item in source.infolist():
                data = source.read(item)
                if item.filename.endswith("START-HERE.md"):
                    if problem == "missing":
                        continue
                    if problem == "mode":
                        item.external_attr = 0o120777 << 16
                    if problem == "changed":
                        data = b"edit"
                    if problem == "compressed":
                        item.compress_type = zipfile.ZIP_DEFLATED
                out.writestr(item, data)
            if problem == "extra":
                out.writestr(path.stem + "/private.log", b"do not distribute")
    with pytest.raises(ValueError):
        probe["inspect_delivery"](path, "0"*64 if problem == "pin" else probe["sha"](path))


def test_guest_failure_only_includes_known_steps_and_numeric_diagnostics(capsys):
    for step in ("classroom polling before exit", "some private details", {"secret": True}):
        packet = dict(failure=True, step=step, line=57, note="secret")
        with pytest.raises(ValueError, match="student client check"):
            probe["read_frame"](io.BytesIO(b"AG_SEAT " + json.dumps(packet).encode() + b"\n"))
        logged = capsys.readouterr().out
        assert "57" in logged and "secret" not in logged and "private" not in logged
        assert ("classroom polling before exit" in logged) == (step == "classroom polling before exit")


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


@pytest.mark.parametrize("path", ["/healthz", "/readyz"])
def test_desktop_health_probes_have_a_fixed_https_destination_and_no_payload(monkeypatch, path):
    client, context = Mock(), object()
    monkeypatch.setattr(probe["http"].client, "HTTPSConnection", client)
    message = dict(method="GET", path=path, headers={"Host": "untrusted"}, body="")
    for changes in ({"method": "POST"}, {"body": "YQ=="}, {"path": path + "?user=1"},
                    {"path": "/instructor"}, {"path": "https://other.test/healthz"}):
        with pytest.raises(ValueError):
            probe["student_request"](11234, message | changes, tls=context)
    with pytest.raises(ValueError):
        probe["student_request"](11234, message)
    client.assert_not_called()
    reply = client.return_value.getresponse.return_value
    reply.read.return_value, reply.status, reply.getheaders.return_value = b"OK", 200, []
    assert probe["student_request"](11234, message, tls=context)["status"] == 200
    client.assert_called_once_with("127.0.0.1", 11234, timeout=30, context=context)
    client.return_value.request.assert_called_once_with("GET", path, None, headers={})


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
