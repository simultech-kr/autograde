"""Protect release-specific comparisons, offline operator UX and archived .40 pages."""
from hashlib import sha256
from pathlib import Path
import runpy

import pytest

from scripts import build_draft_room as current, build_transfer_room as old, field_briefing as viewer
from scripts import build_publication_room as published, ubuntu_arm_field

helpers = runpy.run_path(str(Path(__file__).with_name("test_transfer_field_briefing.py")))
sample = helpers["sample"]
payload = helpers["payload"]
policy = helpers["check_policy"]


@pytest.mark.parametrize("direct,expected", (
    (True, "37973a50bcb4d45b40fd3cae37b12fb77e2d12a411ef8c25b01cfbeeba450bb9"),
    (False, "347f05f5b9991fc8e01986bdf3bd7b858c135661802ba56992fa257c0faa139d"),
))
def test_old_operator_immutable_and_new_desk_is_offline(direct, expected):
    page = published.operator_page(release=old.RELEASE, direct_hash=current.PRIOR if direct else None)
    assert sha256(page).hexdigest() == expected
    assert b'field-open' not in page
    updated = published.operator_page(release=current.RELEASE, direct_hash="a" * 64 if direct else None)
    policy(updated)
    assert all(updated.count(b'id="' + key + b'"') == 1 for key in (
        b'field-open', b'field-save', b'field-file', b'field-next', b'field-origin', b'field-message'))
    assert b'production_approved: false' in updated
    assert b'localStorage' not in updated and b'sessionStorage' not in updated
    assert "자동 저장".encode() in updated and "로그아웃".encode() in updated
    assert "다른 장비의 기록".encode() in updated
    with pytest.raises(ValueError):
        viewer.with_draft_desk("", old.VERSION)


@pytest.mark.parametrize("pins,expected", (
    (None, "e07e4a7ce32298e6dbf92c6914d5fa5e44d2acab198cd9785c7b680b15a70f71"),
    (ubuntu_arm_field.BUNDLES, "cba9a0df2c164eab2d171bb2143f0b07768ee2b512dfdcb7183d3324f12cb96a"),
))
def test_standalone_result_never_shows_a_previous_measured_class(pins, expected):
    assert sha256(viewer.render(target=40, ubuntu_arm_bundles=pins)).hexdigest() == expected
    for edition in ("standard", "google"):
        test = sample(edition, arch="arm64" if pins else "amd64", target=41)
        for rows in ([], [test]):
            html = viewer.render(rows, target=41, ubuntu_arm_bundles=pins)
            policy(html)
            assert payload(html, "examples") == rows
            assert "baseline" not in payload(html, "config")
            assert b'R10.49.40' not in html and b'id="trialChoice"' not in html
            assert b'field-open' not in html and b'field-review.v1' not in html


def test_previous_report_is_numerical_context_only():
    rows = [sample(target=41, longest=35), sample(target=41, minute=1, longest=19),
            sample("google", target=41, longest=29)]
    references = [sample(target=40, minute=1, longest=41), sample(target=40, longest=33),
                  sample("google", target=40, longest=25)]
    html = viewer.render(rows, target=41, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=references)
    assert payload(html, "examples") == [rows[0], rows[2], rows[1]]
    assert payload(html, "config")["baseline"] == {"standard-4": [[2, 33], [2, 41]], "google-4": [[2, 25]]}
    assert all(pin.encode() not in html for pin in viewer.servers(40).values())
    assert "R10.49.40의".encode() in html and "R10.49.41을".encode() in html
    assert b'id="trialChoice"' in html and b'field-review.v1' not in html
    policy(html)


@pytest.mark.parametrize("bad", ("obsolete", "repeated", "edition", "workers", "python", "arch"))
def test_unmatched_baseline_cannot_be_confused_with_draft_measurements(bad):
    current_row = sample(target=41)
    prior = [sample(target=40)]
    if bad == "obsolete":
        prior = [sample(target=39)]
    if bad == "repeated":
        prior *= 2
    if bad == "edition":
        prior = [sample("google", target=40)]
    if bad == "workers":
        prior = [sample(workers=8, target=40)]
    if bad == "python":
        prior[0]["python"] = "3.12.9"
    if bad == "arch":
        prior = [sample(target=40, arch="amd64")]
    with pytest.raises(ValueError):
        viewer.render([current_row], target=41, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES, baseline=prior)
