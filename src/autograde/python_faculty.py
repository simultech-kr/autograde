"""Build a course-independent, offline Python authoring page for instructors."""
from __future__ import annotations

from base64 import b64encode
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json


def _assets():
    return files("autograde").joinpath("workshops", "faculty")


def _examples():
    # Use the same immutable assignments as the installed portal. Never inspect
    # a classroom, roster, generated submission, instructor account or database.
    from . import python_semester, python_workshop

    def entry(key, topic, data):
        doc = python_workshop._lesson_document(data)
        return dict(key=key, topic=topic, title=doc["title"], task=doc["description"],
                    starter=data["starter.py"], solution=data["solution.py"], negative=data["negative.py"],
                    tests=doc["tests"], negative_score=doc["negative_score"])

    bike, starter, private, _ = python_workshop._bicycle_document()
    lessons = [
        entry("addition", "첫 과제", python_workshop._addition()),
        dict(key="bicycle", topic="시연", title=bike["title"], task=bike["description"],
             starter=starter.joinpath("main.py").read_text(encoding="utf-8"),
             solution=private.joinpath("solution.py").read_text(encoding="utf-8"),
             negative=private.joinpath("negative.py").read_text(encoding="utf-8"),
             tests=bike["tests"], negative_score=bike["negative_score"]),
    ]
    bank = python_semester.bank()
    return lessons + [entry(key, f"{key[:2]} {topic}", bank[key]) for key, topic in python_semester.STEPS.items()]


def _utilities():
    # Only the field checks and explicit student projection are needed from the
    # full classroom. Do not ship the local Python runner or its worker here.
    checks, marker, _ = (_assets() / "author_assessment.js").read_text(encoding="utf-8").partition(
        "async function newHandout(")
    if not marker or "function publicMaterial(" not in checks:
        raise ValueError("교수자용 편집기의 검사 함수를 확인하세요.")
    return "\n".join([checks, *((_assets() / file).read_text(encoding="utf-8")
                                for file in ("author_archive.js", "author_read.js", "author_draft.js"))])


def with_score_review(template: str) -> str:
    """Use the same review in portal downloads and the offline batch studio.

    Assemble it before hashing the page. Older signed manifests still need
    the original source frame to reproduce their exact historical files.
    """
    script = (_assets() / "score_notice.js").read_text(encoding="utf-8")
    changes = (
        ('function refresh(){', script + '\nfunction refresh(){'),
        ('  const gaps=feedbackGaps(d);',
         '  const notice=reviewScoreText(d);\n  if(notice&&!correction)correction=notice;\n  const gaps=feedbackGaps(d);'),
        ('<button id="fix"', '<button id="score-fix" type="button" hidden></button>\n<button id="fix"'),
        ('  try{checkDisclosure(item);}', '  if(scoreNotice(item)){refresh();fix("문제 설명");return;}\n  try{checkDisclosure(item);}'),
    )
    for anchor, replacement in changes:
        if template.count(anchor) != 1:
            raise ValueError("편집기의 배점 안내 위치를 확인하세요.")
        template = template.replace(anchor, replacement)
    return template


@lru_cache(maxsize=2)
def render(*, review_points=False) -> bytes:
    template = (_assets() / "editor.html").read_text(encoding="utf-8")
    if review_points:
        template = with_score_review(template)
    examples = json.dumps(_examples(), ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    examples = examples.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    if template.count("@@EXAMPLES@@") != 1 or template.count("@@UTILITIES@@") != 1:
        raise ValueError("수업 편집기 템플릿을 확인하세요.")
    page = template.replace("@@UTILITIES@@", _utilities()).replace("@@EXAMPLES@@", examples)
    for tag in ("style", "script"):
        if page.count(f"<{tag}>") != 1 or page.lower().count(f"</{tag}>") != 1:
            raise ValueError("교수자용 페이지의 인라인 코드를 확인하세요.")
        body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
        page = page.replace(f"@@{tag}@@", "sha256-" + digest, 1)
    return page.encode("utf-8")
