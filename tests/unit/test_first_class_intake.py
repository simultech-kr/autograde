"""Keep the offline IT companion self-contained, release-specific and strictly read-only on replay."""
from base64 import b64encode
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from types import ModuleType, SimpleNamespace

import pytest

pytest.importorskip("fcntl", reason="POSIX institution handoff")
from scripts import build_first_class_intake as kit


@pytest.fixture(scope="module")
def recovery_set():
    data = kit.recovery.tools()
    data["README.md"] = kit.recovery.GUIDE.read_bytes()
    data["SHA256SUMS"] = kit.classroom.shared._sums({k: sha256(v).hexdigest() for k, v in data.items()})
    assert sha256(data["SHA256SUMS"]).hexdigest() == kit.RECOVERY_PIN
    return data


@pytest.fixture
def desk(tmp_path, monkeypatch, recovery_set):
    # Make a deterministic catalog with one tiny surrogate per order. No server is materialized.
    media = tmp_path.resolve() / "source"
    media.mkdir()
    rows = []
    for ed in kit.classroom.EDITIONS:
        for cpu in kit.classroom.ARCHES:
            name = kit.classroom.filename(ed, cpu, release=kit.FIRST_CLASS)
            sink = kit.classroom.shared.Fingerprint()
            sink.write(name.encode())
            rows.append(dict(sink.item(name), release=kit.FIRST_CLASS))
    raw = (json.dumps(dict(schema="autograde.delivery.v1", artifacts=rows, production_approved=False)) + "\n").encode()
    tools = kit.classroom.shared._files(raw)
    profile = replace(kit.PROFILE, verification=sha256(tools["SHA256SUMS"]).hexdigest())
    for module in (kit, kit.receiving):
        monkeypatch.setattr(module, "PROFILE", profile)
    for key, data in ((profile.catalog, tools), (kit.RECOVERY, recovery_set)):
        root = media / key
        root.mkdir()
        for member, body in data.items():
            (root / member).write_bytes(body)
    return media, tmp_path.resolve() / kit.FOLDER


