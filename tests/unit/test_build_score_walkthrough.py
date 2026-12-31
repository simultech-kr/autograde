"""Offline teaching material should not include an arbitrary screenshot folder."""
from base64 import b64decode, b64encode
from hashlib import sha256
import re

import pytest

from scripts import build_python_score_walkthrough as slides

SMALL = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


@pytest.fixture
def panels(tmp_path):
    folder = tmp_path.resolve() / "panels"
    folder.mkdir()
    for key in slides.PANELS:
        (folder / f"{key}.png").write_bytes(SMALL)
    return folder


def test_five_synthetic_panels_without_scripts_or_external_links(panels):
    html = slides.render(panels).decode()
    assert "<script" not in html and "@@" not in html
    assert html.count("data:image/png;base64," + b64encode(SMALL).decode()) == 5
    style, = re.findall(r"<style>(.*?)</style>", html, re.S)
    assert "style-src 'sha256-" + b64encode(sha256(style.encode()).digest()).decode() + "'" in html
    for url in re.findall(r'href="([^"]+)"', html):
        assert url.startswith("#") and f'id="{url[1:]}"' in html
    for text in ("120 / 120점", "60 / 120점", "최신 제출", "최고 점수", "합성 계정"):
        assert text in html


@pytest.mark.parametrize("error", ["missing", "extra", "linked", "corrupt", "huge"])
def test_mixed_or_damaged_panels_are_refused(panels, error):
    file = panels / "result-1.png"
    if error == "extra":
        (panels / "other.png").write_bytes(SMALL)
    elif error == "huge":
        file.write_bytes(SMALL[:16] + (5000).to_bytes(4, "big") + SMALL[20:])
    elif error == "corrupt":
        file.write_bytes(SMALL[:-10])
    else:
        file.unlink()
        if error == "linked":
            file.hardlink_to(panels / "result-2.png")
    with pytest.raises(ValueError):
        slides.render(panels)


def test_trial_screens_are_not_labelled_as_an_issued_handout(panels):
    issued = slides.render(panels).decode()
    assert "Autograde R10.49.25" in issued
    trial = slides.render(panels, trial=True).decode()
    assert "R10.49.25" not in trial
    assert trial == issued.replace("<footer>Autograde R10.49.25", "<footer>Autograde Python 수업 시험판")
