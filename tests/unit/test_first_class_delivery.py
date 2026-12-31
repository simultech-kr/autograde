"""Check the boundaries between the preview, role handouts and the installation media."""
from hashlib import sha256
from io import BytesIO
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("POSIX distribution builds", allow_module_level=True)

from scripts import build_classroom55 as classroom
from scripts import build_portal_trial as trial
from scripts import build_portal_walkthrough as tour
from scripts.portal_update import account_release, board_release, field_release, refresh_release, session_release, start_release


@pytest.mark.parametrize("release,policy", [(55, account_release), (56, start_release), (57, session_release), (58, board_release),
                                              (59, refresh_release), (60, field_release)])
def test_same_handbook_for_installer_and_standalone(release, policy):
    assert classroom.selected(release).release is policy
    page = trial.guide_bytes(release)
    assert sha256(page).hexdigest() == classroom.selected(release).guide
    assert page == (tour.DOCS / f"guide/first-class-{release}.html").read_bytes()
    assert f'<span id="release">{policy.VERSION}</span>'.encode() in page
    assert policy.UPDATE in policy.DELIVERIES
    assert len(policy.DELIVERIES) == 7


@pytest.mark.parametrize("number", [61, 60.0, "60", 59.0, "59", 58.0, "58", 57.0, 56.0, True, "56", "57", None])
def test_new_version_requires_explicit_inputs(number):
    for select in (classroom.selected, trial.guide_bytes, tour.files):
        with pytest.raises(ValueError):
            select(number)


def test_previous_handbook_cannot_be_packaged_as_new(tmp_path, monkeypatch):
    (tmp_path / "first-class-56.html").write_bytes(trial.guide_bytes(55))
    monkeypatch.setattr(trial, "GUIDE", tmp_path / "first-class.html")
    with pytest.raises(ValueError):
        trial.guide_bytes(56)


def test_shared_seat_tour_is_standalone_and_draws_only_reviewed_examples():
    contents = tour.files(57)
    assert contents["START.html"].count(b"<article ") == 10
    assert contents["START.html"].count(b"<details") == 4
    assert "계정·포털 → 로그아웃".encode() in contents["START.html"]
    assert "화면이 가려져도 로그아웃된 것은 아닙니다".encode() in contents["START.html"]
    assert "first-class-56.html" not in contents
    assert len([k for k in contents if k.endswith(".png")]) == 40
    for key in ("menu", "warning", "offline", "ended"):
        for width in (375, 1366):
            asset = f"{key}-{width}.png"
            assert contents[asset].startswith(b"\x89PNG")
            assert f'href="{asset}"'.encode() in contents["START.html"]
    for page in tour.SESSION_PAGES:
        assert re.findall(br'<a href="([^"]+)"', contents[page].split(b'class="reviewer-bar"')[1].split(
            b'</div>')[0]) == [p.encode() for p in tour.SESSION_PAGES]


def test_reject_wrong_screen_pin_before_render(tmp_path, monkeypatch):
    manifest = tmp_path / "example.sha256"
    manifest.write_text("0" * 64 + "  testing/assets/first-course-portal/index.html\n")
    monkeypatch.setattr(tour, "CLASS_MANIFEST", manifest)
    with pytest.raises(ValueError, match="first-course-portal/index.html"):
        tour.files(56)


def test_preview_only_contains_reviewed_examples_and_handbook():
    files = tour.files(56)
    with ZipFile(BytesIO(files["Autograde-Walkthrough-R10.49.56.zip"])) as z:
        assert len(z.namelist()) == len(set(z.namelist())) == 36
        for name in z.namelist():
            assert name in {"SHA256SUMS", *tour.CLASS_PAGES} or name.endswith(".png")
            assert z.read(name) == files[name]
        assert sum(name.startswith('assets/faculty-accounts/') for name in z.namelist()) == 8
        for pin, name in (row.split("  ") for row in z.read("SHA256SUMS").decode().splitlines()):
            assert sha256(z.read(name)).hexdigest() == pin
    for name in tour.CLASS_PAGES:
        html = files[name].decode()
        bar, = re.findall('<div class="reviewer-bar"[^>]*>(.*?)</div>', html)
        assert re.findall('href="([^"]+)"', bar) == list(tour.CLASS_PAGES)
        assert re.findall('href="([^"]+)" aria-current="page"', bar) == [name]
        assert not re.search('(?:href|src)="https?://', html)
    assert b"START.html#roster-wait" in files["portal-accounts.html"]
    assert b"START.html#course" in files["portal-accounts.html"]
    assert b"style:not([data-review])" in files["first-class-56.html"]
    assert files["START.html"].count(b"<article ") == 9
