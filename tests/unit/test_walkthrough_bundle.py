"""Verify that only reviewed screen examples travel with the portable guide."""
from hashlib import sha256
from io import BytesIO
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX artifact generation", allow_module_level=True)
from scripts import build_portal_walkthrough as bundle


@pytest.fixture(scope="module")
def example():
    return bundle.files()


def test_only_pinned_assets_and_six_views(example):
    assert {name for name in example if name.endswith(".html")} == set(bundle.PAGES)
    assert len([name for name in example if name.endswith(".png")]) == 76
    assert not any(".." in name or name.startswith("/") for name in example)
    with ZipFile(BytesIO(example[bundle.ZIP])) as z:
        assert len(z.namelist()) == len(example) - 1 == len(set(z.namelist()))
        assert bundle.ZIP not in z.namelist()
        for name in z.namelist():
            assert z.read(name) == example[name]
    for line in example["SHA256SUMS"].decode().splitlines():
        pin, name = line.split("  ")
        assert pin == sha256(example[name]).hexdigest()


@pytest.mark.parametrize("name", bundle.PAGES)
def test_common_bar_has_same_six_links_and_one_current_page(example, name):
    html = example[name].decode()
    bar, = re.findall('<div class="reviewer-bar"[^>]*>(.*?)</div>', html)
    assert re.findall('href="([^"]+)"', bar) == list(bundle.PAGES)
    assert re.findall('href="([^"]+)" aria-current="page"', bar) == [name]
    assert 'class="review-tabs"' not in html and 'portal-review.css' not in html
    assert '../architecture/' not in html and 'portal-task-return.md' not in html


@pytest.mark.parametrize("bad", ["../private.png", "testing/../private.png", "testing/assets/student.csv",
                                 "testing/portal-navigation.html"])
def test_unlisted_or_wrong_digest_cannot_enter_guide(tmp_path, monkeypatch, bad):
    manifest = tmp_path.resolve() / "walkthrough.sha256"
    manifest.write_text("0" * 64 + "  " + bad + "\n")
    monkeypatch.setattr(bundle, "MANIFEST", manifest)
    with pytest.raises(ValueError):
        bundle.files()


def test_missing_navigation_anchor_refuses_repack():
    with pytest.raises(ValueError, match="header structure"):
        bundle.render("portal-navigation.html", b"<html><style></style><body></body></html>")


@pytest.mark.parametrize("number,base,total", [(57, "portal57", 34), (58, "operations58", 45), (59, "refresh59", 49)])
def test_repository_walkthrough_reuses_only_reviewed_screens(number, base, total):
    pages = bundle.repository_pages(bundle.files(number), number)
    folder = bundle.DOCS / "testing/assets" / base / "tour"
    bundle.check(folder, pages)
    seen = set()
    for raw in pages.values():
        for url in re.findall(r'(?:src|href)="([^"#]+)', raw.decode().split("<script>")[0]):
            path = (folder/url).resolve(strict=True)
            assert path.is_relative_to(bundle.DOCS / "testing/assets")
            if path.suffix == ".png":
                seen.add(path.name)
    assert len(seen) == total
    assert b"const file = '../../first-course-portal/' + screen.value" in pages["START.html"]


@pytest.mark.parametrize("number,menu,images,pin", [
    (58, bundle.BOARD_PAGES, 11, "089d5db770302c51708165373a3245cc3ed0da7079fab237441b7662ee9aaaec"),
    (59, bundle.REFRESH_PAGES, 15, "14acc9666735c080d8a7adb79d88cdbff1d84b14e4ba40fe8c084e719a55c394"),
])
def test_four_pages_keep_the_same_navigation_and_offline_comparisons(number, menu, images, pin):
    items = bundle.files(number)
    assert {k for k in items if k.endswith(".html")} == menu.keys()
    for name in menu:
        page = items[name].decode()
        bar, = re.findall('<div class="reviewer-bar"[^>]*>(.*?)</div>', page)
        assert re.findall('href="([^"]+)"', bar) == list(menu)
        assert re.findall('href="([^"]+)" aria-current="page"', bar) == [name]
    board = items["operations.html"].decode()
    assert "../" not in board and board.count('type="radio"') == (8 if number == 59 else 6)
    assert len([k for k in items if k.startswith("ops-") and k.endswith(".png")]) == images
    assert sha256(items[f"Autograde-Walkthrough-R10.49.{number}.zip"]).hexdigest() == pin
    if number == 59:
        assert 'href="#scores"' in board and 'id="scores"' in board
        assert "이번 점수는 6점" in board and "이전 최고점은 10점" in board
        for stage in ("waiting", "score"):
            for width in (375, 1280):
                assert board.count(f'ops-{stage}-{width}.png') == 2
