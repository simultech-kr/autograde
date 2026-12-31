"""The instructor handout must work in a room without network access."""
from base64 import b64decode
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path

import pytest

from autograde.gradebook_excel import parse_workbook
from scripts.build_bicycle_score_guide import guide, workbook


EVIDENCE = Path(__file__).resolve().parents[2] / "docs/operations/evidence/python-semester-publication"


class Sources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []

    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "iframe", "object", "form", "link"}
        for key, value in attrs:
            if key in {"href", "src"}:
                assert value.startswith("data:") and ";base64," in value
                self.resources.append((tag, b64decode(value.split(",", 1)[1], validate=True)))


def test_portable_instructor_guide_includes_current_screens_and_importable_sheet():
    book = workbook()
    page = guide(EVIDENCE, book)
    source = Sources()
    source.feed(page)
    source.close()
    assert [blob for tag, blob in source.resources if tag == "a"] == [book]
    expected = json.loads((EVIDENCE / "check.json").read_bytes())["screenshots_sha256"]
    actual = {hashlib.sha256(blob).hexdigest() for tag, blob in source.resources if tag == "img"}
    assert actual == {expected[name] for name in ("student-a.png", "student-b.png", "teacher.png", "review-1366.png")}
    rows = parse_workbook(book, "demo.xlsx")["rows"]
    assert [(r["student_key"], list(r["values"].values())) for r in rows] == [
        ("990001", [87, 8, "private-A"]), ("990002", [0, 10, "private-B"])]
    assert "교수자 메모는 선택하지 마세요" in page and "(extra_minutes + 9) // 10" in page


def test_guide_refuses_unreviewed_screen(tmp_path):
    (tmp_path / "check.json").write_bytes((EVIDENCE / "check.json").read_bytes())
    (tmp_path / "teacher.png").write_bytes(b"not a reviewed capture")
    with pytest.raises(ValueError, match="Unverified"):
        guide(tmp_path, workbook())
