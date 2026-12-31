"""Test scope, cleanup and staging. No engine or installation is used here."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX isolated host", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_offline_amd64 as host
finally:
    sys.path[:] = saved


@pytest.fixture
def sources(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, delivery = root / "media", root / "checkers"
    server = media / host.kit.FOLDER
    server.mkdir(parents=True)
    delivery.mkdir()
    installer = root / host.INSTALLER
    installer.write_bytes(b"launcher QA")
    node = root / "node.tgz"
    node.write_bytes(b"x86 test tarball")
    monkeypatch.setattr(host, "NODE", sha256(node.read_bytes()).hexdigest())
    (delivery / host.CHECKER).write_bytes(b"amd64")
    monkeypatch.setitem(host.kit.PINS, "amd64", sha256(b"amd64").hexdigest())
    for ed in host.kit.app.PINS:
        (server / f"Autograde-Portal-{ed}.zip").write_bytes(ed.encode())
        monkeypatch.setitem(host.kit.app.PINS, ed, sha256(ed.encode()).hexdigest())
    (server / "extra.csv").write_bytes(b"never stage")
    return SimpleNamespace(media=media, delivery=delivery, server=server, installer=installer,
                           node=node, output=root / "summary.json")


@pytest.mark.parametrize("ed", ["standard", "google"])
def test_only_single_edition_and_physical_inputs_staged(sources, ed):
    f = sources
    stream = BytesIO()
    n = host.stage(stream, f.media, f.delivery, f.node, f.installer.read_bytes(), ed)
    assert n == len(stream.getvalue()) and stream.tell() == 0 and n % tarfile.RECORDSIZE == 0
    with tarfile.open(fileobj=stream, mode="r:") as tar:
        name = f"Autograde-Portal-{ed}.zip"
        assert tar.getnames() == ["node.tgz", host.CHECKER, name, host.INSTALLER, "smoke.py", "INPUTS"]
        assert all(entry.mode == 0o600 and entry.isfile() for entry in tar)
        assert tar.extractfile(name).read() == ed.encode()
        assert tar.extractfile(host.INSTALLER).read() == f.installer.read_bytes()
        compile(tar.extractfile("smoke.py").read(), "smoke.py", "exec")
        lines = tar.extractfile("INPUTS").read().decode().splitlines()
        assert lines == [sha256(tar.extractfile(k).read()).hexdigest() + "  " + k for k in tar.getnames()[:-1]]


@pytest.mark.parametrize("defect", ["other-edition", "corrupt-checker", "wrong-node", "symlink", "hardlink"])
def test_mixed_or_replaced_inputs_do_not_stage(sources, defect):
    f = sources
    archive = f.server / "Autograde-Portal-standard.zip"
    if defect == "other-edition":
        archive.write_bytes(b"google")
    elif defect == "corrupt-checker":
        (f.delivery / host.CHECKER).write_bytes(b"amd63")
    elif defect == "wrong-node":
        f.node.write_bytes(b"arm")
    elif defect == "symlink":
        moved = archive.rename(f.server / "real.zip")
        archive.symlink_to(moved)
    else:
        os.link(archive, f.server / "link.zip")
    with pytest.raises((ValueError, OSError)):
        host.stage(BytesIO(), f.media, f.delivery, f.node, f.installer.read_bytes(), "standard")


@pytest.mark.parametrize("defect", [
    "missing", "false-success", "approved", "grading", "wrong-pin", "scope", "tampering",
    "integer", "leftover", "unknown-field", "size", "repeated", "installer",
])
def test_evidence_is_scoped_to_the_actual_build(sources, defect):
    f = sources
    launcher = f.installer.read_bytes()
    record = host.receipt(launcher, dict.fromkeys(host.kit.app.PINS, tarfile.RECORDSIZE))
    f.output.write_bytes(host.x86.encode(record))
    host.verify(f.output, launcher)
    row = record["editions"]["standard"]
    if defect == "missing":
        del record["editions"]["google"]
    elif defect == "false-success":
        row["launcher"]["installed"] = True
    elif defect == "approved":
        record["production_approved"] = True
    elif defect == "grading":
        record["grading_tested"] = True
    elif defect == "wrong-pin":
        row["launcher"]["image"] = host.kit.app.report.image("arm64")
    elif defect == "scope":
        record["install_network"] = True
    elif defect == "tampering":
        row["corrupted_archive_rejected"] = False
    elif defect == "integer":
        row["launcher"]["ok"] = 1
    elif defect == "leftover":
        row["scratch_empty"] = False
    elif defect == "unknown-field":
        row["unreviewed"] = "discard"
    elif defect == "size":
        record["input_tar_bytes"]["standard"] = True
    elif defect == "installer":
        launcher += b"changed"
    raw = host.x86.encode(record)
    if defect == "repeated":
        raw = b'{"passed":false,' + raw[1:]
    f.output.write_bytes(raw)
    with pytest.raises(ValueError):
        host.verify(f.output, launcher)


@pytest.mark.parametrize("case", ["ok", "changed-launcher", "bad-second-edition", "cleanup-failed"])
def test_apt_is_the_only_online_phase_and_no_partial_success(sources, monkeypatch, case):
    f = sources
    calls = []
    cleaned = []
    images = []
    checked = []

    class Engine:
        platform = "linux/amd64"

        @contextmanager
        def container(self, image, *cmd, online=False):
            calls.append((image, online))
            if online:
                assert image == host.x86.BASE
                yield "apt-only"
            else:
                assert image == "temporary-os" and cmd[2] == host.x86.SETUP
                yield cmd[-1]

        def docker(self, *args, **kw):
            if args[0] == "image":
                return self.platform
            if args[-1] == "apt-only":
                return ""
            assert args[:2] == ("start", "-ai") and kw["stdin"].tell() == 0
            row = host.expected(args[-1])
            if args[-1] == "google" and case == "bad-second-edition":
                row["docker_socket_absent"] = False
            return json.dumps(row)

        def commit(self, item):
            images.append(item)
            return "temporary-os"

        def clean(self, items):
            cleaned.extend(items)
            if case == "cleanup-failed":
                raise ValueError("in use")

    def inspect(path):
        checked.append(path)
        return b"changed" if len(checked) == 2 and case == "changed-launcher" else path.read_bytes()

    monkeypatch.setattr(host.x86, "Engine", lambda *_: Engine())
    monkeypatch.setattr(host.kit, "check", lambda *_: None)
    monkeypatch.setattr(host, "launcher", inspect)
    args = (f.media, f.delivery, f.node, f.installer, f.output)
    if case == "ok":
        host.run(*args)
        host.verify(f.output, f.installer.read_bytes())
        with pytest.raises(ValueError):
            host.run(*args)
    else:
        with pytest.raises(ValueError):
            host.run(*args)
        assert not f.output.exists()
    assert images == ["apt-only"] and cleaned == ["temporary-os"]
    assert calls == [(host.x86.BASE, True), ("temporary-os", False), ("temporary-os", False)]
