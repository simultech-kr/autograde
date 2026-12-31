"""Check the actual operator and instructor handouts emitted by the .62 updater."""
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from scripts.portal_update import receipt_guide as guide
from scripts.portal_update import receipt_release as release


class OperatorPage(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids = set()
        self.links = []
        self.commands = {}
        self.current = None
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get("id")
        if key:
            assert key not in self.ids
            self.ids.add(key)
        assert not any(k in attrs for k in ("action", "src", "formaction"))
        if "href" in attrs:
            self.links.append(attrs["href"])
        if tag == "code" and key:
            self.current = key
            self.commands[key] = ""

    def handle_data(self, data):
        if self.current:
            self.commands[self.current] += data

    def handle_endtag(self, tag):
        if tag == "code":
            self.current = None


@pytest.mark.parametrize("name", ["START.html", "README.md", "handoff.html"])
def test_update_guides_scope_the_transition_and_one_receipt_lookup(name):
    text = guide.render(name)
    assert set(re.findall(r"R10\.49\.\d+", text)) == {"R10.49.61", "R10.49.62"}
    assert text.count(guide.MENU) == 1 and "답안은 다시 보내지 않습니다" in text
    assert "접수번호만 조회" in text and "마감 시간은 그대로" in text
    assert ("이번 점수" if name == "START.html" else "최신 점수") in text and "이전 최고점" in text
    assert "확장 배포 이력" in text or name == "handoff.html"
    if name == "handoff.html":
        page = OperatorPage(text)
        assert not page.links and not page.commands and "<script" not in text
        assert not any(token in text for token in ("classroom.py", "backup_sha256", "plan_sha256", "maintain.py"))
        return
    assert guide.ARCHIVE == "Autograde-Portal-Update-R10.49.62.zip"
    assert guide.ARCHIVE in text
    for part in (guide.LIMITS, guide.TOOLS, guide.PROBE, guide.BACKUP, guide.RETURN):
        assert text.count(part) == 1
    assert "웹 답안 요청" in text and "Git 파일럿" in text and "모의 계정" in text
    assert "표준판" in text and "Google 연동판" in text
    assert "복귀가 거부되면 과제" not in text and "복귀한 .60" not in text


def test_offline_navigation_and_backup_sequence():
    page = OperatorPage(guide.render("START.html"))
    assert len(page.links) == 15 and all(link.startswith("#") and link[1:] in page.ids for link in page.links)
    assert {"#prepare", "#preserve", "#new-backup", "#resume", "#rollback", "#recovery"} <= set(page.links)
    tasks = page.commands
    assert list(tasks) == ["verify", "plan", "stop", "backup", "apply", "recover", "google", "start", "finish",
                           "return-plan", "return-backup", "return-apply", "return-check", "return-save"]
    assert "upgrade-plan" in tasks["plan"] and "classroom.py prepare" in tasks["backup"]
    assert 'classroom.py apply' in tasks["apply"] and '--plan-sha256 "$pin"' in tasks["apply"]
    assert "rollback-plan" in tasks["return-plan"]
    assert "classroom.py backup" in tasks["return-backup"]
    assert 'rollback --backup "$archive" --backup-sha256 "$digest"' in tasks["return-apply"]
    assert "rehearse-restore" in tasks["return-check"]
    assert "classroom.py prepare" in tasks["return-save"] and "apply" not in tasks["return-save"]
    bash = shutil.which("bash")
    if bash:
        for code in tasks.values():
            subprocess.run([bash, "--noprofile", "--norc", "-n"], input=code, text=True, check=True, env={})


def test_operations_notes_reference_the_reviewed_update():
    notes = Path(__file__).resolve().parents[2] / "docs/operations/receipt-update-62.md"
    text = notes.read_text(encoding="utf-8")
    assert guide.ARCHIVE == release.UPDATE and guide.ARCHIVE in text
    assert re.findall(r"[0-9a-f]{64}", text) == [release.DELIVERIES[release.UPDATE]]
    for link in re.findall(r"\]\(([^)]+)\)", text):
        assert (notes.parent / link).is_file()
    assert "미서명" in text and "운영 서버" in text
    assert "prepared에서 끝냅니다" in text and "backup_sha256" in text
