"""Match R2 field tools and evidence without a server, accounts, keys or network."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT)]
from scripts import build_inspection_desk as kit
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade201"


def data(name):
    return json.loads(_read(PROOF / (name + ".json"), 128 << 10))


def check(media, browser=False):
    if not __debug__:
        raise RuntimeError("검사 시 최적화 옵션을 해제하세요.")
    folder = media / kit.FOLDER
    desk = kit.build(media, folder, check=True)
    mac, screen, tests, bridge = map(data, ("mac", "browser", "tests", "bridge"))
    assert desk == data("desk") and desk["revision"] == 2
    assert desk["verified"] and not desk["orders_created"] and not desk["previous_desk_changed"]
    assert not any(row["production_approved"] for row in (desk, mac, screen, tests, bridge))
    assert mac["release"] == screen["release"] == desk["release"] == "3405e7cc80d5"
    assert desk["inspector_sha256"] == mac["tool_sha256"] == bridge["tool_sha256"]
    assert mac["real_packages"] and mac["loopback_only"] and mac["simulated_installation_state"]
    assert mac["anonymous_api_fixture"] and not mac["real_authentication"]
    assert mac["web_builds"] == 1 and mac["platform"] == "macos-arm64" and mac["passed"]
    assert all(row["temporary_removed"] for row in (mac, tests, bridge))
    original = json.loads(_read(PROOF.parent / "grade194/mac.json", 128 << 10))
    assert original["cli_sha256"] == desk["inputs"]["pack"] and original["cyclonedx"]["ok"]
    assert set(mac["editions"]) == {"google", "standard"}
    for edition, row in mac["editions"].items():
        assert row["local"] and row["wrong_edition_refused"]
        assert row["cdx_sha256"] == original["cyclonedx"]["document_sha256"][edition + ".cdx.json"]
        assert row["package_difference_tested"] is (edition == "standard")
        assert row["live"] == (["healthy"] if edition == "google" else
                               ["healthy", "css_missing", "api_route", "repaired"])

    assert screen["passed"] and screen["synthetic"] and screen["offline"] and not screen["external_requests"]
    assert all(screen[k] for k in ("ticket_refresh", "scope_reset", "edition_reset", "client_storage_empty"))
    assert screen["profiles"] == screen["print_checks"] == screen["file_imports"] == 4
    assert screen["layouts"] == 280 and screen["rejections"] == 44
    assert screen["package_failures"] == 4 and screen["live_failures"] == 8
    assert screen["screenshot_sha256"] == sha256(_read(PROOF / "review.png", 1 << 20)).hexdigest()
    assert bridge["saved_failures"] == bridge["old_results_refused"] == 2
    assert tests["passed"] == 243 and tests["skipped"] == 0
    assert set(tests["tests"]) == {f"tests/unit/test_{name}.py" for name in (
        "inspection_cli", "inspection_desk", "inspection_routes", "portal_health_engine", "history_site", "installed_pack")}
    for file, expected in tests["tests"].items():
        assert sha256(_read(ROOT / file, 1 << 20)).hexdigest() == expected
    if browser:
        from check_inspection_browser import check as exercise, check_saved_result
        actual = json.loads(json.dumps(exercise(folder)))
        assert {k: v for k, v in actual.items() if k not in ("chrome", "screenshot_sha256")} == {
            k: v for k, v in screen.items() if k not in ("chrome", "screenshot_sha256")}
        assert check_saved_result(media, folder) == bridge
    return dict(passed=True, revision=2, release=desk["release"], zip_sha256=desk["zip_sha256"],
                recorded_profiles=screen["profiles"], recorded_tests=tests["passed"],
                ran_browser=browser, ran_servers=False, recorded_mac_only=True, production_approved=False)


def trial(media, *, mac=False):
    """Run a newly built desk privately and retire only the exact files that passed."""
    from tempfile import mkdtemp
    from check_inspection_browser import check as exercise, check_saved_result

    if not __debug__:
        raise RuntimeError("검사 시 최적화 옵션을 해제하세요.")
    stage = Path(mkdtemp(prefix="ag-desk-review-")).resolve(strict=True)
    folder = stage / kit.FOLDER
    archive = folder.with_suffix(".zip")
    try:
        release = kit.build(media, folder)
        assert release == kit.build(media, folder, check=True)
        screen = exercise(folder)
        assert screen["passed"] and screen["layouts"] == 280 and not screen["external_requests"]
        bridge = check_saved_result(media, folder)
        assert bridge["tool_sha256"] == release["inspector_sha256"]
        result = dict(desk=release, screen=screen, bridge=bridge)
        if mac:
            from check_inspection_mac import check as mac_check
            result["mac"] = mac_check(media, folder / "site/Inspect.pyz")
            assert result["mac"]["passed"] and result["mac"]["temporary_removed"]
            assert result["mac"]["tool_sha256"] == release["inspector_sha256"]
        assert set(stage.iterdir()) == {folder, archive}
        assert kit.build(media, folder, check=True) == release
        files = [archive] + [p for p in folder.rglob("*") if p.is_file()]
        assert len(files) == release["tool_files"] + 1
        assert all(not p.is_symlink() and p.stat().st_nlink == 1 for p in files)
        for path in files:
            path.unlink()
        for name in ("intake", "help", "site"):
            (folder / name).rmdir()
        folder.rmdir()
        stage.rmdir()
    except BaseException:
        print("시험 작업 경로 확인", stage, file=sys.stderr)
        raise
    return dict(result, temporary_removed=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--browser", action="store_true")
    modes.add_argument("--trial", action="store_true", help="시험판을 만들어 화면과 명령을 확인하고 성공하면 정리")
    modes.add_argument("--trial-mac", action="store_true", help="시험판에 Mac HTTPS와 패키지 점검도 수행")
    args = cli.parse_args()
    outcome = (trial(args.media, mac=args.trial_mac) if args.trial or args.trial_mac else
               check(args.media, args.browser))
    print(json.dumps(outcome, indent=2, sort_keys=True))
