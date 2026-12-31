"""Offline negative controls for VM receipts. No engine, live credentials or real classes."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

from test_x86_fixtures import report_disk


if sys.platform == "win32":
    pytest.skip("POSIX-only QA host", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
path = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import x86_host as host
finally:
    sys.path[:] = path
fit, media = host.fit, host.inputs
release = fit.release


def encode(data):
    return json.dumps(data, sort_keys=True).encode() + b"\n"


@contextmanager
def trial(home, editions=("standard", "google"), **changes):
    home = home.resolve()
    home.chmod(0o700)
    kits = fit._catalog()
    pins = {f"{d}/{n}.py": sha256(n.encode()).hexdigest() for d, names in media.QA.items() for n in names}
    pins.update({"Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN,
                 "docs/testing/assets/compact54/SHA256SUMS": release.SUMS_PIN,
                 "kits/SHA256SUMS": release.SUMS_PIN, "kits/START.html": kits["START.html"],
                 "amd64.zip": media.FIELD_ARCHIVE, "deps.zip": media.FIELD_DEPS,
                 "tests/isolated/check_menu_fit_assets.py": fit.VM_CHECKER_SHA})
    for name in ("fast_update_trial", "setup.sha256", "operations.sha256"):
        pins[name] = sha256(name.encode()).hexdigest()
    expected = {}
    for ed in media.EDITIONS:
        name = f"Autograde-Compact-{ed}-ubuntu-amd64.zip"
        pins[f"kits/{name}"] = kits[name]
        expected[ed] = dict(target=media.TARGET, release=release.VERSION, kit_sha256=kits[name],
                            operations_sha256=release.OPERATIONS_PIN, server_sha256=release.ARCHIVES[ed],
                            tool_sha256=release.SETUP_PIN, wheel_sha256=release.WHEEL)
    staged = "".join(f"{value}  {name}\n" for name, value in pins.items()).encode()
    (home / "staged.sha256").write_bytes(staged)
    (home / "input.json").write_bytes(encode(dict(
        release=release.VERSION, target=media.TARGET, default_editions=list(editions), expected=expected,
        input_sha256=sha256(b"fake").hexdigest(), staged_sha256=sha256(staged).hexdigest(),
        grader_sha256=media.GRADER, files=len(pins) + 1, production_approved=False)))
    log = ["QEMU emulator version 8.2.2", "Linux 6.8.0-163-generic x86_64", 'PRETTY_NAME="Ubuntu 24.04 LTS"',
           "v26.15.1", "Python 3.12.3", "Docker version 29.1.3", *[name + ": OK" for name in pins]]
    payloads = []
    for ed in editions:
        row = json.loads((ROOT / f"docs/testing/assets/portal54/ubuntu-new/{ed}.json").read_bytes())
        row.update(expected[ed], grader=f"docker.io/library/autograde-kit-python-312-{media.GRADER[:16]}@sha256:{media.GRADER}",
                   tcg=True)
        row.update(changes)
        raw = encode(row)
        payloads.append(raw)
        log.extend([f"START {ed}", f"{sha256(raw).hexdigest()}  {ed}.json"])
    log.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "reboot: Power down"])
    (home / "guest.log").write_bytes(("\r\n".join(log) + "\r\n").encode())
    with report_disk(home, payloads):
        yield home


@pytest.mark.parametrize("editions", [("standard",), ("google",), media.EDITIONS])
def test_checks_both_install_paths_and_never_claims_native(tmp_path, editions):
    with trial(tmp_path, editions) as home:
        result = host.receipts(home)
        assert list(result["trials"]) == list(editions)
        assert result["emulated"] and not result["native_hardware"] and not result["production_approved"]
        for ed, item in result["trials"].items():
            assert item["trial"]["previous_best"] == 100
            with pytest.raises(ValueError):
                fit.linux_install(item["trial"], ed, media.TARGET)


@pytest.mark.parametrize("changes", [
    {"production_approved": True}, {"email": "example.invalid"}, {"tcg": False}, {"target": "ubuntu-arm64"},
    {"release": "R10.49.53"}, {"previous_best": 60}, {"restored": False}, {"grader": media.GRADER},
    {"synthetic": 1}, {"external_google_account_tested": True}, {"elapsed_seconds": float("inf")},
])
def test_rejects_even_with_matching_log_hash(tmp_path, changes):
    with trial(tmp_path, **changes) as home, pytest.raises(ValueError):
        host.receipts(home)


@pytest.mark.parametrize("file,old,new", [
    ("input.json", b'"production_approved": false', b'"production_approved": false,"production_approved": false'),
    ("staged.sha256", b"amd64.zip", b"arm64.zip"), ("guest.log", b"START standard", b"START google"),
    ("guest.log", b"FINISHED", b"FINISHED\nFINISHED"), ("guest.log", b"Power down", b"panic"),
    ("guest.log", b"result 0", b"result 1"), ("guest.log", b"\n0\r", b"\n1\r"),
    ("guest.log", b"deps.zip: OK", b"deps.zip: FAILED"), ("report.raw", b"\0\0\0", b"x\0\0"),
    ("report.raw", b'"clean_stops": 2', b'"clean_stops": 3'),
])
def test_rejects_damage_aborted_guest_and_cross_wired_results(tmp_path, file, old, new):
    with trial(tmp_path) as home:
        path = home / file
        raw = path.read_bytes()
        assert old in raw
        path.write_bytes(raw.replace(old, new, 1))
        with pytest.raises(ValueError):
            host.receipts(path.parent)


def test_never_touches_an_unrelated_image_via_link(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    root.chmod(0o700)
    mark = root / "token"
    other = root / "elsewhere"
    other.write_text("1" * 32)
    mark.symlink_to(other)
    monkeypatch.setattr(host, "Engine", lambda *_: pytest.fail("unexpected engine access"))
    with pytest.raises(ValueError):
        host.cleanup(root)
    assert other.read_text() == "1" * 32


def test_qemu_has_no_host_network_device_or_host_mount():
    from types import SimpleNamespace
    cmd = host.vm_cmd(SimpleNamespace(token="1" * 32), "test")
    assert "--network=none" in cmd and "--security-opt=no-new-privileges" in cmd
    assert not {"--privileged", "--device", "--volume", "-v", "--mount"} & set(cmd)
    code = (host.HERE / "x86_assemble").read_text()
    assert "-nic none" in code and "--bounding-set=-all" in code and "readonly=on" in code
