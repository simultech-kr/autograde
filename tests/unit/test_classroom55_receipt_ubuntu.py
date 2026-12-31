"""Mock Ubuntu transport, short synthetic ZIPs and no Docker, APT or keys."""

import json
import subprocess
import tarfile
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


@pytest.fixture
def qa(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_classroom55_receipt_ubuntu as module

    def blocked(*a, **kw):
        pytest.fail("A unit test tried to run an external program")

    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(module, "Engine", blocked)
    return module


@pytest.mark.parametrize("suffix", [b"", b"extra", b"other"])
def test_byte_comparison_includes_the_final_block_and_eof(tmp_path, qa, suffix):
    data = b"a" * (1 << 20) + b"end"
    output = tmp_path / "Compact.zip"
    output.write_bytes(data)
    server, classroom = tmp_path / "server", tmp_path / "classroom"
    with ZipFile(server, "w") as f:
        f.writestr(output.name, data)
    with ZipFile(classroom, "w") as f:
        f.writestr(
            "server/" + output.name,
            data + suffix if suffix != b"other" else data[:-1] + b"x",
        )
    if suffix:
        with pytest.raises(AssertionError):
            qa.compare_bytes(output, server, classroom)
    else:
        qa.compare_bytes(output, server, classroom)


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_payload_contains_only_selected_artifacts_and_two_pinned_previous_kits(
    qa, tmp_path, monkeypatch, arch
):
    args = SimpleNamespace(
        media=tmp_path.resolve(), tool=tmp_path, sha256="a" * 64, arch=arch
    )
    chosen, tools, headers = {}, {qa.mac.CLI: b"receiver", qa.REBUILD: b"helper"}, {}
    for group in qa.mac.PINS:
        rows = []
        for scope, flags, path in qa.mac.selections(args.media):
            if scope != group or (
                flags[0] != "--update" and flags[-1] != "ubuntu-" + arch
            ):
                continue
            content = path.name.encode()
            digest = qa.mac.digest(content)
            rows.append(
                {
                    "name": path.name,
                    "audience": "institution",
                    "release": qa.release.VERSION,
                    "size": len(content),
                    "sha256": digest,
                    "chunks": [digest],
                }
            )
            chosen[flags] = (path.name, group, content)
        raw = json.dumps(
            {
                "schema": "autograde.delivery.v1",
                "production_approved": False,
                "artifacts": rows,
            }
        ).encode()
        tools[f"manifests/{group}/delivery.json"] = raw
        headers[group] = {
            "delivery.json": raw,
            "publisher.pub": b"fixture",
            "delivery.json.sig": b"proof",
        }

    def sign(work, manifests):
        (work / "test-only").write_bytes(b"MUST_NOT_LEAVE_HOST")
        return "TEST-PIN", headers

    def stage(work, *cmd):
        name, scope, content = chosen[
            cmd[cmd.index("--media") + 2 : cmd.index("--output")]
        ]
        out = cmd[cmd.index("--output") + 1]
        (out / "artifacts").mkdir(parents=True)
        (out / "artifacts" / name).write_bytes(content)
        for key, raw in headers[scope].items():
            (out / key).write_bytes(raw)
        return json.dumps(
            {
                "signature_verified": True,
                "artifact": name,
                "release": qa.release.VERSION,
                "manifest_sha256": qa.mac.PINS[scope],
            }
        ).encode()

    old = {
        f"Autograde-Compact-{ed}-ubuntu-{arch}.zip": ed.encode() for ed in qa.EDITIONS
    }
    monkeypatch.setattr(qa, "receiver", lambda *_: tools)
    monkeypatch.setattr(qa.mac, "sign", sign)
    monkeypatch.setattr(qa.mac, "launch", stage)
    monkeypatch.setattr(
        qa,
        "issued",
        lambda media, n, name: old[name] if n == 54 else pytest.fail("wrong version"),
    )
    monkeypatch.setattr(
        qa, "compact_pins", lambda n: {k: qa.mac.digest(v) for k, v in old.items()}
    )
    stream = BytesIO()
    result = qa.prepare_payload(args, stream)
    assert len(result) == 5 and {n for n, _ in result.values()} == {
        name for name, _, _ in chosen.values()
    }
    assert b"MUST_NOT_LEAVE_HOST" not in stream.getvalue()
    with tarfile.open(fileobj=stream, mode="r:") as archive:
        assert len(archive.getnames()) == 27
        assert all(m.isfile() and m.mode == 0o600 for m in archive.getmembers())
        data = {n: archive.extractfile(n).read() for n in archive.getnames()}
        assert all(data[n] == raw for n, raw in old.items())
        compile(data["trial.py"], "trial.py", "exec")
        sums = data.pop("INPUTS")
        assert (
            sums
            == "".join(
                f"{sha256(raw).hexdigest()}  {n}\n" for n, raw in sorted(data.items())
            ).encode()
        )


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
@pytest.mark.parametrize("corrupt", [False, True])
def test_engine_passes_material_only_to_offline_job_and_cleans_images(
    qa, monkeypatch, tmp_path, arch, corrupt
):
    args = SimpleNamespace(arch=arch, sha256="a" * 64, output=tmp_path / "result.json")
    rows = {
        name: (name + ".zip", "b" * 64)
        for name in (
            "classroom-standard",
            "classroom-google",
            "server-standard",
            "server-google",
            "update",
        )
    }
    cases = {
        mode: {
            "archive": name,
            "sha256": pin,
            "copy_reverified": True,
            "private_permissions": True,
            "wrong_fingerprint_refused": True,
            "wrong_task_refused": True,
            "cross_signature_refused": True,
            "same_size_change_refused": True,
            "overwrite_refused": True,
        }
        for mode, (name, pin) in rows.items()
    }
    compact = {}
    for edition in qa.EDITIONS:
        name = f"Autograde-Compact-{edition}-ubuntu-{arch}.zip"
        compact[edition] = {
            "input_sha256": qa.compact_pins(54)[name],
            "output_sha256": qa.compact_pins(55)[name],
            "server_bytes_matched": True,
            "classroom_bytes_matched": True,
            "original_inputs_unchanged": True,
            "overwrite_refused": True,
        }
    report = {
        "ubuntu": "24.04",
        "machine": qa.MACHINE[arch],
        "python": "3.12.3",
        "cases": cases,
        "reconstruction": compact,
    }
    if corrupt:
        report["untrusted"] = "PRIVATE"
    events = []

    class FakeEngine:
        def __init__(self, token, cpu):
            self.platform = "linux/" + cpu

        @contextmanager
        def container(self, image, *cmd, online=False):
            if online:
                assert image == qa.BASE and "openssh-client" in cmd[-1]
            else:
                assert image == "fixture" and cmd[-2:] == (arch, qa.release.VERSION)
            yield "apt" if online else "job"

        def docker(self, *cmd, **kw):
            if cmd[:2] == ("image", "inspect"):
                return self.platform
            events.append((cmd[-1], "stdin" in kw))
            return json.dumps(report)

        def commit(self, item):
            assert item == "apt"
            return "fixture"

        def clean(self, images):
            events.append(tuple(images))

    monkeypatch.setattr(qa, "prepare_payload", lambda *a: rows)
    monkeypatch.setattr(qa, "Engine", FakeEngine)
    if corrupt:
        with pytest.raises(ValueError, match="guest evidence"):
            qa.rehearse(args)
    else:
        attestation = qa.rehearse(args)
        assert (
            attestation["cases"] == cases and attestation["reconstruction"] == compact
        )
        assert not attestation["intake_network"] and not attestation["host_mounts"]
        assert (
            not attestation["publisher_verified"]
            and not attestation["private_key_in_guest"]
        )
    assert events == [("apt", False), ("job", True), ("fixture",)]
