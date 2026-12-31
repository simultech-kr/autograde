"""Exercise .62 guest transport from fixtures. Do not boot a VM or run student code."""
from base64 import b64encode
from gzip import compress
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Station trials use POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import station62 as guest
    from scripts.station_one_entry import Stop
finally:
    sys.path[:] = original

TOOL_PIN = sha256(b"example station").hexdigest()
ASSETS = ROOT / "docs/testing/assets"


def reviewed_spec():
    version = guest.fresh.build.release
    capacity = dict(wheel=version.WHEEL, setup=version.SETUP_PIN, kits={})
    spec = dict(release=version.VERSION, cpu="arm64", servers={}, receipts={}, capacity=capacity)
    for edition in ("standard", "google"):
        row = guest.fresh.package(edition)
        spec["servers"][row["name"]] = dict(edition=edition, sha256=row["sha256"])
        expected = guest.fresh.expected(edition)
        del expected["elapsed_seconds"], expected["classroom"]["grader_checks"]
        capacity["kits"][edition] = expected["kit_sha256"]
        spec["receipts"][edition] = sha256(
            (json.dumps(expected, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()).hexdigest()
    return spec


def fixture():
    version = guest.fresh.build.release
    spec = reviewed_spec()
    data = {}
    for edition in ("standard", "google"):
        trial = json.loads((ASSETS / "fresh79-arm" / (edition + ".json")).read_bytes())
        del trial["classroom"]["grader_checks"]
        row = guest.fresh.package(edition)
        assert row["sha256"] == trial["classroom"]["sha256"]
        # Preserve the shape and timings of an old lab run solely as a unit
        # fixture, never as evidence of a new installation.
        name = edition + "-load"
        wave = json.loads((ASSETS / "ubuntu-field72" / name / "receipt.json").read_bytes())
        wave.update(release=version.VERSION, client_wheel_sha256=version.WHEEL, setup_sha256=version.SETUP_PIN,
                    server_sha256=row["sha256"], compact_sha256=trial["kit_sha256"])
        if edition == "google":
            for part in wave["waves"].values():
                part["timeline"] = [sample for sample in part["timeline"] for _ in range(4)]
        data[edition] = guest.field.outputs(trial, spec, TOOL_PIN)
        data[name] = guest.field.outputs(wave, spec, TOOL_PIN)
    return spec, data


def disk(home, fault=None):
    spec, data = fixture()
    pins = {guest.TOOL: TOOL_PIN, **{k: v["sha256"] for k, v in spec["servers"].items()},
            "fast_update_trial": guest.DRIVER}
    listing = guest.run.sums(pins)
    lines = ["Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"',
             *(k + ": OK" for k in pins), "v26.15.1", "Python 3.12.3", "linux/arm64", "OFFLINE arm64"]
    slots = []

    def transfer(name, blob, *, digest_only=False):
        lines.append(f"{sha256(blob).hexdigest()}  {name}")
        if not digest_only:
            assert 0 < len(blob) < 128 << 10
            slots.append(blob)

    def reply(edition, test, code, ok=True):
        body = dict(cpu="arm64", code=code, ok=ok, release="R10.49.62", edition=edition if ok else None,
                    message=guest.field.HINTS[code], signed=False, production_approved=False,
                    external_google_account_tested=False, physical_hardware_verified=False)
        if test == "passed" and fault == "claim":
            body["physical_hardware_verified"] = True
        lines.append(json.dumps(body, ensure_ascii=False))
        transfer(f"{edition}-{test}.json", (lines[-1] + "\n").encode())

    for edition in ("standard", "google"):
        lines.append("START " + edition)
        reply(edition, "verified", "verified")
        if edition == "standard":
            reply(edition, "check", "needs_grader", False)
        else:
            reply(edition, "check", "ready")
        lines.append("PREFLIGHT " + edition)
        reply(edition, "passed", "passed")
        for k in ("receipt.json", "verified.json", "RESULT.html", "summary.json"):
            transfer(edition + "/" + k, data[edition][k])
        reply(edition, "recheck", "rechecked")
        reply(edition, "reuse", "output", False)
        reply(edition, "altered", "receipt", False)
        lines.append("CLEAN " + edition)
    for edition, n in (("standard", 20), ("google", 40)):
        folder = edition + "-load"
        lines.append(f"CAPACITY {edition} {n}")
        reply(edition, "capacity", "capacity_passed")
        reply(edition, "load-check", "rechecked")
        receipt = data[folder]["receipt.json"]
        if fault == "oversized":
            receipt = b"x" * (guest.REPORT_LIMIT + 1)
        transfer(folder + ".json.gz.b64", b"?" if fault == "encoding" else b64encode(compress(receipt, mtime=0)))
        transfer(folder + "/receipt.json", receipt, digest_only=True)
        transfer(folder + "/RESULT.html", data[folder]["RESULT.html"] + (b"x" if fault == "page" else b""))
        transfer(folder + "/summary.json", data[folder]["summary.json"])
        transfer(folder + "/verified.json", data[folder]["verified.json"], digest_only=True)
        lines.append("CLEAN " + folder)
    lines.extend(("FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"))
    assert len(slots) == 30
    with (home / "report.raw").open("xb") as stream:
        stream.write(b"1800000000")
        stream.truncate(4 << 20)
        for index, payload in enumerate(slots, 1):
            stream.seek(index * (128 << 10))
            stream.write(payload)
    (home / "staged.sha256").write_bytes(listing)
    (home / "guest.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return home, spec, TOOL_PIN, listing


def test_guest_only_gets_the_new_installer_and_checker():
    body = (guest.HERE / "station62.sh").read_bytes()
    assert sha256(body).hexdigest() == guest.DRIVER
    assert guest.TOOL.encode() in body
    assert b"Autograde-Classroom-R10.49.62" in body
    assert b"Autograde-Server-" not in body and b".61-" not in body
    subprocess.run(["bash", "-n"], input=body, check=True)


@pytest.mark.skipif("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ, reason="Use issued classroom media")
def test_station_rematerializes_both_pinned_classrooms_and_rejects_modified_tool(tmp_path):
    from scripts import build_station62 as builder

    media, folder = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(), tmp_path.resolve()
    tool = folder / guest.TOOL
    original, raw, _ = builder.kit(media, "arm64")
    tool.write_bytes(raw)
    spec, pin, listing = guest.stage(media, folder)
    assert spec == original and pin == guest.TOOL_PIN
    pins = {name: sha for sha, name in (line.split("  ") for line in listing.decode().splitlines())}
    assert pins == {
        guest.TOOL: guest.TOOL_PIN, "fast_update_trial": guest.DRIVER,
        **{guest.fresh.package(k)["name"]: guest.fresh.package(k)["sha256"] for k in ("standard", "google")},
    }
    tool.write_bytes(raw[:-1])
    with pytest.raises(ValueError):
        guest.stage(media, folder)
    assert tool.read_bytes() == raw[:-1]


def test_four_reports_roundtrip_even_if_the_timeline_exceeds_a_transfer_slot(tmp_path):
    home = tmp_path.resolve()
    args = disk(home)
    before = guest.verify(*args, publish=True)
    assert before == guest.verify(*args)
    assert (home / "google-load/receipt.json").stat().st_size > 128 << 10
    assert before["virtual_machine"] and not before["production_approved"]
    assert not before["physical_hardware_verified"] and not before["external_google_account_tested"]
    for folder in ("standard", "google", "standard-load", "google-load"):
        path = home / folder / "RESULT.html"
        raw = path.read_bytes()
        path.write_bytes(raw + b"X")
        with pytest.raises(Stop, match="receipt"):
            guest.verify(*args)
        assert path.read_bytes() == raw + b"X"
        path.write_bytes(raw)


@pytest.mark.parametrize("fault", ("claim", "page", "oversized", "encoding"))
def test_reject_bad_reports_before_publication(tmp_path, fault):
    home = tmp_path.resolve()
    args = disk(home, fault)
    with pytest.raises(ValueError):
        guest.verify(*args, publish=True)
    assert not (home / "standard").exists()


@pytest.mark.parametrize("old,new", [
    ("linux/arm64", "linux/amd64"), ("START google", "START standard"),
    ("CLEAN google-load", "CLEAN google"), ("CAPACITY standard 20", "CAPACITY standard 40"),
    ("VZ OK", "HALT"), ("\n0\n", "\n1\n"), ("  standard-load/verified.json", "  missing"),
    ('"code": "passed"', '"code": "verified"'),
    ("CLEAN google", '{"code":"failed"}\nCLEAN google'),
])
def test_verify_rejects_incomplete_guest_or_counterfeit_status(tmp_path, old, new):
    home = tmp_path.resolve()
    args = disk(home)
    path = home / "guest.log"
    log = path.read_text()
    assert old in log
    changed = log.replace(old, new)
    path.write_text(changed)
    with pytest.raises(ValueError):
        guest.verify(*args)
    assert path.read_text() == changed and not (home / "standard").exists()


@pytest.mark.parametrize("name", ["input.tar", "root.img", "Image"])
def test_read_only_mode_never_retires_or_regenerates_incomplete_guest(tmp_path, monkeypatch, name):
    home = tmp_path.resolve()
    marker = home / name
    marker.write_bytes(b"own trial")
    monkeypatch.setattr(guest, "stage", lambda *args: pytest.fail("need clean shutdown before rebuilding"))
    with pytest.raises(ValueError, match="Incomplete cleanup"):
        guest.recheck(home, home.parent, home.parent)
    assert list(home.iterdir()) == [marker] and marker.read_bytes() == b"own trial"


@pytest.mark.parametrize("failure", ["changed", "failed", "passed"])
def test_retire_only_owned_clone_after_all_checks(tmp_path, monkeypatch, failure):
    root = tmp_path.resolve()
    base, media, checker, home = (root / p for p in ("base", "originals", "tool", "guest"))
    for p in (base, media, checker):
        p.mkdir(mode=0o700)
    (base / "root.img").write_bytes(b"keep")
    stages, checks = [], []

    def stage(source, tool, folder=None):
        assert source == media and tool == checker
        if folder:
            folder.mkdir(mode=0o700)
            (folder / "input.tar").write_bytes(b"archive")
        stages.append(folder)
        return {}, "pin" if folder or failure != "changed" else "edited", b"listing"

    def boot(original, target, on_staged):
        assert original == base and target == home
        for name in guest.run.ASSETS:
            (home / name).write_bytes(b"guest")
        on_staged()
        (home / "report.raw").write_bytes(b"results")

    def verify(folder, *args, publish=False):
        checks.append(publish)
        assert folder == home and (home / "input.tar").exists()
        if failure == "failed":
            raise ValueError("not verified")
        return {"passed": True}

    monkeypatch.setattr(guest, "stage", stage)
    monkeypatch.setattr(guest.run, "boot_arm", boot)
    monkeypatch.setattr(guest, "verify", verify)
    if failure == "passed":
        result, count = guest.run_guest(home, media, checker, base)
        assert result["passed"] and count == 7 + 5 * len(guest.run.ASSETS)
        assert checks == [True, False] and stages == [home, None]
        assert not (home / "input.tar").exists() and not (home / "root.img").exists()
    else:
        with pytest.raises(ValueError):
            guest.run_guest(home, media, checker, base)
        assert (home / "input.tar").exists() and (home / "root.img").exists()
    assert (base / "root.img").read_bytes() == b"keep" and (home / "report.raw").read_bytes() == b"results"


def test_saved_arm64_results_match_the_installer_and_original_report_checks():
    base = ASSETS / "station80-arm"
    spec = reviewed_spec()
    pins = {guest.TOOL: guest.TOOL_PIN, **{k: v["sha256"] for k, v in spec["servers"].items()},
            "fast_update_trial": guest.DRIVER}
    summary = json.loads((base / "arm64.json").read_bytes())
    assert summary["inputs_sha256"] == sha256(guest.run.sums(pins)).hexdigest()
    assert (base / "staged.sha256").read_bytes() == guest.run.sums(pins)
    assert summary["program_sha256"] == guest.TOOL_PIN and summary["passed"] and summary["synthetic"]
    assert summary["virtual_machine"] and not summary["physical_hardware_verified"]
    assert not summary["production_approved"] and not summary["external_google_account_tested"]
    browser = json.loads((base / "layout.json").read_bytes())
    assert browser["passed"] and browser["offline"] and not browser["scripts"]
    assert set(summary["receipts"]) == set(browser["reports"]) == {"standard", "google", "standard-load", "google-load"}
    for folder, pin in summary["receipts"].items():
        path = base / folder
        edition = folder.removesuffix("-load")
        assert guest.field.recheck(path, spec, guest.TOOL_PIN) == edition
        raw = (path / "receipt.json").read_bytes()
        assert sha256(raw).hexdigest() == pin
        data = json.loads(raw)
        if folder.endswith("-load"):
            n = {"standard": 20, "google": 40}[edition]
            assert data["students"] == data["restore"]["verified_latest"] == data["metrics"]["previous_verified"] == n
            assert data["metrics"]["portal_results"] == data["metrics"]["submissions"] == 2 * n
        else:
            expected = guest.fresh.expected(edition)
            del expected["classroom"]["grader_checks"]
            guest.fresh.gate.base._exact(data, expected, folder)
        view = browser["reports"][folder]
        assert view["page_sha256"] == sha256((path / "RESULT.html").read_bytes()).hexdigest()
        assert view["a4_pages"] == 1 and view["content_requests"] == view["horizontal_overflows"] == 0
        assert view["checks"] == len(browser["widths"]) * len(browser["themes"]) >= 28
        assert min(view["minimum_text_contrast_ratio"].values()) >= 4.5
