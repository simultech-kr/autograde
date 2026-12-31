"""Keep the original offline guide reproducible and opt in to the new screenshots."""
from base64 import b64decode
from hashlib import sha256
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

import pytest


GUIDE = Path(__file__).resolve().parents[1] / "isolated/first_course_guide.py"
ORIGINAL = ["grant", "prepare", "roster", "invite", "join", "access", "hint", "result", "class"]
EXPANDED = ORIGINAL[:5] + ["connections", "waiting", "browser-needed", "access", "browser-ready"] + ORIGINAL[6:]


def screenshots(root, keys):
    for key in keys:
        for width in (375, 1366):
            file = root / f"{key}-{width}.png"
            file.write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", width, 125) + file.name.encode())


def test_default_cli_still_produces_the_original_nine_steps(tmp_path):
    screenshots(tmp_path, ORIGINAL)
    output = tmp_path / "original.html"
    subprocess.run([sys.executable, "-ISB", GUIDE, tmp_path, output], check=True)
    # Generated from this fixed image fixture before adding --readiness.
    page = output.read_text(encoding="utf-8")
    assert sha256(page.encode()).hexdigest() == "d48b9a00f89de0d6b1fd6e8a6fe807f81f80f587345543d59ec484061fd81a74"


def test_readiness_cli_embeds_only_the_selected_screens_and_updates_all_navigation(tmp_path):
    screenshots(tmp_path, EXPANDED + ["login", "identity-code", "recovery"])
    output = tmp_path / "첫 수업.html"
    subprocess.run([sys.executable, "-ISB", GUIDE, "--readiness", tmp_path, output], check=True)
    page = output.read_text(encoding="utf-8")
    assert "default-src 'none'" in page and "<script" not in page and "<form" not in page
    assert "15분" not in page and not re.search(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}", page)
    assert re.findall(r'<section id="([^"]+)"', page) == EXPANDED
    assert re.findall(r'<li><a href="#([^"]+)"><span>(\d+)</span>', page) == [
        (key, f"{i:02}") for i, key in enumerate(EXPANDED, 1)]
    assert re.findall(r'<a href="#([^"]+)">다음 ·', page) == EXPANDED[1:]
    assert '<a href="#browser-needed">08 과제 공개</a>' in page
    assert '<a href="#hint">11 첫 제출</a>' in page
    assert page.count('화면 크게 보기</label>') == len(EXPANDED)
    assert all(label in page for label in ("명단 확인 필요 1명 보기", "현재 명단 · 확인 필요", "회원 가입 필요",
                                            "실습 설정", "브라우저 실습 준비 완료 · 2/2", "웹 공식 제출이 모두 허용"))
    sources = re.findall(r'(?:srcset|src)="data:image/png;base64,([^"]+)"', page)
    assert [b64decode(image, validate=True) for image in sources] == [
        (tmp_path / f"{key}-{width}.png").read_bytes() for key in EXPANDED for width in (375, 1366)]


def test_partial_evidence_never_publishes_a_readiness_guide(tmp_path):
    screenshots(tmp_path, EXPANDED)
    (tmp_path / "browser-ready-375.png").unlink()
    output = tmp_path / "guide.html"
    with pytest.raises(ValueError, match="browser-ready-375"):
        runpy.run_path(str(GUIDE))["build"](tmp_path, output, readiness=True)
    assert not output.exists()
