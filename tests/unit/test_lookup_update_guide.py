"""Check the three offline .63 guides without invoking an installation or a network."""
from base64 import b64encode
from hashlib import sha256
import re

import pytest

from scripts.portal_update import lookup_guide, receipt_guide
from test_receipt_update_guide import OperatorPage


@pytest.mark.parametrize("name", ["START.html", "README.md", "handoff.html"])
def test_students_check_before_retransmitting(name):
    text = lookup_guide.render(name)
    assert set(re.findall(r"R10\.49\.\d+", text)) == {"R10.49.62", "R10.49.63"}
    assert text.index("접수 여부 확인") < text.index("같은 요청으로 다시 보내기")
    assert "모의 계정" in text and "운영 서버" in text and "이전 최고점" in text
    for message in (lookup_guide.MENU, lookup_guide.HELP, lookup_guide.SUPPORT):
        assert text.count(message) == 1
    assert all(item in text for item in (
        "VS Code용 Autograde 0.5.39", "답안을 다시 보내지 않고", "처리 중일 수 있습니다", "마감 시간은 그대로",
        "원래 번호", "별도 제출", "과제명과 전송 시각", "수령 코드와 로그인 정보는 보내지 마세요",
    ))
    assert "접수번호만 조회" not in text and "웹 제출 접수 확인" not in text


@pytest.mark.parametrize("name", ["README.md", "START.html"])
def test_operator_scope_backup_and_fallback(name):
    text = lookup_guide.render(name)
    assert lookup_guide.ARCHIVE == "Autograde-Portal-Update-R10.49.63.zip"
    assert lookup_guide.ARCHIVE in text and "웹 화면은 그대로" in text
    assert all(term in text for term in ("미서명", "Git 파일럿", "표준판", "Google 연동판", "IDE 저장본",
                                         "404 not_found", "이번 전송의 접수를 확정하지 않습니다"))
    for message in (lookup_guide.LIMITS, lookup_guide.TOOLS, lookup_guide.PROBE,
                    lookup_guide.BACKUP, lookup_guide.RETURN):
        assert text.count(message) == 1


def test_readme_preserves_provider_rules_and_backup_boundary():
    notes = lookup_guide.render("README.md")
    assert "GET /v1/assignments/{assignment_id}/submission-receipt" in notes
    assert "Idempotency-Key" in notes and "Authorization" in notes and "키를 주소나 로그에 남기지 마세요" in notes
    assert "갱신 전 백업으로 DB를 교체하지 마세요" in notes
    rollback = notes.split("## 프로그램만 이전 판으로 복귀", 1)[1]
    assert rollback.index("rollback-plan") < rollback.index("backup_sha256") < rollback.index("rolled-back")
    assert "prepared`에서 멈추세요" in rollback


def test_operator_commands_are_preserved_and_assets_work_offline():
    text = lookup_guide.render("START.html")
    page = OperatorPage(text)
    assert page.links and all(link.startswith("#") and link[1:] in page.ids for link in page.links)
    assert {"#prepare", "#preserve", "#new-backup", "#resume", "#rollback", "#recovery"} <= set(page.links)
    old = OperatorPage(receipt_guide.render("START.html"))
    assert list(page.commands) == list(old.commands)
    for name, command in old.commands.items():
        assert page.commands[name] == command.replace("R10.49.62", "R10.49.63")
    assert "default-src 'none'" in text and "form-action 'none'" in text
    for tag in ("script", "style"):
        block, = re.findall(fr"<{tag}>(.*?)</{tag}>", text, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in text


def test_printed_handoff_contains_no_operations_or_request_secrets():
    text = lookup_guide.render("handoff.html")
    page = OperatorPage(text)
    assert not page.commands and not page.links
    assert set(re.findall(r"__[A-Z_]+__", text)) == {
        "__EDITION__", "__ASSIGNMENTS__", "__SUBMISSION_RECEIPTS__", "__MATERIAL_OBJECTS__",
    }
    assert all(term not in text for term in ("<script", "plan_sha256", "backup_sha256", "maintain.py",
                                               "classroom.py", "Authorization", "Idempotency-Key", "/v1/"))
