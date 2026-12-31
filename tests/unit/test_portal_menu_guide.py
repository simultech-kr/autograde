"""Offline trial documents for the menu release. No installation or browser required."""
from hashlib import sha256
import re

import pytest

from scripts.portal_update import menu_guide as menu, ops_guide


def test_operator_and_faculty_check_the_same_menu_change():
    assert menu.ARCHIVE == "Autograde-Portal-Update-R10.49.52.zip"
    for name in ("README.md", "START.html", "handoff.html"):
        text = menu.render(name)
        assert "R10.49.51 → R10.49.52" in text and ".50" not in text
        assert text.count(menu.MENU) == text.count(menu.READINESS) == 1
        for action in ("분반", "왼쪽 메뉴", "아이콘 위치", "수업 메뉴", "본문으로 이동", "모의", "이전 최고점"):
            assert action in text
        if name == "handoff.html":
            assert "maintain.py" not in text and "backup_sha256" not in text
            assert re.findall(r"__[A-Z_]+__", text) == re.findall(r"__[A-Z_]+__", ops_guide.render(name))
        else:
            assert menu.ARCHIVE in text and "발행자 서명이 없" in text
            assert "프로그램만 되돌립니다" in text and "복귀 직전" in text
            assert "잠금 파일" not in text and "새 백업 상태를 모두 구분하지 못합니다" not in text
            assert "파기 이력을 대조할 수 없다는 경고" not in text and "START-HERE.md" not in text
    with pytest.raises(ValueError):
        menu.render("../START.html")


def test_interrupted_and_completed_transitions_have_distinct_recovery_paths():
    start, manual = menu.render("START.html"), menu.render("README.md")
    for text in (manual, start):
        assert "갱신 중에는 R10.49.51, 복귀 중에는 R10.49.52" in text
    assert "설치판이 R10.49.51, 대상이 R10.49.52" in start
    assert "현재 R10.49.52, 대상 R10.49.51" in start
    assert "복귀 직전 R10.49.52 백업" in start
    assert "설치판 R10.49.51의 <code>upgrade-available</code>은 정상입니다" in start
    assert "복귀한 R10.49.51에서 새 백업" in start
    assert "복귀 후 백업에는 새 보호 폴더" in start and "여기서 멈추세요." in start
    assert ".51 백업을 .52에 직접 복원하지 마세요." in manual


def test_reviewed_offline_commands_navigation_and_csp_are_preserved():
    old = ops_guide.render("START.html")
    assert sha256(old.encode()).hexdigest() == "9142f7aedf72aa23e4490582ce72faab93f1d2b85b9f1d74b2270557a942e68a"
    start = menu.render("START.html")
    assert sha256(start.encode()).hexdigest() == "98d704086c64400ab149977a746ad0f8e3b8d49d1545d82c6a7edf92d1466d60"
    # The reviewed .51 argument tests include the complete Bash rollback procedure.
    # Only the post-upgrade backup prompt changes in the 14 copyable snippets.
    prior = old.replace("R10.49.51용 새 보호 폴더", "R10.49.52용 새 보호 폴더")
    for pattern in (r"<pre>.*?</pre>", r"<meta [^>]+>", r"<style>.*?</style>",
                    r"<script>.*?</script>", r'(?:id|href)="[^"]+"'):
        matches = re.findall(pattern, start, re.S)
        assert matches and matches == re.findall(pattern, prior, re.S)
