"""Compare approved test inputs and retained receipts. No installs, signing, browser or VM."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from scripts import build_service_first as kit
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read

order = kit.order
PROOF = order.ROOT / "docs/testing/assets/grade228"


def saved(name):
    return json.loads(_read(PROOF / (name + ".json"), 128 << 10), object_pairs_hook=_unique)


def cleanup():
    def rows(name):
        raw = _read(PROOF / "cleanup" / (name + ".jsonl"), 32 << 10)
        return [json.loads(line, object_pairs_hook=_unique) for line in raw.splitlines()]
    review = saved("cleanup/review")
    for name, digest in review["source_sha256"].items():
        assert name in {"scripts/maintenance/teaching_kit_copies.py", "tests/unit/test_teaching_kit_copies.py"}
        assert sha256(_read(order.ROOT / name, 64 << 10)).hexdigest() == digest
    before = rows("dry-run")
    assert len(before) == review["cases"] == 6 and len({r["copy"] for r in before}) == 6
    assert all(r["status"] == "eligible" and r["copy"] != r["source"] for r in before)
    for name in ("removed", "retired"):
        assert [dict(r, status=name) for r in before] == rows(name)
    assert sum(r["bytes"] for r in before) == review["eligible_bytes"] == 346049705
    return review["eligible_bytes"]


def verify(media):
    release = order.intake.RELEASE
    desk, first = saved("verify"), saved("first")
    assert saved("catalog") == dict(desk, action="catalog")
    assert saved("intake/catalog") == dict(saved("intake/verify"), action="catalog")
    assert desk["manifest_sha256"] == saved("intake/verify")["manifest_sha256"] == order.original.CATALOG
    assert desk["offline_manifest_sha256"] == order.CATALOG
    assert desk["tool_sha256"] == kit.TOOL_PIN and desk["orders_created"] == 0
    assert kit.build(media, media / kit.ZIP, check=True) == saved("kit")
    assert first["passed"] and first["temporary_removed"] and first["changed_receiver_refused"]
    assert first["zip_sha256"] == saved("kit")["zip_sha256"]
    assert first["screen"]["layouts"] == 16 and first["screen"]["external_requests"] == 0
    guides, offline = saved("guide"), saved("offline/profiles")
    assert guides["profiles_sha256"] == order.PROFILES_PIN and guides["layouts"] == 240
    assert guides["external_requests"] == 0 and guides["installer_invocations"] == 0
    target_rows = order.profiles()
    assert guides["guide_sha256"] == {
        k: order.digest(order.guide(v["edition"], v["target"])) for k, v in target_rows.items()}
    assert offline["verified"] == offline["builds"] == 12
    assert offline["temporary_removed"] and len(target_rows) == 6
    issuing = saved("receiving")
    assert issuing["passed"] and not issuing["installed"] and issuing["temporary_removed"]
    assert issuing["checked_on"] == "macos-arm64" and len(issuing["profiles"]) == 4
    assert all(r["signatures"] == 2 and r["prepare_refused"] == "target" and r["duplicate_refused"]
               and r["prepared_files"] == 0 and r["order_unchanged"] for r in issuing["profiles"].values())
    for row in (offline, guides, first, issuing, desk, saved("kit")):
        assert row["release"] == release and not row["production_approved"]
    installed, temp = {}, dict(cache_probes=2 * sum(x["bytes"] for x in target_rows.values()),
                              ubuntu_orders=issuing["total_order_bytes"], mac_trials=0, guided_receipts=0)
    for edition in order.intake.EDITIONS:
        run, wizard = saved(edition), first["editions"][edition]
        pre, build, state = run["receipt"], run["build"], run["installation"]
        profile = target_rows[edition + "-macos-arm64"]
        assert run["passed"] and run["installed"] and run["scratch_removed"] and run["synthetic_signer"]
        assert run["target"] == "macos-arm64" and run["edition"] == edition and run["release"] == release
        assert not any(run[k] for k in ("service_started", "grader_executed", "real_google_checked", "production_approved"))
        assert pre["verified_signatures"] == 2 and pre["sums_sha256"] == profile["sums_sha256"]
        assert pre["tool_sha256"] == kit.TOOL_PIN and pre["manifest_sha256"] == order.original.CATALOG
        assert pre["offline_manifest_sha256"] == order.CATALOG
        assert pre["refused"] == ["target", "delivery", "publisher", "offline_signature", "kit", "guide", "location"]
        assert pre["prepared_files"] == wizard["prepared_files"] == order.cache.lab.PREPARED_COUNTS[edition]
        assert all(wizard[x] for x in ("cancel_clean", "different_edition_refused", "duplicate_refused",
                                       "invalid_pin_refused", "wrong_signer_refused", "order_unchanged"))
        assert not build["network_allowed"] and build["observed"]["python"]["present"] == profile["python"] + 1
        assert build["observed"]["npm"]["present"] == 66 and build["prepared_unchanged"]
        assert state["status"] == state["inspection"] == "installed" and state["repeat_unchanged"]
        assert state["convert_to_restore_refused"] and state["invalid_profile_refused"] and state["install_cache_removed"]
        installed[edition] = dict(prepared=pre["prepared_files"], install=state["status"], identical_retry=True)
        temp["mac_trials"] += run["scratch_bytes"]
        temp["guided_receipts"] += wizard["scratch_bytes"]
    tests = saved("regression")
    assert tests["passed"] and tests["skipped"] == 0 and tests["scratch_removed"] and tests["tests"] >= 208
    return dict(release=release, passed=True, mac=installed, ubuntu_validated_orders=4, ubuntu_installed=0,
                school_shipments=0, temporary_bytes=temp, selected_temporary_bytes=sum(temp.values()),
                older_copies_removed=6, older_copy_bytes=cleanup(), tests=tests["tests"],
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    options = cli.parse_args()
    if not __debug__:
        cli.error("Assertions required.")
    print(json.dumps(verify(options.media), indent=2, sort_keys=True))
