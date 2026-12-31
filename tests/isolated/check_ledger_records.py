"""Check retained ledger evidence and school archive without a database, issued order or reinstallation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.qa_files import _read, _cli_path
from scripts.school_ledger import bundle

ASSETS = ROOT / "docs/testing/assets/grade204"


def check(media):
    bundle.kit.offline.intake.environment()
    data = json.loads(_read(ASSETS / "flow.json", 32 << 10))
    tests = json.loads(_read(ASSETS / "tests.json", 8192))
    assert data["archive"] == bundle.build(media, media / bundle.ZIP, check=True)
    assert all(data[key] is True for key in (
        "ok", "negative_no_output", "test_key_removed", "temporary_removed", "restoration_matched"))
    assert all(data[key] is False for key in bundle.kit.receipt.FLAGS)
    assert data["target"] == "macos-arm64" and data["edition"] == "standard"
    assert data["synthetic_orders"] == 4 and data["institution_orders"] == 0 and data["audit_events"] == 11
    assert data["verified_signatures"] == 4 and data["classroom_files"] == 520 and data["prepared_server_files"] == 503
    assert data["steps"] == (
        "init draft draft/duplicate activate/support activate release request request/path request respond confirm "
        "check prepare/status_mismatch prepare/path prepare/status_signature prepare draft activate/support confirm "
        "activate confirm/outdated release/transition respond confirm prepare/replaced request cancel respond confirm "
        "prepare/cancelled release/transition draft adopt activate release backup restore/backup restore show show report"
    ).split()
    assert tests["passed"] == 156 and tests["skipped"] == 0 and tests["temporary_removed"]
    assert set(tests["tests"]) == {"tests/unit/test_school_" + name + ".py" for name in (
        "ledger_store", "ledger_cli", "ledger_status", "ledger_gate", "dispatch", "receiver_archive")}
    for name, pin in tests["tests"].items():
        assert sha256(_read(ROOT / name, 128 << 10)).hexdigest() == pin
    ui = data["browser"]
    assert ui["passed"] and ui["offline"] and ui["client_storage_empty"] and not ui["production_approved"]
    assert ui["external_requests"] == ui["browser_errors"] == 0 and ui["layouts"] == 16
    assert ui["widths"] == [320, 390, 768, 1280] and ui["themes"] == ["light", "dark"]
    assert sha256(_read(ASSETS / "ledger.png", 1 << 20)).hexdigest() == ui["screenshot_sha256"]
    return dict(ok=True, prior_tests=tests["passed"], steps=len(data["steps"]), layouts=ui["layouts"],
                current_zip_sha256=data["archive"]["zip_sha256"], orders_created=0, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    print(json.dumps(check(parser.parse_args().media), sort_keys=True))
