"""Guard the .49 → .50 offline instructions independently of any build output."""
from base64 import b64encode
from hashlib import sha256
import html
import re

import pytest

from scripts.portal_update import guide, next_guide, ux_guide


@pytest.mark.parametrize("name", ["START.html", "README.md", "handoff.html"])
def test_only_one_supported_transition_and_role_specific_checks(name):
    text = ux_guide.render(name)
    assert "R10.49.49 → R10.49.50" in text
    assert all(word in text for word in ("상단과 왼쪽 메뉴", "실습 교실", "과제 선택", "분반", "뒤로 가면",
                                         "이전 최고점", "준비 상태 점검", "교수자·학생 포털"))
    assert "R10.49.47" not in text
    if name == "handoff.html":
        assert not re.search(r"<(?:script|form|iframe)\b|(?:src|href|action)=", text)
        assert set(re.findall(r"__[A-Z_]+__", text)) == {
            "__EDITION__", "__ASSIGNMENTS__", "__SUBMISSION_RECEIPTS__", "__MATERIAL_OBJECTS__",
        }
        assert text.count('type="checkbox"') == 5
    else:
        assert text.count("R10.49.48") == 1 and "R10.49.48은 이 도구로 바로 갱신할 수 없습니다." in text
        assert ux_guide.ARCHIVE == "Autograde-Portal-Update-R10.49.50.zip" and ux_guide.ARCHIVE in text
        assert all(word in text for word in ("기존 Nginx 설정은 바뀌지 않습니다.", "Git 파일럿", "수업 보관",
                                             "파기", "이전 최고점", "plan_sha256", "handoff.html"))


def test_bash_instructions_and_local_content_policy_remain_intact():
    def blocks(page):
        return [(key, html.unescape(command)) for key, command in
                re.findall(r'<pre><code id="(\w+)">(.*?)</code></pre>', page, re.S)]

    page = ux_guide.render("START.html")
    commands = blocks(page)
    assert [key for key, _ in commands] == [
        "verify", "plan", "stop", "backup", "apply", "recover", "google", "start", "finish",
    ]
    assert commands == blocks(next_guide.render("START.html").replace("R10.49.48", "R10.49.50"))
    assert "default-src 'none'" in page and page.count('type="checkbox"') == 7
    for tag in ("script", "style"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page


def test_rollback_is_not_disaster_recovery():
    manual = ux_guide.render("README.md")
    for excerpt in (".49 백업을 .50에 직접 복원하지 마세요", "중단 복구 명령으로 되돌릴 수 없습니다",
                    "previous-restored", "switch-completed", "no-pending-upgrade", "rehearse-restore",
                    "offline_checks_passed=true", "restored=false", "access_review_required=false"):
        assert excerpt in manual


def test_unknown_files_and_unreviewed_templates_are_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        ux_guide.render("../README.md")
    monkeypatch.setattr(guide, "ASSETS", tmp_path)
    (tmp_path / "START.html").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(ValueError, match="원본"):
        ux_guide.render("START.html")
