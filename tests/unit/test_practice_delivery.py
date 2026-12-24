"""The immutable student starter and the authenticated IDE projection must agree."""
import json
import sqlite3

from autograde.assignment_admin import _document
from autograde.assignment_documents import released_practice_examples, starter_readme


def lesson(*cases):
    return _document(dict(mode="direct", language="python", description="원래 안내", tests=list(cases)))


def test_markdown_is_literal_and_does_not_disclose_post_submission_fields():
    title = "[보기](command:example) <header>"
    tests = [
        dict(title=title, input="\n~~~\n마지막\n", output="  입력 없음", public=True,
             practice=True, hint="수정 가이드 비공개", evaluation="평가 기준 비공개"),
        dict(title="빈 문자", input="", output="", public=True, practice=True),
        dict(title="채점 시에만", input="AFTER_INPUT", output="AFTER_OUTPUT", public=True),
        dict(title="숨긴 케이스", input="HIDDEN_INPUT", output="HIDDEN_OUTPUT"),
    ]
    document = lesson(*tests)
    content = starter_readme(document)
    assert document["description"] == "원래 안내"
    assert "~~~~text\n\n~~~\n마지막\n~~~~\n\n마지막 줄바꿈 있음" in content
    assert "  입력 없음\n~~~\n\n마지막 줄바꿈 없음" in content
    assert content.count("없음 (빈 문자열)") == 2
    for forbidden in (title, "<header>", "](command:", "비공개", "숨긴 케이스", "채점 시에만", "AFTER_", "HIDDEN_"):
        assert forbidden not in content
    assert starter_readme(lesson(*tests[2:])) == "원래 안내\n"


def test_projection_requires_a_matching_live_published_draft_and_explicit_selection():
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE instructor_assignment_drafts("
                   "course_key TEXT, published_assignment_id TEXT, document_json TEXT, deleted_at TEXT)")
        example = dict(title="선택", input="1\n", output="2\n")
        data = json.dumps(lesson(dict(example, public=True, practice=True), dict(public=True, title="결과 전용")))
        for course, identity, payload, deleted in (
                ("a", "one", data, None), ("a", "old", data, "2026"), ("a", None, data, None),
                ("b", "two", "{bad", None),
                ("b", "three", data.replace('"practice": true', '"practice": "yes"'), None)):
            db.execute("INSERT INTO instructor_assignment_drafts VALUES (?,?,?,?)", (course, identity, payload, deleted))
        assert released_practice_examples(db, "a", "one") == [example]
        for course, identity in (("b", "one"), ("a", "old"), ("a", "draft"), ("b", "two"), ("b", "three")):
            assert released_practice_examples(db, course, identity) == []
    finally:
        db.close()
