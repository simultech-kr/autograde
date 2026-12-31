"""Transfer instructor-only Python materials into one institutional course.

No staging files, validation jobs, grants or automatic publications. A request
receipt and any lesson markers share the draft transaction and its retention.
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
import re

from . import python_semester as semester
from .assignment_admin import _document
from .instructor_upload import MAX_TERM_SCHEDULE_BYTES
from .platform_auth import new_public_id
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .python_term_archive import WorkbookDrafts, read_archive


def _items(admin, db, course, digest, rows):
    # A second tab or an interrupted connection must not create a second set
    # of copies. Titles are not stable identifiers. Allow deleted rows again
    # only through a new request, never by replaying the original receipt.
    workbook = isinstance(rows, WorkbookDrafts)
    pattern = 'workbook:*' if workbook else f'transfer:*:{digest}:*'
    imported = {r[0].rsplit(':', 1)[1] for r in db.execute("""
        SELECT r.request_key FROM instructor_assignment_create_requests r
        JOIN instructor_assignment_drafts d ON d.course_key=r.course_key AND d.draft_id=r.draft_id
        WHERE r.course_key=? AND r.request_key GLOB ? AND d.deleted_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x
                          WHERE x.course_key=d.course_key AND x.assignment_id=d.published_assignment_id)
    """, (course, pattern))}
    used = (semester._existing(db, course, semester.bank(), admin.demo_sample_id)
            if any(row[3] for row in rows) else set())
    for index, (doc, uploads, _, lesson) in enumerate(rows):
        blocked = ''
        item_key = rows.digests[index] if workbook else f'{index:02}'
        if item_key in imported:
            blocked = ('이 분반에 이미 가져온 과제입니다.' if workbook else '이 파일에서 이미 가져온 과제입니다.')
        elif lesson in used:
            blocked = f'{lesson[:2]}회 실습이 이미 있습니다. 학기 일정을 확인하세요.'
        tests = doc['tests']
        template = doc['mode'] == 'template'
        details = {}
        if workbook:
            details = dict(public_count=sum(t['public'] for t in tests),
                           practice_count=sum(bool(t.get('practice')) for t in tests),
                           negative_score=doc['negative_score'])
        yield dict(index=index, title=doc['title'], lesson=lesson, test_count=len(tests),
                   max_score=10 if template else sum(t['weight'] for t in tests), blocked=blocked,
                   template=template, complete=template or (bool(tests) and len(uploads) == 3),
                   scheduled=bool(doc['opens_at'] or doc['due_at']),
                   requires_deadline=doc['result_policy'] == 'after_deadline', **details)


def _read(admin, course, content):
    admin._require_runtime('python')
    admin._course(course)
    rows = read_archive(content)
    return sha256(content).hexdigest(), rows


def preview(admin, course, content):
    digest, rows = _read(admin, course, content)
    with admin.state._connection() as db:
        db.execute('BEGIN')
        admin._course_transaction(db, course)
        return dict(sha256=digest, available=admin._draft_slots(db, course),
                    items=list(_items(admin, db, course, digest, rows)),
                    **({'workbook': True} if isinstance(rows, WorkbookDrafts) else {}))


def _receipt_rows(db, course, token):
    return db.execute("""
        SELECT d.draft_id, d.published_assignment_id, d.deleted_at, r.document_digest,
               json_extract(d.document_json,'$.title') AS title, x.assignment_id AS removed,
               CASE WHEN a.assignment_id IS NULL THEN json_extract(d.document_json,'$.opens_at')
                    ELSE a.opens_at END AS opens_at,
               CASE WHEN a.assignment_id IS NULL THEN json_extract(d.document_json,'$.due_at')
                    ELSE a.due_at END AS due_at
          FROM instructor_assignment_create_requests r
          JOIN instructor_assignment_drafts d ON d.course_key=r.course_key AND d.draft_id=r.draft_id
          LEFT JOIN bundle_assignment_releases a
            ON a.course_key=d.course_key AND a.assignment_id=d.published_assignment_id
          LEFT JOIN instructor_assignment_deletions x
            ON x.course_key=d.course_key AND x.assignment_id=d.published_assignment_id
         WHERE r.course_key=? AND r.request_key GLOB ?
         ORDER BY r.request_key
    """, (course, f'transfer:{token}:*')).fetchall()


def receipt(admin, course, token):
    admin._require_runtime('python')
    admin._course(course)
    if not isinstance(token, str) or not re.fullmatch('[a-f0-9]{64}', token):
        raise PlatformNotFound()
    with admin.state._connection() as db:
        db.execute('BEGIN')
        admin._course_transaction(db, course)
        records = _receipt_rows(db, course, token)
    if not records:
        raise PlatformNotFound()
    return [None if row['deleted_at'] or row['removed'] else
            dict(title=row['title'], draft_id=row['draft_id'], published=row['published_assignment_id'],
                 opens_at=row['opens_at'], due_at=row['due_at'])
            for row in records]


def _indices(value, count):
    if (isinstance(value, str) and len(value) <= 299
            and re.fullmatch(r'(?:0|[1-9][0-9]?)(?:,(?:0|[1-9][0-9]?))*', value)):
        numbers = [int(n) for n in value.split(',')]
        if len(numbers) == len(set(numbers)) and max(numbers) < count:
            return sorted(numbers)
    raise ValueError('저장할 과제를 한 개 이상 다시 선택하세요.')


_MINUTE = r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}'
_SLOT = re.compile(rf'([0-9]{{1,2}})@({_MINUTE})/({_MINUTE})')


def _schedule(value, indices):
    """Bind every slot to its archive index. Check the clock only after retry lookup."""
    invalid = '선택한 과제와 새 학기 일정이 일치하지 않습니다. 일정을 다시 확인하세요.'
    if not isinstance(value, str) or not 0 < len(value) <= MAX_TERM_SCHEDULE_BYTES or not value.isascii():
        raise ValueError(invalid)
    entries = value.split(',')
    if len(entries) != len(indices):
        raise ValueError(invalid)
    slots = {}
    previous = None
    for index, entry in zip(indices, entries):
        match = _SLOT.fullmatch(entry)
        if not match or match[1] != str(index):
            raise ValueError(invalid)
        try:
            start, due = (datetime.fromisoformat(v).replace(tzinfo=semester.KST) for v in match.group(2, 3))
            if start.year < 1970:
                raise ValueError
        except ValueError:
            raise ValueError(f'{index + 1}번 과제의 수령 시작과 제출 마감을 한국 시간으로 확인하세요.') from None
        if due <= start:
            raise ValueError(f'{index + 1}번 과제의 제출 마감은 수령 시작보다 늦어야 합니다.')
        if previous and start <= previous:
            raise ValueError(f'{index + 1}번 과제의 수령 시작은 앞 과제보다 늦어야 합니다.')
        previous = start
        slots[index] = dict(opens_at=utc_iso(start), due_at=utc_iso(due))
    return slots


def create(admin, course, content, *, creation_key, selection, review_sha256, confirmed, due_at=None, schedule=None):
    if confirmed is not True:
        raise ValueError('저장할 분반과 가져올 과제를 확인해 주세요.')
    admin._validate_creation_key(creation_key)
    digest, rows = _read(admin, course, content)
    if review_sha256 != digest:
        if isinstance(rows, WorkbookDrafts):
            raise ValueError('목록 확인 후 문제 또는 조건이 바뀌었습니다.')
        raise ValueError('목록을 확인한 ZIP과 다릅니다. 파일을 다시 선택하고 과제 목록을 확인하세요.')
    indices = _indices(selection, len(rows))
    delayed = any(rows[i][0]['result_policy'] == 'after_deadline' for i in indices)
    if schedule is not None and due_at is not None:
        raise ValueError('새 학기 일정과 공통 제출 마감 중 하나만 선택하세요.')
    if schedule is None and delayed != (due_at is not None):
        raise ValueError('마감 후 공개 과제를 선택한 경우에만 새 마감을 지정하세요.')
    slots = _schedule(schedule, indices) if schedule is not None else {}
    due = utc_iso(due_at) if due_at is not None else None
    token = sha256(b'term-transfer:' + creation_key.encode('ascii')).hexdigest()
    # Retain the exact original request identity for imports without a schedule.
    request = [digest, indices, due]
    if slots:
        request.append(schedule)
    identity = sha256(json.dumps(request).encode()).hexdigest()
    with admin.state._write() as db:
        admin._course_transaction(db, course)
        prior = _receipt_rows(db, course, token)
        if prior:
            if len(prior) != len(indices) or any(row['document_digest'] != identity for row in prior):
                raise PlatformConflict('이미 처리한 요청입니다. 새 화면에서 가져올 과제를 선택하세요.')
            return token
        if due and due <= utc_iso():
            raise ValueError('새 마감은 현재 시각 이후로 지정하세요.')
        if slots and slots[indices[0]]['opens_at'] <= utc_iso():
            raise ValueError('첫 수령 시작은 현재 시각 이후로 지정하세요.')
        if len(indices) > admin._draft_slots(db, course):
            raise PlatformConflict('초안 저장 공간이 부족합니다. 목록을 다시 확인하고 선택 개수를 줄이세요.')
        items = list(_items(admin, db, course, digest, rows))
        if any(items[i]['blocked'] for i in indices):
            raise PlatformConflict('이미 가져온 과제나 사용 중인 회차가 있습니다. 목록을 다시 확인하세요.')
        for i in indices:
            document, uploads, metadata, lesson = rows[i]
            dates = slots.get(i) or {'opens_at': None, 'due_at': due if items[i]['requires_deadline'] else None}
            doc = _document(document | dates)
            draft_id = new_public_id('draft')
            admin._insert_draft(db, course, draft_id, utc_iso(), f'transfer:{token}:{digest}:{i:02}',
                                identity, doc, uploads, metadata, imported=True)
            if isinstance(rows, WorkbookDrafts):
                # Different workbooks can contain the same problem at different
                # indices. Keep its marker in the same transaction as the draft.
                db.execute('INSERT INTO instructor_assignment_create_requests VALUES (?,?,?,?)',
                           (course, f'workbook:{token}:{rows.digests[i]}', draft_id, identity))
            elif lesson:
                # Preserve schedule membership even when the instructor revised
                # a title. Batch validation independently checks pristine content.
                db.execute('INSERT INTO instructor_assignment_create_requests VALUES (?,?,?,?)',
                           (course, f'semester:{token}:{lesson}', draft_id, identity))
        return token
