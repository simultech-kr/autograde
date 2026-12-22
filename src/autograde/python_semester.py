"""Numbered Python course materials. Never send the lesson dictionary to a student."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from importlib.resources import files
import json
import re

from .assignment_admin import _archive_files, _draft_uploads, practice_examples
from .assignment_documents import starter_readme
from .platform_auth import new_public_id
from .platform_state import PlatformConflict, utc_iso
from .python_lab_export import practice_lesson
from .python_workshop import _lesson_document, _lessons


STEPS = {
    "01-studio": "조건문",
    "02-signal": "반복문",
    "03-route": "리스트",
    "04-votes": "딕셔너리",
    "05-labels": "문자열",
    "06-attendance": "집합",
    "07-ranking": "정렬",
    "08-grid": "이차원 리스트",
    "09-undo": "스택",
    "10-summary": "종합 실습",
}
_PIN = "602439c8cf611e75745d400054e57256c8f4d43694d16b56b1e558350128de4d"
KST = timezone(timedelta(hours=9))


def bank():
    base = {key.removeprefix("python-"): value for key, value in _lessons().items()}
    raw = files("autograde").joinpath("workshops").joinpath("python_semester.json").read_text(encoding="utf-8")
    if sha256(raw.encode()).hexdigest() != _PIN:
        raise ValueError("Python 학기 실습 자료의 버전을 확인하세요.")
    extra = json.loads(raw)
    if base.keys() & extra.keys() or base.keys() | extra.keys() != STEPS.keys():
        raise ValueError("Python 학기 실습 목록을 확인하세요.")
    return base | extra


def lesson(name):
    if name not in STEPS:
        raise ValueError("학기 실습 목록에서 문제를 선택하세요.")
    return bank()[name]


def public_lab(name):
    material = lesson(name)
    doc = _lesson_document(material)
    practice = practice_examples(doc)
    if not practice:
        raise ValueError("학생 연습 예제가 없습니다.")
    return practice_lesson(doc["title"], doc["description"], material["starter.py"], practice)


def semester_members(connection, course, token=None, *, draft_id=None):
    """Trace replacements by the same section and version key, never by a display title.

    Keep the original creation row even after deletion. This is the idempotency
    record and the only stable link between a scheduled lesson and its versions.
    An independent reuse has its own key, even when it copies the same source.
    """
    pattern = "semester:" + (token or "*") + ":*"
    rows = connection.execute("""
        WITH roots AS (
            SELECT r.request_key,r.document_digest,d.draft_id AS root_id,a.assignment_key
            FROM instructor_assignment_create_requests r
            JOIN instructor_assignment_drafts d ON d.draft_id=r.draft_id AND d.course_key=r.course_key
            LEFT JOIN bundle_assignment_releases a
              ON a.assignment_id=d.published_assignment_id AND a.course_key=d.course_key
            WHERE r.course_key=:course AND r.request_key GLOB :pattern
        ), members AS (
            SELECT roots.*,root_id AS draft_id FROM roots
            UNION ALL
            SELECT roots.*,o.draft_id FROM roots
            JOIN instructor_assignment_origins o ON o.assignment_key=roots.assignment_key
            JOIN bundle_assignment_releases src ON src.assignment_id=o.source_assignment_id
              AND src.course_key=:course AND src.assignment_key=roots.assignment_key
            WHERE o.draft_id<>roots.root_id
        )
        SELECT m.request_key,m.document_digest,m.root_id,d.draft_id,d.published_assignment_id,
               json_extract(d.document_json,'$.title') AS title,
               CASE WHEN a.assignment_id IS NULL THEN json_extract(d.document_json,'$.opens_at')
                    ELSE a.opens_at END AS opens_at,
               CASE WHEN a.assignment_id IS NULL THEN json_extract(d.document_json,'$.due_at')
                    ELSE a.due_at END AS due_at,
               d.deleted_at IS NOT NULL OR gone.assignment_id IS NOT NULL AS removed
        FROM members m
        JOIN instructor_assignment_drafts d ON d.draft_id=m.draft_id AND d.course_key=:course
        LEFT JOIN bundle_assignment_releases a ON a.assignment_id=d.published_assignment_id AND a.course_key=d.course_key
        LEFT JOIN instructor_assignment_deletions gone ON gone.assignment_id=d.published_assignment_id
          AND gone.course_key=d.course_key
        WHERE (:draft IS NULL OR d.draft_id=:draft)
          AND (d.published_assignment_id IS NULL OR a.assignment_key=m.assignment_key)
        ORDER BY m.request_key,removed,
                 CASE WHEN a.active=1 AND a.ready=1 THEN 0 WHEN d.published_assignment_id IS NULL THEN 1 ELSE 2 END,
                 COALESCE(a.created_at,d.created_at) DESC,d.rowid DESC
    """, {"course": course, "pattern": pattern, "draft": draft_id})
    return [dict(row, lesson=row["request_key"].rsplit(":", 1)[1]) for row in rows]


def _selection(db, course, token=None):
    # One receipt per requested lesson, even while several replacement drafts
    # are being edited. A tombstone prevents a retry recreating a removed item.
    selected = {}
    for row in semester_members(db, course, token):
        selected.setdefault(row["request_key"], row)
    return list(selected.values())


def _existing(db, course, data, demo_sample_id):
    # A teacher may have already imported a ZIP or started a single example.
    # Match its title and all three source hashes. A coincidental title alone
    # must not hide a different exercise.
    used = {r["request_key"].rsplit(":", 1)[1] for r in _selection(db, course) if not r["removed"]}
    known = {(material["README.md"].splitlines()[0].removeprefix("# "),
              *(sha256(material[key + ".py"].encode()).hexdigest() for key in ("starter", "solution", "negative"))): name
             for name, material in data.items()}
    rows = db.execute("""
        SELECT json_extract(d.document_json,'$.title'),
               CASE WHEN json_valid(st.metadata_json) THEN json_extract(st.metadata_json,'$.source_sha256') END,
               CASE WHEN json_valid(sol.metadata_json) THEN json_extract(sol.metadata_json,'$.source_sha256') END,
               CASE WHEN json_valid(neg.metadata_json) THEN json_extract(neg.metadata_json,'$.source_sha256') END
        FROM instructor_assignment_drafts d
        JOIN instructor_assignment_uploads st ON st.draft_id=d.draft_id AND st.role='starter'
        JOIN instructor_assignment_uploads sol ON sol.draft_id=d.draft_id AND sol.role='solution'
        JOIN instructor_assignment_uploads neg ON neg.draft_id=d.draft_id AND neg.role='negative'
        WHERE d.course_key=? AND d.deleted_at IS NULL AND json_extract(d.document_json,'$.language')='python'
          AND (? IS NULL OR d.published_assignment_id IS NOT ?)
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions WHERE assignment_id=d.published_assignment_id)
    """, (course, demo_sample_id, demo_sample_id))
    for row in rows:
        if tuple(row) in known:
            used.add(known[tuple(row)])
    return used


def choices(admin, course):
    data = bank()
    with admin.state._connection() as db:
        db.execute("BEGIN")
        used = _existing(db, course, data, admin.demo_sample_id)
    return [dict(name=name, topic=topic, title=data[name]["README.md"].splitlines()[0].removeprefix("# "),
                 used=name in used) for name, topic in STEPS.items()]


def receipt(admin, course, token, *, with_dates=False):
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token):
        return []
    with admin.state._connection() as db:
        return [dict(number=row["request_key"].rsplit(":", 1)[1][:2], title=row["title"],
                     draft_id=row["draft_id"], published=row["published_assignment_id"],
                     **({"opens_at": row["opens_at"], "due_at": row["due_at"]} if with_dates else {}))
                for row in _selection(db, course, token) if not row["removed"]]


def _ordered(selected):
    if (not isinstance(selected, (list, tuple)) or not 1 <= len(selected) <= len(STEPS)
            or any(not isinstance(k, str) or k not in STEPS for k in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("학기 실습을 한 개 이상 선택하세요.")
    return [k for k in STEPS if k in selected]


def _slot(name, values):
    try:
        if (not isinstance(values, (list, tuple)) or len(values) != 2
                or not all(isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", v)
                           for v in values)):
            raise ValueError
        start, due = (datetime.fromisoformat(v).replace(tzinfo=KST) for v in values)
        if start.year < 1970:
            raise ValueError
    except ValueError:
        raise ValueError(f"{name[:2]}회 수령 시작과 제출 마감을 한국 시간으로 모두 입력하세요.") from None
    if due <= start:
        raise ValueError(f"{name[:2]}회 제출 마감은 수령 시작보다 늦어야 합니다.")
    return start, due


def weekly_plan(selected, start, due):
    """Preview in Korean wall time. Only selected lessons consume a week."""
    names = _ordered(selected)
    first = _slot(names[0], (start, due))
    if utc_iso(first[1]) <= utc_iso():
        raise ValueError("첫 제출 마감은 현재 시각 이후로 지정하세요.")
    try:
        return {name: tuple((value + timedelta(weeks=i)).isoformat(timespec="minutes")[:16] for value in first)
                for i, name in enumerate(names)}
    except OverflowError:
        raise ValueError("마지막 실습까지 날짜를 계산할 수 있도록 첫 주의 연도를 확인하세요.") from None


def _schedule(names, schedule):
    if not isinstance(schedule, dict) or set(schedule) != set(names):
        raise ValueError("선택한 실습의 일정을 빠짐없이 확인하세요.")
    result, previous = {}, None
    for name in names:
        start, due = _slot(name, schedule[name])
        if previous and start <= previous:
            raise ValueError(f"{name[:2]}회 수령 시작은 앞 실습의 수령 시작보다 늦어야 합니다.")
        previous = start
        result[name] = dict(opens_at=utc_iso(start), due_at=utc_iso(due))
    return result


def _original(material, dates):
    doc = _lesson_document(material)
    doc.update(dates)
    archives = {role: _archive_files({"main.py": material[role + ".py"].encode(),
                                     **({"README.md": starter_readme(doc).encode()} if role == "starter" else {})})
                for role in ("starter", "negative", "solution")}
    return doc, archives, _draft_uploads(archives, "python")


def create(admin, course, creation_key, selected, *, schedule=None):
    """All selected lessons or none. Never update, validate or publish existing assignments."""
    admin._require_runtime("python")
    admin._course(course)
    admin._validate_creation_key(creation_key)
    names = _ordered(selected)
    dates = {} if schedule is None else _schedule(names, schedule)
    token = sha256(creation_key.encode("ascii")).hexdigest()
    data = bank()
    identity = {k: data[k] for k in names}
    # Preserve the identity of old unscheduled requests, including delayed retries.
    if dates:
        identity = {"lessons": identity, "schedule": dates}
    digest = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    ready = {name: _original(data[name], dates.get(name, {})) for name in names}
    with admin.state._write() as db:
        admin._course_transaction(db, course)
        prior = _selection(db, course, token)
        if prior:
            if (len(prior) != len(names) or any(r["document_digest"] != digest or r["removed"] for r in prior)):
                raise PlatformConflict("이미 처리된 실습 선택이 달라졌습니다. 새 과제 등록에서 다시 선택하세요.")
            return token
        now = utc_iso()
        for name, slot in dates.items():
            if slot["due_at"] <= now:
                raise ValueError(f"{name[:2]}회 제출 마감은 현재 시각 이후로 지정하세요.")
        if _existing(db, course, data, admin.demo_sample_id).intersection(names):
            raise PlatformConflict("이미 등록한 실습이 있습니다. 이번에는 저장하지 않았습니다. 목록을 새로고침하세요.")
        for name, (doc, archives, metadata) in ready.items():
            admin._insert_draft(db, course, new_public_id("draft"), utc_iso(),
                                f"semester:{token}:{name}", digest, doc, archives, metadata)
    return token


def _validation_options(admin, db, course):
    """Only pristine, explicitly selected catalog drafts may use the batch shortcut."""
    admin._course_transaction(db, course)
    materials = bank()
    now = utc_iso()
    result = []
    for member in semester_members(db, course):
        name, draft_id = member["lesson"], member["draft_id"]
        if (name not in STEPS or member["removed"] or member["published_assignment_id"]
                or member["root_id"] != draft_id or (member["due_at"] and member["due_at"] <= now)):
            continue
        row = admin._row(db, course, draft_id)
        if row["revision"] != 1:
            continue
        job = db.execute("""
            SELECT job_id,status FROM instructor_assignment_jobs
            WHERE course_key=? AND draft_id=? AND revision=1 ORDER BY rowid DESC LIMIT 1
        """, (course, draft_id)).fetchone()
        if job and job["status"] not in ("failed", "interrupted"):
            if job["status"] != "succeeded" or not admin.outdated_validations(course, [draft_id], _connection=db):
                continue
        dates = {key: member[key] for key in ("opens_at", "due_at")}
        doc, archives, metadata = _original(materials[name], dates)
        if json.loads(row["document_json"]) != doc:
            continue
        # Validate both files and metadata against regenerated built-ins. Never
        # trust a label, revision counter, or digest submitted by the browser.
        uploads = db.execute("""
            SELECT role,archive,metadata_json FROM instructor_assignment_uploads WHERE draft_id=?
        """, (draft_id,)).fetchall()
        try:
            matches = len(uploads) == len(archives) and all(
                u["role"] in archives and u["archive"] == archives[u["role"]]
                and json.loads(u["metadata_json"]) == metadata[u["role"]] for u in uploads)
        except (TypeError, ValueError, RecursionError):
            matches = False
        if not matches:
            continue
        identity = [course, name, draft_id, admin.runner_image, doc, metadata, list(job) if job else None]
        token = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        result.append(dict(name=name, draft_id=draft_id, token=token, title=doc["title"],
                           negative_score=doc["negative_score"], tests=len(doc["tests"]), **dates))
    return sorted(result, key=lambda item: item["name"])


def validation_options(admin, course):
    admin._require_runtime("python")
    admin._course(course)
    with admin.state._connection() as db:
        db.execute("BEGIN")
        return _validation_options(admin, db, course)


def queue_validations(admin, course, selection, *, confirmed=False):
    """Commit all requested checks together. Never publish a draft from this operation."""
    if confirmed is not True:
        raise ValueError("선택한 실습의 정답·오답 코드와 예상 점수를 확인해 주세요.")
    if (not isinstance(selection, dict) or not selection or not selection.keys() <= STEPS.keys()
            or any(not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value)
                   for value in selection.values())):
        raise ValueError("검증할 기본 실습을 한 개 이상 선택하세요.")
    admin._require_runtime("python")
    admin._course(course)
    with admin.state._write() as db:
        eligible = {item["name"]: item for item in _validation_options(admin, db, course)}
        if any(name not in eligible or eligible[name]["token"] != token for name, token in selection.items()):
            raise PlatformConflict("일정, 자료 또는 검증 상태가 바뀌었습니다. 최신 목록을 확인한 뒤 다시 선택하세요.")
        for name in sorted(selection):
            admin._queue_check(db, course, eligible[name]["draft_id"], 1)
    admin._wake.set()
    return len(selection)
