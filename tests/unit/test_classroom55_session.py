"""The new seat, install and receiver surfaces remain on the same reviewed release."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
from zipfile import ZipFile

import pytest

from scripts import build_classroom55 as kits
from scripts import build_classroom55_receipt as receipt
from scripts.check_portal_classroom import image_for
from scripts.classroom55 import BUILD_RELEASES, RELEASES, guide, pages, selector, verify

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"
ED = ("standard", "google")


@pytest.mark.parametrize("number", RELEASES)
def test_one_release_per_installer_and_receiver(number):
    chosen = kits.selected(number)
    version = f"R10.49.{number}"
    assert chosen.release.VERSION == version
    original = receipt.manifests(number)
    browser = receipt.screen(original, number)
    cli = receipt.terminal(original, number)
    assert f".{number - 1} 수업 갱신".encode() in browser
    assert b"1.55rem" in browser
    assert f"Autograde-Portal-Update-{version}.zip".encode() in browser
    with ZipFile(BytesIO(cli)) as z:
        code = z.read("receiver.py")
        assert f'.{number - 1}에서 .{number}로 갱신'.encode() in code
        for raw in original.values():
            assert sha256(raw).hexdigest().encode() in code
    for other in RELEASES:
        if other != number:
            with pytest.raises(ValueError):
                receipt.screen(receipt.manifests(other), number)


@pytest.mark.parametrize("number", [57.0, True, "57", max(BUILD_RELEASES) + 1, 0, None])
def test_invalid_versions_do_not_read_any_media(tmp_path, number):
    with pytest.raises(ValueError):
        verify.verify(tmp_path, number)
    with pytest.raises(ValueError):
        kits.selected(number)
    with pytest.raises(ValueError):
        selector.render({}, number=number)


@pytest.mark.parametrize("number", [57.0, True, "57", max(receipt.INDEXES) + 1, 0, None])
def test_invalid_receipt_versions_do_not_read_any_media(number):
    # The receipt verifier also supports .61, independently of the kit builder.
    with pytest.raises(ValueError):
        receipt.pins(number)


def test_receipt_accepts_the_separately_issued_61_classroom():
    assert receipt.pins(61)["classroom"] == receipt.CLASS_MANIFESTS[61]


@pytest.mark.parametrize("edition", ED)
def test_invitation_and_personal_sign_out_survive_handout_adaptation(edition):
    page = (ROOT / "docs/guide/first-class-57.html").read_bytes()
    handout = pages.first_class(page, edition, number=57).decode()
    assert "계정·포털 → 로그아웃" in handout
    assert ("<option value=\"google\">Google 계정" in handout) == (edition == "google")
    assert "course_key=" in handout and "unsafe-inline" not in handout
    with pytest.raises(ValueError):
        pages.first_class(page, edition, number=56)
    for target in guide.TARGETS:
        image = image_for(target.split("-")[-1])
        current = guide.render(target, edition, image, number=57).decode()
        assert "R10.49.56 서버" in current
        for text in ["계정·포털 → 로그아웃", "계속 사용", "30분", "이전 성적"]:
            assert text in current
        prior = guide.render(target, edition, image, number=56)
        assert b"R10.49.57" not in prior and "계속 사용".encode() not in prior


def _transfers(folder, number=57):
    packages = verify._record(ASSETS / f"classroom{number}/components.json")["packages"]
    pins = {name: row["zip_sha256"] for name, row in packages.items()}
    pins.update(kits.selected(number).release.DELIVERIES)
    result = verify._transfers(folder, f"R10.49.{number}", pins, verify._record(ASSETS / f"receipt{number}/check.json"))
    assert result["chrome"] == result["mac"] == 13
    assert result["ubuntu_arm64"] == result["ubuntu_amd64"] == 5
    assert not result["publisher_verified"]


@pytest.mark.parametrize("number", verify.RECEIVERS)
def test_local_release_transfer_records(number):
    _transfers(ASSETS / f"receipt{number}", number)
    with pytest.raises(ValueError):
        _transfers(ASSETS / ("receipt58" if number == 57 else "receipt57"), number)


@pytest.mark.parametrize("name,field,value", [
    ("mac", "passed", 1),
    ("mac", "verified_copies", 12),
    ("browser/summary", "publisher_verified", True),
    ("browser/summary", "verifier_sha256", "0" * 64),
    ("browser/summary", "archives_verified", []),
    ("ubuntu-arm64", "architecture", "amd64"),
    ("ubuntu-arm64", "intake_network", True),
    ("ubuntu-amd64", "cases", {}),
    ("ubuntu-amd64", "host_mounts", 0),
])
def test_missing_cross_release_or_overstated_receipts_are_rejected(tmp_path, name, field, value):
    work = tmp_path.resolve() / "review"
    shutil.copytree(ASSETS / "receipt57", work, ignore=shutil.ignore_patterns("*.png"))
    path = work / f"{name}.json"
    record = verify._record(path)
    record[field] = value
    path.write_text(json.dumps(record), encoding="ascii")
    with pytest.raises(ValueError):
        _transfers(work)


@pytest.mark.parametrize("edition", ED)
@pytest.mark.parametrize("number", verify.RECEIVERS)
def test_release_selector_always_offers_paired_update_and_intake(edition, number):
    reviewed = verify._record(ASSETS / f"classroom{number}/checked.json")
    records = reviewed["files"]
    page = selector.render(records, number=number).decode()
    assert f"R10.49.{number - 1}에서 같은 설치판" in page and "두 설치판 공통" in page
    assert "계정·포털 → 로그아웃" in page
    if number >= 58:
        assert "최신 점수와 이전 최고점" in page and "서버·실습실 운영" in page
        for target in guide.TARGETS:
            image = image_for(target.split("-")[-1])
            instructions = guide.render(target, edition, image, number=number).decode()
            assert "15초마다" in instructions and "내 수업" in instructions and "계정·포털 → 로그아웃" in instructions
            if number >= 59:
                assert "공개 대기 안내" in page
                assert "이번 제출과 이전 최고점" in instructions and "동시 채점 한도" in instructions
    old = verify._record(ASSETS / f"classroom{number-1}/checked.json")
    previous = next(k for k in old["files"] if f"-{edition}-" in k)
    with pytest.raises(ValueError):
        selector.render({**records, previous: old["files"][previous]}, number=number)


@pytest.mark.parametrize("number", verify.RECEIVERS)
def test_receiver_check_requires_a_separate_zip_fingerprint(number):
    receipt_info = verify._record(ASSETS / f"receipt{number}/check.json")
    assert receipt_info["files"][f"Autograde-Receipt-R10.49.{number}.zip"] == verify.RECEIVERS[number]
    assert kits.digest((ASSETS / f"classroom{number}/media.sha256").read_bytes()) == receipt.INDEXES[number]
    assert not receipt_info["signed"] and not receipt_info["production_approved"]


@pytest.mark.parametrize("number,fault", [
    (number, fault) for number in verify.RECEIVERS for fault in (
        None, "seat-reused", "missed-probe", "cleanup-report", "rollback", "false-logout",
        "false-authorization", "mixed-editions", "temporary-folder", "missing-control",
    )
] + [(version, fault) for version in (58, 59) for fault in (
    "stopped-refresh", "wrong-menu", "staff-can-read", "score-mismatch"
)] + [(59, fault) for fault in ("grouped_controls", "score_refresh", "flow_status")])
def test_release_checks_guard_reports_against_executed_components(tmp_path, number, fault):
    packages = verify._record(ASSETS / f"classroom{number}/components.json")["packages"]
    site = verify._record(ASSETS / f"site{number}/rebuild.json")
    seat_pin = site["files"][f"Autograde-Seats-R10.49.{number}.pyz"]["sha256"]
    folder = verify.mac_reference_folder(number)
    # Copy only redacted public records. No databases, cookies or real identifiers.
    root = tmp_path.resolve()
    (root / f"{folder}/mac-install").mkdir(parents=True)
    (root / f"classroom{number}").mkdir()
    for edition in ED:
        for relative in (f"{folder}/mac-install/{edition}.json", f"classroom{number}/mac-{edition}.json",
                         f"classroom{number}/cleanup-{edition}.json"):
            shutil.copyfile(ASSETS / relative, root / relative)
    report = verify._record(ASSETS / f"site{number}/comparison.json")
    path = root / f"classroom{number}/mac-standard.json"
    cleanup_path = root / f"classroom{number}/cleanup-standard.json"
    original = verify._record(path)
    cleanup = verify._record(cleanup_path)
    run = report["trials"]["standard"]
    if fault == "missed-probe":
        original["seat_checks"][0]["checks"].pop("ide_api")
    elif fault == "seat-reused":
        original["seat_checks"][1]["receipt_sha256"] = original["seat_checks"][0]["receipt_sha256"]
    elif fault == "rollback":
        original["previous_best"] = 60
    elif fault == "false-logout":
        original["faculty_seat"]["browser"]["logout_from_html"] = False
    elif fault == "false-authorization":
        original["production_approved"] = True
    elif fault == "mixed-editions":
        original["edition"] = "google"
    elif fault == "missing-control":
        original["faculty_seat"]["browser"].pop("history_after_logout")
    elif fault == "stopped-refresh":
        original["operations_board"]["browser"]["scheduled_refresh"] = False
    elif fault == "wrong-menu":
        original["operations_board"]["browser"]["same_student_menu"] = False
    elif fault == "staff-can-read":
        original["operations_board"]["teacher"] = 200
    elif fault == "score-mismatch":
        original["operations_board"]["student_scores"] = [100, 60]
    elif fault in ("grouped_controls", "score_refresh", "flow_status"):
        original["operations_board"]["browser"][fault] = False
    if fault:
        # Refresh cross-record references to test semantic checks, not a stale outer hash.
        raw = json.dumps(original, sort_keys=True).encode("ascii")
        run["summary_sha256"] = sha256(raw).hexdigest()
        run["seat_checks"] = original["seat_checks"]
        if fault != "cleanup-report":
            cleanup["summary_sha256"] = run["summary_sha256"]
        if fault == "temporary-folder":
            cleanup["temporary_installation_removed"] = False
        cleanup_path.write_text(json.dumps(cleanup), encoding="ascii")
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            verify._installations(root, number, packages, report, seat_pin)
    else:
        assert verify._installations(root, number, packages, report, seat_pin) == {
            ed: report["trials"][ed]["summary_sha256"] for ed in ED
        }


@pytest.mark.parametrize("number", verify.RECEIVERS)
@pytest.mark.parametrize("changed", ["START.html", "seats/START.html", "seats/Autograde-Seats-R10.49.{number}.pyz"])
def test_reported_guide_is_the_same_file_offered_to_each_operator(changed, number):
    report = verify._record(ASSETS / f"classroom{number}/components.json")
    seat = verify._record(ASSETS / f"site{number}/rebuild.json")
    pin = seat["files"][f"Autograde-Seats-R10.49.{number}.pyz"]["sha256"]
    assert verify._guides(ASSETS, number, report, seat) == pin
    package = next(iter(report["packages"].values()))
    package["files"][changed.format(number=number)] = "e" * 64
    with pytest.raises(ValueError):
        verify._guides(ASSETS, number, report, seat)


@pytest.mark.parametrize("client", ["mac", "linux"])
@pytest.mark.parametrize("fault", ["wrong-tool", "missing-layout", "wrong-portal", "cookie-replay", "physical"])
def test_seat_address_and_session_checks_are_bound_to_the_received_tool(tmp_path, client, fault):
    folder = ASSETS / "site59"
    pin = verify._record(folder / "rebuild.json")["files"]["Autograde-Seats-R10.49.59.pyz"]["sha256"]
    for source in ("client-mac.json", "client-linux.json"):
        shutil.copyfile(folder / source, tmp_path / source)
    verify._seat_clients(tmp_path, "R10.49.59", pin)
    path = tmp_path / f"client-{client}.json"
    data = verify._record(path)
    if fault == "wrong-tool":
        data["sha256"] = "a" * 64
    elif fault == "missing-layout":
        data["exercises"].pop()
    elif fault == "wrong-portal":
        data["exercises"][1]["ports"] = [20000, 20010]
    elif fault == "cookie-replay":
        data["exercises"][0]["no_cookie_replay"] = False
    elif fault == "physical":
        data["physical_seats"] = True
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        verify._seat_clients(tmp_path, "R10.49.59", pin)


def test_missing_source_names_the_step_without_exposing_sensitive_input(tmp_path):
    private = tmp_path.resolve() / "private-course"
    before = set(tmp_path.iterdir())
    with pytest.raises(verify.ReviewError, match="서버 설치와 갱신") as err:
        verify.verify(private, 57)
    assert str(tmp_path) not in str(err.value) and private.name not in str(err.value)
    assert before == set(tmp_path.iterdir())
