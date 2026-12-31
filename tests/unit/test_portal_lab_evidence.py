"""Cross-check published .49 acceptance evidence without a school login or a Docker host."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts.assemble_lab_delivery import PINS, UPDATE
from scripts.portal_update import lab_release, next_release

ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets/portal49"


def read(name):
    return json.loads((ASSETS / f"{name}.json").read_bytes())


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("trial", ["ubuntu-run", "ubuntu-up", "mac-up"])
def test_rehearsal_matches_the_issued_release_and_vm_receipt(edition, trial):
    name = f"{trial}-{edition}"
    result = read(name)
    guest = trial.startswith("ubuntu")
    assert result["ok"] and result["synthetic"] and result["docker"]
    assert result["production_approved"] is result["external_google_account_tested"] is False
    assert result["platform"] == ("linux" if guest else "darwin")
    assert result["edition"] == edition
    target = lab_release.ARCHIVES[edition]
    if guest:
        transcript = (ASSETS / f"{trial}.txt").read_text(encoding="utf-8")
        digest = sha256((ASSETS / f"{name}.json").read_bytes()).hexdigest()
        assert f"{digest}  {edition}.json" in transcript
        assert (PINS[UPDATE] if trial == "ubuntu-up" else target) in transcript
        assert "[VM] trial result 0" in transcript
    assert len(result["routes"]) == result["clean_stops"]
    for probe in result["routes"]:
        for address in ("internal", "https"):
            assert len(probe[address]) == 8 and all(probe[address].values())
    if trial == "ubuntu-run":
        assert result["sha256"] == target and result["mfa_login_after_restore"]
        assert result["portal_and_api_history"] == [60, 100, 60]
        assert result["previous_best_after_recovery"] == 100
        return
    assert result["before"] == next_release.ARCHIVES[edition] and result["after"] == target
    assert result["transition"] == lab_release.TRANSITION
    assert result["prior_grades"] == [60, 100]
    assert result["previous_best"] == 100 and result["resubmission"] == 60
    assert result["submission_sources_verified"] == result["post_submission_backup_receipts"] == 3
    assert result["navigation"]["same_course_menu"] and result["navigation"]["catalog_served"]
    assert result["student_private_source_restored"] and result["instructor_semester_csv_preserved"]
    assert result["interruption_recovery"] == result["missing_css_recovery"] == (not guest)


def test_class_sizes_and_score_reads_are_accounted_for_separately():
    for edition, mode, key in (("standard", "web", "WEB_CLASS_METRICS"), ("google", "ide", "CLASS_METRICS")):
        raw = read(f"default-{edition}-{mode}")
        assert raw["sha256"] == lab_release.ARCHIVES[edition]
        data = raw[key]
        assert data["students"] == data["verified_logouts"] == data["previous_verified"] == 40
        assert data["submissions"] == data["portal_results"] == 80
        assert data["improved"] + data["regressed"] == 40
        assert not any(data["retries"].values())
        if mode == "web":
            first = raw["FIRST_DAY_METRICS"]
            assert first["shared_ip"] and first["signup"] == first["activation"] == 40
            assert first["student_429_retries"] == 0
            polls = raw["RESULT_POLL_METRICS"]
            assert polls["states"]["published"] == data["portal_results"]
            assert sum(polls["states"].values()) == polls["requests"]


def test_equal_roles_keep_menu_order_and_alignment_across_all_reviewed_widths():
    screens = read("geometry")
    assert len(screens) == 9
    for width in ("1920", "1366", "1101", "1100", "768", "640", "375", "320"):
        for name, viewports in screens.items():
            student = name.startswith("student-")
            reference = screens["student-practice" if student else "home"][width]
            screen = viewports[width]
            assert not screen["bad"] and screen["overflow"] == 0
            assert len(screen["tasks"]) == (0 if student else 12)
            for element in ("student", "tabs") if student else ("tasks", "rail", "switch", "utility"):
                assert screen[element] == reference[element], (name, width, element)
    timing = read("timing")
    assert timing["published_score"] == 0 and timing["previous_best"] == 80
    for name in ("gallery", "portable"):
        check = read(name)
        assert check["standalone"] == (name == "portable")
        assert check["combinations"] == 156 and check["history"] and check["offline"]
        assert check["image_failures"] == check["external_requests"] == 0
        assert check["horizontal_overflow"] is False
