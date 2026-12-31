"""Check archived diagnostics without launching a service, making requests or unpacking a release."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_portal_health as kit
from scripts.portal_update.operations_history_release import INSTALLERS
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade193"


def digest(data):
    return sha256(data).hexdigest()


def get(name):
    return json.loads(_read(PROOF / (name + ".json"), 65536))


def verify(media):
    current, previous = kit.current.VERSION, kit.previous.VERSION
    release = get("package")
    assert release["releases"] == [current, previous] and release["verified"]
    assert release == kit.build(media / kit.FOLDER, check=True)
    health, trial, chrome, linux = map(get, ["live", "kit", "browser", "linux"])
    assert not any(report["production_approved"] for report in (health, trial, chrome, linux, release))
    assert all(report["passed"] and report["temporary_removed"] for report in (health, trial, chrome))
    pins = release["entries"]
    assert health["engine_sha256"] == digest(_read(kit.ASSETS / "engine.py", 32 << 10))
    assert trial["cli_sha256"] == linux["cli_sha256"] == pins[kit.COMMAND]
    assert chrome["page_sha256"] == pins["START.html"]
    assert trial["sample_sha256"] == chrome["sample_sha256"] == digest(_read(PROOF / "sample.json", 4096))
    good = dict(health="ok", instructor="ok", student="ok")
    sample = get("sample")
    assert sample["release"] == current and sample["edition"] == "standard" and sample["ok"]
    assert sample["code"] == "ok" and sample["rounds"] == dict.fromkeys(("after", "before", "https"), good)
    assert health["loopback_only"] and health["internal_before_after_ok"] and health["restored_assets_checked"] == 16
    expected = {"healthy": good, "repaired": good, "student_redirect": dict(good, student="http_302")}
    for kind in ("js", "css"):
        for case, suffix in (("stale", "_mismatch"), ("missing", "_http_404")):
            expected[kind + "_" + case] = dict(good, instructor=kind + suffix, student=kind + suffix)
    assert health["cases"] == expected
    assert trial["checked_installer_zips"] == 4 and trial["synthetic_installation"] and not trial["physical_ubuntu"]
    assert all(trial[key] for key in ("repaired", "untrusted_ca_rejected", "student_redirect_detected", "stale_css_detected"))
    assert chrome["layouts"] == 96 and chrome["external_requests"] == 0 and chrome["client_storage_empty"]
    assert chrome["keyboard"] and chrome["role_checks"] and chrome["offline"]
    assert linux["expectations_met"] and not linux["physical_server"] and not linux["live_installation"]
    assert not linux["network"] and not linux["host_mounts"] and not linux["full_cli_both_architectures"]
    assert all(row["removed"] and row["nonroot"] for row in linux["targets"].values())
    amd = linux["targets"]["amd64"]
    assert amd["cli_help"] and len(amd["refused"]) == 4 and not amd["missing_stdlib"]
    arm = linux["targets"]["arm64"]
    assert not arm["cli_help"] and arm["prerequisite_warning"] and arm["missing_stdlib"]
    tests = get("tests")
    assert tests["passed"] == 204 and tests["skipped"] == 0 and tests["temporary_removed"]
    for name, pin in tests["tests"].items():
        assert Path(name).parent == Path("tests/unit") and digest(_read(ROOT / name, 256 << 10)) == pin
    for version in (current, previous):
        folder = media / ("Autograde-Portal-Review-" + version) / "candidate"
        assert health["release_manifests"][version] == digest(_read(folder / "source/inputs.json", 2 << 20))
        for edition in ("standard", "google"):
            installer = folder / "portal" / ("Autograde-Portal-" + edition + ".zip")
            assert digest(_read(installer, 16 << 20)) == INSTALLERS[edition, 2 if version == current else 1]
            assert trial["unchanged_files"][version + "-" + edition] > 0
    retired = get("retired")
    assert len(retired["copies"]) == retired["files"] == 27
    assert sum(item["bytes"] for item in retired["copies"]) == retired["logical_bytes"] == 198270334
    for item in retired["copies"]:
        relative = Path(item["retained"])
        evidence = Path(item["evidence"])
        assert not relative.is_absolute() and ".." not in relative.parts
        assert evidence.is_relative_to("docs/testing/assets") and ".." not in evidence.parts
        assert digest(_read(ROOT / evidence, 1 << 20)) == item["evidence_sha256"]
        body = _read(media / relative, 24 << 20)
        assert digest(body) == item["retained_sha256"]
        if item["entry"]:
            with ZipFile(BytesIO(body)) as archive:
                entry = item["entry"]
                assert archive.namelist().count(entry) == 1 and archive.getinfo(entry).file_size <= 16 << 20
                body = archive.read(entry)
        assert len(body) == item["bytes"] and digest(body) == item["sha256"]
    assert get("intermediate")["final_zip"] == release["zip_sha256"]
    return dict(records_verified=True, installer_profiles=4, offline_layouts=chrome["layouts"],
                retained_copies=retired["files"], production_approved=False, live_server_checked=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode:
        parser.error("Use python3.12 -ISB")
    print(json.dumps(verify(args.media), sort_keys=True))
