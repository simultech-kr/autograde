"""Offline host contract with tiny synthetic disks, never a VM, Docker or external media."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from textwrap import dedent
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu host checks use POSIX tooling", allow_module_level=True)

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm"), str(root / "tests/unit")]
    import check_first_class_x86 as previous
    import check_prebuilt_x86 as job
    import first_x86_verify as previous_checks
    import prebuilt_guest
    import prebuilt_verify as checks
    from test_prebuilt_verify import synthetic
finally:
    sys.path[:] = old


def digest(data):
    return sha256(data).hexdigest()


def test_private_runtime_uses_new_archive_without_changing_original_trial():
    old_handlers = previous.materials, previous.controller, previous.observe, previous.verified, previous.runtime
    first = job.trial()
    second = job.trial()
    assert previous is not first and first is not second
    assert first.runtime is not previous.runtime and first.runtime.check_runtime is job.check_runtime
    assert first.runtime.NODE_PIN == job.NODE_PIN == "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd"
    assert job.NODE_SIZE == 64_168_271
    assert previous.runtime.NODE_PIN == "783130984963db7ba9cbd01089eaf2c2efb055c7c1693c943174b967b3050cb8"
    assert old_handlers == (previous.materials, previous.controller, previous.observe, previous.verified, previous.runtime)
    assert (first.materials, first.controller, first.observe, first.verified) == (
        prebuilt_guest.materials, job.controller, job.observe, job.verified)
    for edition in ("standard", "google"):
        files = {"boot_candidate.py": job.vm.common.boot_program(edition), job.vm.common.recovery.NAME: b"test"}
        old_code = previous.controller(files, None, edition)["controller.py"]
        code = first.controller(files, None, edition)["controller.py"]
        assert checks.GUEST.encode() in code and previous_checks.GUEST.encode() in old_code
        assert b'run("/opt/node/bin/node", "--version") == "v26.15.1"' in code
        assert b"v24.18.0" not in code and job.CPU.encode() in code
        assert b"v26.15.1" not in old_code and job.CPU.encode() not in old_code
        assert previous.controller(files, None, edition)["controller.py"] == old_code


@pytest.mark.parametrize("bad", [None, "single", "avx", "cx16", "npm"])
def test_guest_checks_each_vcpu_and_npm_as_the_installer(bad):
    flags = "flags : lm cx16 lahf_lm popcnt pni ssse3 sse4_1 sse4_2"
    other = flags.replace("cx16", "") if bad == "cx16" else flags + (" avx" if bad == "avx" else "")
    text = flags if bad == "single" else flags + "\n" + other

    def run(*cmd):
        assert cmd == ("installer", "/opt/node/bin/npm", "--version")
        return "11.21.0" if bad == "npm" else "11.21.3"

    scope = dict(Path=lambda _: SimpleNamespace(read_text=lambda: text), USER=["installer"], run=run)
    if bad:
        with pytest.raises(AssertionError):
            exec(dedent(job.CPU), scope)
    else:
        exec(dedent(job.CPU), scope)


def test_runtime_digest_length_and_no_alias(tmp_path, monkeypatch):
    node = tmp_path.resolve() / "node"
    node.write_bytes(b"pin")
    monkeypatch.setattr(job, "NODE_PIN", digest(node.read_bytes()))
    monkeypatch.setattr(job, "NODE_SIZE", 3)
    job.check_runtime(node)
    for data in (b"bad", b"pin!"):
        node.write_bytes(data)
        with pytest.raises(ValueError):
            job.check_runtime(node)
    node.write_bytes(b"pin")
    alias = node.with_suffix(".link")
    alias.symlink_to(node)
    with pytest.raises(ValueError):
        job.check_runtime(alias)
    os.link(node, node.with_suffix(".hard"))
    with pytest.raises(ValueError):
        job.check_runtime(node)


def denied(*args, **kwargs):
    pytest.fail("Replay must not start a machine or query a runtime")


@pytest.fixture
def mini(tmp_path, monkeypatch):
    """Use real report and controller validation, dummy bytes for kit files and a 64 KiB disk."""
    home = tmp_path.resolve()
    node = home / "node.tgz"
    node.write_bytes(b"synthetic Node")
    host = job.trial()
    host.observe = host.runtime.check_runtime = denied
    host.runtime.profile = SimpleNamespace(trusted=denied)
    real = job.vm
    books, files, pins = {}, {}, {}
    for edition in ("standard", "google"):
        rows, inputs = synthetic(edition)
        payload = {name: (edition + name).encode() for name in inputs[0] if name != "controller.py"}
        payload["boot_candidate.py"] = prebuilt_guest.candidate(real.common.boot_program(edition), edition)
        pins.update({(name, body): inputs[0][name] for name, body in payload.items()})
        books[edition], files[edition] = rows, payload

    def hashes(data):
        return {k: pins.get((k, v), digest(v)) for k, v in data.items()}

    def package(bundle, stage):
        (stage / "input.tar").write_bytes(bundle["controller.py"])
        (stage / "report.raw").write_bytes(real.amd.MARK + digest(bundle["controller.py"]).encode() + b"\n")

    vm = SimpleNamespace(controller=real.controller, change=real.change, BUS=real.BUS,
                         machine=lambda: {"assemble": b"small"}, system=denied,
                         amd=SimpleNamespace(MARK=real.amd.MARK, boot=SimpleNamespace(package=package, vm=real.amd.boot.vm)),
                         move=SimpleNamespace(LIMIT=65536, OFFSET=16384, hashes=hashes))
    monkeypatch.setattr(job, "vm", vm)
    monkeypatch.setattr(job, "NODE_PIN", digest(node.read_bytes()))
    monkeypatch.setattr(job, "NODE_SIZE", node.stat().st_size)
    host.materials = lambda media, edition: files[edition]

    def boot(edition, step, prior=None, fault=None):
        transfer = b"x" * 12345
        bundle = job.controller(files[edition], prior, edition)
        folder = home / (edition + str(step))
        book = books[edition][step]
        record = json.loads(book["raw"])
        record["transfer"] = digest(transfer)
        for field in ("boot", "machine", "cert"):
            record[field] = digest((edition + record[field]).encode())
        raw = previous_checks.encode(record).rstrip()
        serial = book["serial"].replace(digest(book["raw"].encode()), digest(raw))
        original = serial.split("[field] program-")[1][:64]
        if fault != "controller":
            serial = serial.replace(original, digest(bundle["controller.py"]))
        if fault == "console":
            serial += "untrusted\n"

        def system(work, destination, paths):
            assert destination == folder and {p.name for p in paths} == {
                "assemble", "node.tgz", "input.tar", "report.raw"}
            stage = paths[0].parent
            assert (stage / "input.tar").read_bytes() == bundle["controller.py"]
            assert (stage / "node.tgz").read_bytes() == node.read_bytes()
            (folder / "guest.log").write_bytes(serial.encode())
            if fault == "interrupted":
                raise RuntimeError("synthetic interruption")
            disk = bytearray((stage / "report.raw").read_bytes())
            disk[8192:8192+len(raw)] = raw
            if not step:
                disk[vm.move.OFFSET:vm.move.OFFSET+len(transfer)] = transfer
            if fault in ("marker", "proof", "transfer", "padding"):
                disk[{"marker": 0, "proof": 8192, "transfer": vm.move.OFFSET, "padding": -1}[fault]] ^= 1
            (folder / "report.raw").write_bytes(disk)
            if fault == "input":
                (stage / "node.tgz").write_bytes(b"changed")
            if fault == "extra":
                (folder / "unexpected").touch()

        vm.system = system
        return job.observe(home, folder, node, bundle, step)

    return SimpleNamespace(host=host, home=home, files=files, boot=boot)


@pytest.mark.parametrize("fault", ["interrupted", "controller", "input", "extra", "marker", "proof",
                                   "transfer", "padding", "console"])
def test_failed_stage_discards_only_private_inputs(mini, fault):
    with pytest.raises(RuntimeError if fault == "interrupted" else ValueError):
        mini.boot("standard", 0, fault=fault)
    folder = mini.home / "standard0"
    kept = {"guest.log"} if fault == "interrupted" else {"guest.log", "report.raw"}
    if fault == "extra":
        kept.add("unexpected")
    assert set(os.listdir(folder)) == kept
    assert (mini.home / "node.tgz").read_bytes() == b"synthetic Node"


def report(mini, edition):
    a, original, payload, first = mini.boot(edition, 0)
    b, replacement, empty, second = mini.boot(edition, 1, original)
    assert payload == b"x" * 12345 and empty == b""
    assert original["transfer"] == replacement["transfer"] == digest(payload)
    size = 0
    for step in range(2):
        folder = mini.home / (edition + str(step))
        assert set(os.listdir(folder)) == {"guest.log", "report.raw"}
        size += sum(p.stat().st_size for p in folder.iterdir())
    result = job.verified(edition, mini.files[edition], [a, b], [first, second], size)
    assert result["cpu"] == "Nehalem-v1" and result["no_avx"] and result["prebuilt_web"]
    assert result["node"] == "v26.15.1" and result["node_sha256"] == job.NODE_PIN
    assert result["npm"] == "11.21.3" and result["installer_system_bus"]
    assert result["current"] == 60 and result["previous_best"] == 100
    assert not result["production_approved"]
    return result


def test_read_only_replay_and_damaged_installation_receipts(mini):
    media, out = mini.home / "media", mini.home / "reports"
    media.mkdir()
    for edition in ("standard", "google"):
        directory = out / edition
        directory.mkdir(parents=True)
        result = report(mini, edition)
        (directory / "verified.json").write_bytes(mini.host.move.encode(result))
        (directory / "summary.json").write_bytes(mini.host.move.encode(dict(result, scratch_removed=True)))
    before = {p: p.stat().st_mtime_ns for p in out.rglob("*")}
    mini.host.run(media, out, verify=True)
    assert before == {p: p.stat().st_mtime_ns for p in out.rglob("*")}
    for name in ("verified.json", "summary.json"):
        path = out / "google" / name
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b"v26.15.1", b"v24.18.0"))
        with pytest.raises(ValueError):
            mini.host.run(media, out, verify=True)
        path.write_bytes(raw)
    mini.files["standard"]["Autograde-Web.pyz"] = b"changed"
    with pytest.raises(ValueError):
        mini.host.run(media, out, verify=True)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "wrong-type", "oversize", "bad-hex"])
def test_summary_bounds_and_order(mini, fault):
    data = report(mini, "standard")
    logs, events, size = data["console_sha256"], data["evidence"], data["temporary_file_bytes"]
    if fault == "missing":
        logs.pop()
    elif fault == "duplicate":
        events[1] = events[0]
    elif fault == "wrong-type":
        size = float(size)
    elif fault == "oversize":
        size = 2 * (job.vm.move.LIMIT + (2 << 20)) + 1
    else:
        logs[1] = "g" * 64
    with pytest.raises(ValueError):
        job.verified("standard", mini.files["standard"], events, logs, size)


@pytest.mark.parametrize("state", ["waiting", "pending", "just-finished", "unsuccessful"])
def test_cleanup_may_resume_an_existing_report_but_never_start_a_new_host(tmp_path, monkeypatch, state):
    root = tmp_path.resolve()
    folder = root / "standard"
    folder.mkdir()
    args = (root / "media", root, root / "work", root / "node.tgz", "standard", 1)
    marker = folder / ("pending-1234567890abcdef.json" if state == "pending" else "waiting.json")
    if state in ("waiting", "pending"):
        marker.touch()
    monkeypatch.setattr(prebuilt_guest, "materials", lambda *_: {"example": b"input"})
    host = job.trial()
    host.observe = host.runtime.check_runtime = denied
    calls = []

    def run_one(*_args):
        assert state in {"just-finished", "unsuccessful"}
        calls.append("initial attempt")
        if state == "just-finished":
            marker.touch()
        raise ValueError("stopped")

    def clean(media, output, work, fd, wait):
        assert marker.exists() and (media, output, work, fd, wait) == (*args[:3], args[-1], 300)
        calls.append("cleanup")

    host.run_one = run_one
    host.retire = clean
    host.read = lambda *params: params
    if state == "unsuccessful":
        with pytest.raises(ValueError, match="stopped"):
            host.finish_edition(*args)
        assert calls == ["initial attempt"]
    else:
        assert host.finish_edition(*args) == (folder, "standard", {"example": b"input"})
        assert calls == (["initial attempt", "cleanup"] if state == "just-finished" else ["cleanup"])