def snapshot(root):
    return {p.relative_to(root): (p.lstat().st_ino, p.lstat().st_mtime_ns, sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file()}


def test_offline_bundle_keeps_approved_bytes_without_writing_sources_or_orders(desk):
    media, target = desk
    sources = snapshot(media)
    report = kit.publish(*desk)
    assert report["release"] == kit.FIRST_CLASS and report["production_approved"] is False
    assert report["orders_created"] == 0 and report["bytes"] < 512 << 10
    assert report["sha256sums"] == sha256((target / "SHA256SUMS").read_bytes()).hexdigest()
    assert report["recovery_sha256sums"] == kit.RECOVERY_PIN
    before = snapshot(target)
    assert not list(target.rglob("*.zip"))
    for key in ("VERIFY.html", "Verify.pyz", "delivery.json"):
        assert (target / key).read_bytes() == (media / kit.PROFILE.catalog / key).read_bytes()
    assert {p.name for p in target.iterdir()} == {"VERIFY.html", "Verify.pyz", "delivery.json", kit.PROBE,
        kit.IDENTITY, "Classroom.pyz", "handover.html", "recovery", "START.html", "SHA256SUMS"}
    for row in (target / "SHA256SUMS").read_text().splitlines():
        pin, name = row.split("  ")
        assert before[Path(name)][2] == pin
    assert len(before) == len((target / "SHA256SUMS").read_text().splitlines()) + 1
    assert kit.publish(*desk, verify=True) == report
    assert snapshot(media) == sources and snapshot(target) == before


@pytest.mark.parametrize("name", ["START.html", "handover.html", "Classroom.pyz", "VERIFY.html", "delivery.json",
                                 "SHA256SUMS", kit.PROBE, kit.IDENTITY, "recovery/README.md", "recovery/SHA256SUMS",
                                 "recovery/" + kit.recovery.NAME, "recovery/" + kit.recovery.SETUP])
def test_changed_companion_is_not_repaired_or_approved(desk, name):
    _, target = desk
    kit.publish(*desk)
    (target / name).write_bytes(b"replacement")
    before = snapshot(target)
    with pytest.raises(ValueError):
        kit.publish(*desk, verify=True)
    assert snapshot(target) == before


@pytest.mark.parametrize("change", ["extra", "missing", "link", "hardlink", "directory-link"])
def test_unknown_or_aliased_entries_rejected(desk, change):
    media, target = desk
    kit.publish(*desk)
    key = target / "recovery" / "README.md"
    if change == "extra":
        (target / "unknown").write_bytes(b"keep")
    elif change == "missing":
        key.unlink()
    elif change == "directory-link":
        key.parent.rename(target.parent / "copy")
        key.parent.symlink_to(target.parent / "copy", target_is_directory=True)
    else:
        key.unlink()
        original = media / kit.RECOVERY / key.name
        (key.hardlink_to if change == "hardlink" else key.symlink_to)(original)
    with pytest.raises(ValueError):
        kit.publish(*desk, verify=True)


@pytest.mark.parametrize("source", ["catalog", "verifier", "recovery", "changed-tools-with-matching-sums"])
def test_reject_modified_media_even_if_extra_hashes_match(desk, source):
    media, target = desk
    if source in ("catalog", "verifier"):
        path = media / kit.PROFILE.catalog / ("delivery.json" if source == "catalog" else "Verify.pyz")
    else:
        path = media / kit.RECOVERY / kit.recovery.NAME
    path.write_bytes(path.read_bytes() + b" ")
    if source == "changed-tools-with-matching-sums":
        (path.parent / "SHA256SUMS").write_bytes(kit.classroom.shared._sums({
            p.name: sha256(p.read_bytes()).hexdigest() for p in path.parent.iterdir() if p.name != "SHA256SUMS"}))
    with pytest.raises(ValueError):
        kit.publish(*desk)
    assert not target.exists()


def test_no_overwrite_and_no_publication_inside_sources(desk):
    media, target = desk
    with pytest.raises(OSError):
        kit.publish(*desk, verify=True)
    assert not target.exists()
    target.mkdir()
    for choice in (target, media / kit.RECOVERY / "nested", media / kit.PROFILE.catalog / "nested"):
        with pytest.raises(ValueError):
            kit.publish(media, choice)
    assert not any(target.iterdir())


def test_only_this_release_four_orders_and_no_signature_bypass(desk):
    media, target = desk
    kit.publish(*desk)
    rows = kit._orders((target / "delivery.json").read_bytes())
    probe = ModuleType("trusted_probe")
    exec(compile((target / kit.PROBE).read_bytes(), kit.PROBE, "exec"), probe.__dict__)
    assert probe.RELEASE == kit.FIRST_CLASS
    assert probe.KITS == {key: (row["size"], row["sha256"]) for key, row in rows.items()}
    assert kit.COURSE not in (target / kit.PROBE).read_text()
    copied = media.parent / "unsigned"
    copied.mkdir()
    plan = (target / "START.html").read_text()
    for (ed, cpu), row in rows.items():
        assert row["name"] in plan and row["sha256"] in plan and kit.PROFILE.manifests[ed][:16] in plan
        path = copied / row["name"]
        path.write_bytes(path.name.encode())
        assert probe._matches(path, *probe.KITS[ed, cpu])
        case = f"{ed}-{cpu}"
        text = kit.guide._COMMANDS["terminal"].replace("@@KEY@@", case).replace("@@ARCHIVE@@", path.name)
        assert text.index("check --delivery") < text.index(" --archive ") < text.index("prepare --delivery")
        # The outer ZIP matches its pinned hash but is unsigned. Never proceed to extraction.
        out = media.parent / "staged"
        proc = subprocess.run(["bash", "-c", text], cwd=target,
                              input=f"{copied}\nSHA256:{'a' * 43}\n{target}\n{out}\n".encode(),
                              timeout=15, capture_output=True)
        assert proc.returncode == 1 and not out.exists() and "확인 중단" in (proc.stderr + proc.stdout).decode()
        path.unlink()


def test_page_is_offline_and_commands_are_syntactically_complete(desk):
    files = kit.contents(desk[0])
    page = files["START.html"].decode()
    assert all(term in page for term in ("서명이 없는 검토용 ZIP", "설치 기록 인수 점검표", "복구 연습",
                "archive.tar.gz", "source.json", "closure.json", "reserve.json", "대장",
                "최신 60점", "이전 최고 100점", kit.RECOVERY_PIN, kit.FIRST_CLASS, "installed.json"))
    assert "default-src 'none'" in page and "unsafe-inline" not in page
    for tag in ("style", "script"):
        inside, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(inside.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    for link in re.findall(r'href="([^"]+)"', page):
        assert (f'id="{link[1:]}"' in page if link.startswith("#") else link in files)
    assert not any(name in page for name in ("localStorage", "sessionStorage", "fetch(", "http://", "https://"))
    for text in kit.guide._COMMANDS.values():
        subprocess.run(["bash", "-n"], input=text.encode(), timeout=5, check=True)
    assert "--expect @@KEY@@" in kit.guide._COMMANDS["installed"] and "--json" in kit.guide._COMMANDS["installed"]


def test_cli_rejects_duplicate_input_and_both_actions(desk):
    media, target = desk
    command = [sys.executable, "-ISB", kit.__file__, "--media", media, "--verify", target]
    for more in (["--output", target], ["--media", media], ["--verify", target]):
        proc = subprocess.run([*command, *more], timeout=10, capture_output=True)
        assert proc.returncode == 2 and not target.exists()


_ABSENT = "MainPID=0\nLoadState=not-found\nActiveState=inactive\n"


@pytest.fixture
def host_probe(desk):
    """Execute the generated script with no calls to local Docker, systemd or the network."""
    source = kit.contents(desk[0])[kit.PROBE]
    probe = ModuleType("offline_probe")
    exec(compile(source, kit.PROBE, "exec"), probe.__dict__)
    probe._ubuntu = probe._python = lambda: True
    probe.platform = SimpleNamespace(machine=lambda: "x86_64")
    probe._tools = lambda _: dict(git=True, nginx=True, openssl=True, node=True, npm=True)
    probe._probe = lambda _, name, *args: {"node": "v24.18.0", "npm": "11.0.0"}[name]
    probe._docker = lambda *_: ""
    probe._occupied = set
    probe._space = lambda *_: ""
    state = SimpleNamespace(socket=stat.S_IFSOCK, result=subprocess.CompletedProcess([], 0, _ABSENT, ""),
                            calls=[], uid=1101, euid=1101)

    def lstat(path):
        assert path == "/run/dbus/system_bus_socket"
        if isinstance(state.socket, Exception):
            raise state.socket
        return SimpleNamespace(st_mode=state.socket)

    def run(argv, **kwargs):
        state.calls.append((argv, kwargs))
        if isinstance(state.result, Exception):
            raise state.result
        return state.result

    assert probe.MACHINE_ID == Path("/etc/machine-id")
    probe.MACHINE_ID = desk[0].parent / "synthetic-id"
    probe.MACHINE_ID.write_bytes(b"0123456789abcdef" * 2 + b"\n")
    probe.os = SimpleNamespace(lstat=lstat, getuid=lambda: state.uid, geteuid=lambda: state.euid, getenv=lambda _: None,
                               open=os.open, read=os.read, close=os.close, fstat=os.fstat, O_RDONLY=os.O_RDONLY,
                               O_NOFOLLOW=os.O_NOFOLLOW, O_NONBLOCK=os.O_NONBLOCK)
    probe.subprocess = SimpleNamespace(run=run, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired,
                                       SubprocessError=subprocess.SubprocessError)
    return probe, state


def _bus(report):
    row, = [r for r in report["checks"] if r["id"] == "system_bus"]
    assert "private-error" not in json.dumps(report)
    assert report["ok"] is (row["status"] == "pass")
    if not report["ok"]:
        assert row["status"] == "blocked" and row["action"]
    return row


@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
@pytest.mark.parametrize("empty", ["", "UnitFileState=\n"])
def test_preflight_checks_real_query_shape_with_only_clean_environment(host_probe, arch, empty):
    probe, state = host_probe
    probe.platform.machine = lambda: arch
    state.result.stdout += empty
    assert _bus(probe.check())["status"] == "pass"
    assert state.calls == [(["/usr/bin/systemctl", "show", "autograde-intake-probe.service",
                            "--property=LoadState,ActiveState,MainPID,UnitFileState"],
                           dict(stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
                                env={"PATH": "/usr/bin:/bin", "LANG": "C"}, cwd="/"))]


@pytest.mark.parametrize("socket", [FileNotFoundError(), PermissionError("private-error"), stat.S_IFREG, stat.S_IFLNK])
def test_preflight_missing_system_bus_blocks_before_call(host_probe, socket):
    probe, state = host_probe
    state.socket = socket
    assert _bus(probe.check())["status"] == "blocked"
    assert state.calls == []


@pytest.mark.parametrize("uid,euid", [(0, 0), (1000, 0), (1000, 1001)])
def test_preflight_only_probes_as_real_install_account(host_probe, uid, euid):
    probe, state = host_probe
    state.uid, state.euid = uid, euid
    assert probe.check()["ok"] is False
    assert probe._system_bus() and state.calls == []


@pytest.mark.parametrize("result", [
    PermissionError("private-error"), FileNotFoundError(), subprocess.TimeoutExpired("private-error", 20),
    subprocess.CompletedProcess([], 1, _ABSENT, ""), subprocess.CompletedProcess([], 0, _ABSENT, "private-error"),
    *[subprocess.CompletedProcess([], 0, text, "") for text in (
        "", "MainPID=0\n", _ABSENT + "MainPID=0\n", _ABSENT + "extra=value\n",
        _ABSENT.replace("inactive", "active"), _ABSENT.replace("not-found", "loaded"),
        _ABSENT.replace("=0", "=23"), _ABSENT + "UnitFileState=enabled\n")],
])
def test_preflight_query_errors_or_ambiguous_response_block_preparation(host_probe, result):
    probe, state = host_probe
    state.result = result
    assert _bus(probe.check())["status"] == "blocked" and len(state.calls) == 1


def _machine_check(probe, expected):
    report = probe.check()
    checks = {row["id"]: row for row in report["checks"]}
    assert checks["system_bus"]["status"] == "pass"
    assert (checks["machine_id"]["status"] == "pass") is expected
    assert report["ok"] is expected
    if not expected:
        assert checks["machine_id"]["status"] == "blocked"
        assert "전산 담당자" in checks["machine_id"]["action"]
    assert "private-error" not in json.dumps(report)


@pytest.mark.parametrize("payload", [b"0123456789abcdef" * 2, b"0" * 31 + b"1\n"])
def test_machine_id_read_is_bounded_read_only_and_private(host_probe, payload, capsys):
    probe, _ = host_probe
    path = probe.MACHINE_ID
    path.write_bytes(payload)
    before = snapshot(path.parent)
    reads = []

    def read(fd, count):
        reads.append(count)
        return os.read(fd, count)

    def open_probe(target, flags):
        assert target == path and flags == os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        return os.open(target, flags)

    probe.os.open = open_probe
    probe.os.read = read
    _machine_check(probe, True)
    for args in ([], ["--json"]):
        assert probe.main(args) == 0
        output = capsys.readouterr()
        assert not output.err and "서버 식별 정보" in output.out
        for secret in (payload.strip().decode(), sha256(payload).hexdigest(), sha256(payload.strip()).hexdigest()):
            assert secret not in output.out
    assert reads == [34] * 3 and snapshot(path.parent) == before


@pytest.mark.parametrize("body", [b"", b"0" * 32, b"0" * 32 + b"\n", b"uninitialized\n", b"1" * 31,
                                  b"1" * 33, b"1" * 32 + b" ", b"A" * 32, b"g" * 32, b"\xff" * 32, b"1" * 4096])
def test_bad_machine_id_blocks_independently_of_dbus(host_probe, body):
    probe, _ = host_probe
    probe.MACHINE_ID.write_bytes(body)
    if len(body) not in (32, 33):
        probe.os.open = lambda *_: pytest.fail("Never open oversized or truncated inputs")
    _machine_check(probe, False)
    assert probe.MACHINE_ID.read_bytes() == body


@pytest.mark.parametrize("change", ["missing", "directory", "symlink", "fifo"])
def test_machine_id_never_opens_alias_or_pipe(host_probe, change):
    probe, _ = host_probe
    path = probe.MACHINE_ID
    path.rename(path.with_name("other"))
    if change == "directory":
        path.mkdir()
    elif change == "symlink":
        path.symlink_to(path.with_name("other"))
    elif change == "fifo":
        os.mkfifo(path)
    probe.os.open = lambda *_: pytest.fail("Refuse unexpected file type before open")
    _machine_check(probe, False)


@pytest.mark.parametrize("change", ["permission", "short-read", "different-file", "replaced-path"])
def test_machine_id_fails_closed_on_permission_or_change(host_probe, change):
    probe, _ = host_probe
    path = probe.MACHINE_ID
    other = path.with_name("other")
    other.write_bytes(path.read_bytes())

    def read(fd, count):
        result = os.read(fd, count)
        if change == "replaced-path":
            other.replace(path)
        return result.rstrip() if change == "short-read" else result

    def open_probe(target, flags):
        if change == "permission":
            raise PermissionError("private-error")
        return os.open(other if change == "different-file" else target, flags)

    probe.os.open = open_probe
    probe.os.read = read
    _machine_check(probe, False)


@pytest.mark.parametrize("uid,euid", [(0, 0), (1101, 0), (1101, 1102)])
def test_machine_id_never_probes_as_root_or_different_account(host_probe, uid, euid):
    probe, state = host_probe
    state.uid, state.euid = uid, euid
    probe.os.open = lambda *_: pytest.fail("Only inspect as the installation account")
    assert probe._machine_id()
    assert probe.check()["ok"] is False
