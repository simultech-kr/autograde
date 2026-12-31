"""Instructor-published Excel grades with atomic, course-scoped snapshots.

Uploaded workbooks are parsed in memory. SQLite stores bounded scalar values;
students only receive their own row of the current published snapshot.
"""
from __future__ import annotations

import hashlib
import json
import secrets

from .gradebook_excel import parse_workbook
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_privacy import StudentPrivacy

SCHEMA = '''
CREATE TABLE IF NOT EXISTS course_gradebooks (
 draft_id TEXT PRIMARY KEY,
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 title TEXT NOT NULL, filename TEXT NOT NULL, sheet_name TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('draft','published','superseded','hidden')),
 revision INTEGER NOT NULL DEFAULT 1, base_revision INTEGER NOT NULL,
 version INTEGER NOT NULL DEFAULT 0, columns_json TEXT NOT NULL, selected_json TEXT NOT NULL,
 created_at TEXT NOT NULL, published_at TEXT,
 UNIQUE(course_key,draft_id)
);
CREATE TABLE IF NOT EXISTS course_gradebook_rows (
 course_key TEXT NOT NULL REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 draft_id TEXT NOT NULL, student_key TEXT NOT NULL,
 student_id INTEGER REFERENCES platform_students(id) ON DELETE CASCADE,
 source_row INTEGER NOT NULL, values_json TEXT NOT NULL,
 PRIMARY KEY(draft_id,student_key),
 FOREIGN KEY(course_key,draft_id) REFERENCES course_gradebooks(course_key,draft_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS course_gradebook_state (
 course_key TEXT PRIMARY KEY REFERENCES admin_courses(course_key) ON DELETE CASCADE,
 publication_id TEXT, revision INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 0,
 FOREIGN KEY(course_key,publication_id) REFERENCES course_gradebooks(course_key,draft_id)
);
CREATE INDEX IF NOT EXISTS course_gradebook_student ON course_gradebook_rows(course_key,student_id,draft_id);
'''


def initialize(state):
    with state._write() as db:
        for statement in SCHEMA.split(';'):
            if statement.strip():
                db.execute(statement)
        # Runtime modules can be initialized after the course service. New
        # tables must still honor completed course deletion/privacy closure.
        from .course_deletion import initialize as deletion_fence
        from .course_privacy_archive import initialize as privacy_fence
        deletion_fence(state, db)
        privacy_fence(state, db)


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _text(value, field, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f'{field}은 제어 문자 없이 1~{limit}자로 입력하세요.')
    return value.strip()


def _course(db, key, *, writable=False):
    row = db.execute('SELECT status FROM admin_courses WHERE course_key=?', (key,)).fetchone()
    if row is None:
        raise PlatformNotFound('수업을 찾을 수 없습니다.')
    if writable and row['status'] == 'archived':
        raise PlatformConflict('보관된 수업에는 성적표를 등록하거나 변경할 수 없습니다.')
    return row


def _roster(db, course):
    return {row['student_key']: row['student_id'] for row in db.execute('''
        SELECT s.student_key,s.id student_id FROM platform_enrollments e
        JOIN platform_students s ON s.id=e.student_id
        WHERE e.course_key=? AND e.active=1 AND s.active=1''', (course,))}


def _book(db, course, draft):
    row = db.execute('SELECT * FROM course_gradebooks WHERE course_key=? AND draft_id=?', (course, draft)).fetchone()
    if row is None:
        raise PlatformNotFound('이 수업의 성적표를 찾을 수 없습니다.')
    return row


def _revision(book, revision):
    if type(revision) is not int or revision != book['revision']:
        raise PlatformConflict('다른 화면에서 성적표가 변경되었습니다. 새로고침 후 다시 확인하세요.')


def _review_identity(book, roster, rows):
    # A reset can reuse the same student key, and a cascading deletion can
    # remove an imported row without changing the draft revision.
    digest = hashlib.sha256()
    digest.update(_json([book['course_key'], book['draft_id'], book['revision'], book['title'],
                         book['columns_json'], sorted(roster.items())]).encode())
    for row in rows:
        digest.update(_json([row['student_key'], row['student_id'], row['source_row'],
                             row['values_json']]).encode())
    return digest.hexdigest()


def _book_columns(book):
    """Read version-local metadata without inheriting it through an old semester merge."""
    columns = json.loads(book['columns_json'])
    # Older versions copy unknown attributes when combining the last publication
    # with current semester scores. Such a copy does not describe the new book.
    if (book['filename'] == '학기 과제 정산' and book['base_revision'] >= 0
            and isinstance(columns, list) and columns and isinstance(columns[0], dict)
            and any(isinstance(c, dict) and c.get('origin') == 'semester_total'
                    and isinstance(c.get('semester_review'), dict) for c in columns)):
        first = columns[0]
        owner = first.get('_published_draft')
        marker = first.get('_restore')
        # Restored sheets never have a semester binding of their own. Only a
        # version-only publication tag, never a pending restore, can be copied.
        published_tag = isinstance(marker, dict) and set(marker) == {'version'}
        if ((owner is not None and owner != book['draft_id'] and (marker is None or published_tag))
                or (owner is None and published_tag)):
            first.pop('_published_draft', None)
            first.pop('_published_rows', None)
            first.pop('_restore', None)
    return columns


def _restorable(db, course, book, roster):
    """Project exactly what each student could see, preserving the original recipients."""
    if book['status'] not in ('hidden', 'superseded') or not book['published_at'] or not book['version']:
        raise PlatformConflict('공개를 중지한 성적표 또는 이전 공개본만 초안으로 복원할 수 있습니다.')
    invalid = '이전 공개본의 항목이나 학생 행이 불완전합니다. 원본 성적표를 확인해 주세요.'
    columns = _book_columns(book)
    keys = json.loads(book['selected_json'])
    if (not isinstance(columns, list) or not isinstance(keys, list) or not keys
            or not all(isinstance(k, str) for k in keys) or len(set(keys)) != len(keys)
            or any(not isinstance(c, dict) or not isinstance(c.get('key'), str)
                   or not isinstance(c.get('label'), str) for c in columns)):
        raise PlatformConflict(invalid)
    # Never inherit semester-review bindings or private columns. These scores
    # are historical values, not a request to re-run a semester calculation.
    visible = [dict(key=c['key'], label=c['label']) for c in columns if c['key'] in keys]
    if [c['key'] for c in visible] != keys:
        raise PlatformConflict(invalid)
    rows = []
    for row in db.execute('''SELECT student_key,student_id,source_row,values_json FROM course_gradebook_rows
                             WHERE course_key=? AND draft_id=? ORDER BY source_row''', (course, book['draft_id'])):
        key = row['student_key']
        if row['student_id'] is None or roster.get(key) != row['student_id']:
            raise PlatformConflict('이전 공개본의 학생 계정과 현재 수강 명단이 일치하지 않습니다. 학번과 수강 상태를 확인하세요.')
        values = json.loads(row['values_json'])
        if not isinstance(values, dict) or not all(k in values for k in keys):
            raise PlatformConflict(invalid)
        rows.append(dict(student_key=key, student_id=row['student_id'], source_row=row['source_row'], matched=True,
                         values={k: values[k] for k in keys}))
    # Older publications predate the count. For new publications this detects
    # a student deletion even if it also cascaded into the historical rows.
    if not rows or columns[0].get('_published_rows', len(rows)) != len(rows):
        raise PlatformConflict(invalid)
    binding = dict(draft_id=book['draft_id'], version=book['version'], revision=book['revision'],
                   count=len(rows), roster=hashlib.sha256(_json(sorted(roster.items())).encode()).hexdigest())
    visible[0]['_restore'] = binding
    return dict(sheet_name='공개 항목', columns=visible, rows=rows, selected_columns=keys)


class CourseGradebook:
    def __init__(self, state):
        self.state = state
        initialize(state)

    @staticmethod
    def _review(db, course, draft, *, include_rows=True, include_ids=False):
        book = _book(db, course, draft)
        roster = _roster(db, course)
        value_field = 'values_json' if include_rows else 'NULL AS values_json'
        rows = [dict(row) for row in db.execute('SELECT student_key,student_id,source_row,' + value_field + ' '
                'FROM course_gradebook_rows WHERE course_key=? AND draft_id=? ORDER BY source_row', (course, draft))]
        columns = _book_columns(book)
        restoration = None
        if columns:
            columns[0].pop('_published_rows', None)
            columns[0].pop('_published_draft', None)
            restoration = columns[0].pop('_restore', None)
        # Fresh imports may match a later enrollment. An old grade belongs to
        # its original account even when the same student number is reused.
        pinned = book['status'] != 'draft' or restoration is not None
        present = {row['student_key'] for row in rows if row['student_key'] in roster
                   and (not pinned or row['student_id'] == roster[row['student_key']])}
        unknown = [row['student_key'] for row in rows if row['student_key'] not in present]
        result = {key: book[key] for key in ('draft_id', 'course_key', 'title', 'filename', 'sheet_name', 'status',
                                             'revision', 'version', 'created_at', 'published_at')}
        result.update(columns=columns, selected_columns=json.loads(book['selected_json']),
                      student_count=len(rows), matched_count=len(rows) - len(unknown), unmatched_keys=unknown,
                      missing_student_count=sum(key not in present for key in roster))
        if restoration:
            result['restored_from_version'] = restoration['version']
        if include_rows:
            for column in result['columns']:
                if 'semester_review' in column:
                    result['semester_review'] = column['semester_review']
            if book['status'] == 'draft':
                result['review_id'] = _review_identity(book, roster, rows)
            result['rows'] = [{'student_key': row['student_key'], 'source_row': row['source_row'],
                              **({'student_id': row['student_id']} if include_ids else {}),
                              'values': json.loads(row['values_json']), 'matched': row['student_key'] in present}
                             for row in rows]
        return result

    def import_workbook(self, course_key, data, filename, *, orientation='rows', sheet_name='', student_column='학번', title='교수자 등록 점수'):
        title = _text(title, '성적표 제목')
        # Keep only a display basename, never a caller-provided filesystem path.
        filename = _text(filename, '파일 이름', 255).replace('\\', '/').rsplit('/', 1)[-1]
        parsed = parse_workbook(data, filename, orientation=orientation, sheet_name=sheet_name, student_column=student_column)
        with self.state._write() as db:
            state = self._writable(db, course_key)
            return self._store_draft(db, course_key, state, title, filename, parsed)

    def restore_draft(self, course_key, draft_id, revision):
        """Copy a previous publication into a private draft without switching the public pointer."""
        with self.state._write() as db:
            state = self._writable(db, course_key)
            book = _book(db, course_key, draft_id)
            _revision(book, revision)
            snapshot = _restorable(db, course_key, book, _roster(db, course_key))
            return self._store_draft(db, course_key, state, book['title'], f"공개본 v{book['version']} 복원", snapshot,
                                     restored=True)

    @staticmethod
    def _writable(db, course):
        _course(db, course, writable=True)
        db.execute('INSERT OR IGNORE INTO course_gradebook_state(course_key) VALUES(?)', (course,))
        return db.execute('SELECT * FROM course_gradebook_state WHERE course_key=?', (course,)).fetchone()

    def _store_draft(self, db, course, state, title, filename, parsed, *, restored=False):
        draft = 'gbook_' + secrets.token_urlsafe(18)
        roster = _roster(db, course)
        # Pre-restoration servers cannot enforce the identity binding. Reserve
        # the negative range so their ordinary revision check always refuses
        # to publish a pending restoration after rollback or backup recovery.
        base_revision = -1 - state['revision'] if restored else state['revision']
        db.execute('''INSERT INTO course_gradebooks(draft_id,course_key,title,filename,sheet_name,status,
            base_revision,columns_json,selected_json,created_at) VALUES(?,?,?,?,?,'draft',?,?,?,?)''',
            (draft, course, title, filename, parsed['sheet_name'], base_revision, _json(parsed['columns']),
             _json(parsed.get('selected_columns', [])), utc_iso()))
        db.executemany('INSERT INTO course_gradebook_rows(course_key,draft_id,student_key,student_id,source_row,values_json) VALUES(?,?,?,?,?,?)',
            [(course, draft, row['student_key'], roster.get(row['student_key']), row['source_row'], _json(row['values']))
             for row in parsed['rows']])
        return self._review(db, course, draft)

    @staticmethod
    def _semester_source(db, course, source):
        from .semester_results import _semester_report, assignment_catalog_id, select_assignments
        changed = '검토 후 제출·점수·과제 또는 수강 명단이 변경되었습니다. 학기 정산에서 다시 반영하세요.'
        try:
            report = _semester_report(db, course, policy=source['policy'])
            catalog = [a['assignment_key'] for a in report['assignments']]
            catalog_id = assignment_catalog_id(report)
            if source['keys'] is not None:
                if source.get('catalog', catalog_id) != catalog_id:
                    raise PlatformConflict(changed)
                report = select_assignments(report, source['keys'])
        except ValueError as exc:
            raise PlatformConflict(changed) from exc
        if report['snapshot_id'] != source['snapshot']:
            raise PlatformConflict(changed)
        if any(cell['score'] is not None and cell['state'] != 'published'
               for s in report['students'] if s['active'] for cell in s['cells']):
            raise PlatformConflict('학생에게 아직 공개하지 않은 점수가 있습니다. 먼저 과제 결과를 공개하거나 공개 최고점을 선택하세요.')
        return dict(report, all_assignment_keys=catalog, catalog_id=catalog_id)

    def draft_semester(self, course_key, *, policy, mode, assignment_keys, expected_snapshot):
        """Build a private draft from server records inside one write transaction."""
        from .semester_gradebook import merge_scores
        from .semester_results import SEMESTER_POLICIES
        source = dict(policy=policy, mode=mode, snapshot=expected_snapshot, keys=assignment_keys)
        with self.state._write() as db:
            state = self._writable(db, course_key)
            report = self._semester_source(db, course_key, source)
            previous = (self._review(db, course_key, state['publication_id'], include_ids=True)
                        if state['publication_id'] else None)
            merged = merge_scores(report, previous, mode=mode)
            active = [s for s in report['students'] if s['active']]
            selected = {a['assignment_key'] for a in report['assignments']}
            mask = sum(1 << i for i, key in enumerate(report['all_assignment_keys']) if key in selected)
            differences = []
            for i, assignment in enumerate(report['assignments']):
                mismatches = sum(cell['score'] is not None and
                                 (bool(cell.get('basis_changes')) or cell['max_score'] != assignment['max_score'])
                                 for cell in (s['cells'][i] for s in active))
                if mismatches:
                    differences.append([assignment['title'], mismatches])
            source.update(added=merged['added_labels'], updated=merged['updated_labels'],
                          titles=[a['title'] for a in report['assignments']], differences=differences,
                          catalog=report['catalog_id'], mask=format(mask, 'x'),
                          blank=sum(s['total'] is None for s in active),
                          pending=sum(s['prior_pending_count'] + s['review_count'] for s in active),
                          previous=previous['version'] if previous else None)
            # Keep exactly one review binding. The other generated columns retain
            # their provenance so future updates cannot replace manual columns.
            scope = sorted(selected)
            for column in merged['columns']:
                column.pop('semester_review', None)
                if column.get('origin') == 'semester_total' and column['assignment_keys'] == scope:
                    column['semester_review'] = source
            merged['sheet_name'] = SEMESTER_POLICIES[policy]
            return self._store_draft(db, course_key, state, merged['title'], '학기 과제 정산', merged)

    def review(self, course_key, draft_id):
        with self.state._connection() as db:
            db.execute('BEGIN')
            _course(db, course_key)
            return self._review(db, course_key, draft_id)

    def current_for_instructor(self, course_key):
        """Read the actual public snapshot for a replacement comparison."""
        with self.state._connection() as db:
            db.execute('BEGIN')
            _course(db, course_key)
            current = db.execute('SELECT publication_id FROM course_gradebook_state WHERE course_key=?',
                                 (course_key,)).fetchone()
            if current is None or current['publication_id'] is None:
                return None
            return self._review(db, course_key, current['publication_id'])

    def list_for_instructor(self, course_key):
        with self.state._connection() as db:
            db.execute('BEGIN')
            _course(db, course_key)
            ids = [row[0] for row in db.execute('SELECT draft_id FROM course_gradebooks WHERE course_key=? ORDER BY created_at DESC,rowid DESC', (course_key,))]
            return [self._review(db, course_key, draft, include_rows=False) for draft in ids]

    def publish(self, course_key, draft_id, revision, *, selected_columns=None, reviewed_id=None):
        with self.state._write() as db:
            _course(db, course_key, writable=True)
            book = _book(db, course_key, draft_id)
            _revision(book, revision)
            if book['status'] != 'draft':
                raise PlatformConflict('초안 성적표만 공개할 수 있습니다.')
            state = db.execute('SELECT * FROM course_gradebook_state WHERE course_key=?', (course_key,)).fetchone()
            columns = _book_columns(book)
            source = next((c['semester_review'] for c in columns if 'semester_review' in c), None)
            restoration = columns[0].get('_restore') if columns else None
            if restoration is not None or book['base_revision'] < 0:
                if (not isinstance(restoration, dict) or not restoration.get('draft_id')
                        or source is not None or book['base_revision'] != -1 - state['revision']):
                    raise PlatformConflict('복원 초안을 만든 뒤 공개 상태가 변경되었습니다. 이전 공개본에서 다시 초안을 만들어 주세요.')
            elif state['revision'] != book['base_revision']:
                if source:
                    raise PlatformConflict('기준 성적표가 변경되었습니다. 학기 정산에서 최신 공개본에 다시 반영하세요.')
                raise PlatformConflict('이 초안을 만든 뒤 다른 성적표가 공개되거나 비공개로 변경되었습니다. 최신 엑셀을 다시 올려 주세요.')
            if source:
                self._semester_source(db, course_key, source)
            keys = [column['key'] for column in columns]
            defaults = json.loads(book['selected_json']) if source else keys
            selected = defaults if selected_columns is None else selected_columns
            if not isinstance(selected, (list, tuple)) or not selected or any(not isinstance(key, str) for key in selected) or len(set(selected)) != len(selected) or any(key not in keys for key in selected):
                raise ValueError('학생에게 공개할 점수 항목을 1개 이상 선택하세요.')
            review = self._review(db, course_key, draft_id, include_ids=bool(restoration))
            if reviewed_id is not None and review['review_id'] != reviewed_id:
                raise PlatformConflict('검토 후 수강 명단이나 성적표 내용이 바뀌었습니다. 학생 공개 내용을 다시 확인하세요.')
            if review['unmatched_keys']:
                raise PlatformConflict('수강 명단과 연결되지 않은 학번이 있습니다. 명단이나 엑셀을 수정한 뒤 다시 확인하세요.')
            if not review['student_count']:
                raise PlatformConflict('공개할 학생 행이 없습니다. 엑셀을 다시 올려 주세요.')
            roster = _roster(db, course_key)
            if restoration:
                original = _book(db, course_key, restoration['draft_id'])
                snapshot = _restorable(db, course_key, original, roster)
                if (book['title'] != original['title'] or columns != snapshot['columns']
                        or review['selected_columns'] != snapshot['selected_columns']
                        or review['rows'] != snapshot['rows']):
                    raise PlatformConflict('복원 이후 수강 명단이나 성적표가 변경되었습니다. 이전 공개본에서 다시 초안을 만들어 주세요.')
                columns[0]['_restore'] = {'version': restoration['version']}
            columns[0]['_published_rows'] = review['student_count']
            columns[0]['_published_draft'] = draft_id
            # Resolve identifiers at publication, then permanently pin the
            # published values to those student identities, not a future key.
            db.executemany('UPDATE course_gradebook_rows SET student_id=? WHERE course_key=? AND draft_id=? AND student_key=?',
                           [(roster[row['student_key']], course_key, draft_id, row['student_key']) for row in review['rows']])
            if state['publication_id']:
                db.execute("UPDATE course_gradebooks SET status='superseded',revision=revision+1 WHERE course_key=? AND draft_id=?", (course_key, state['publication_id']))
            now, version = utc_iso(), state['version'] + 1
            db.execute("UPDATE course_gradebooks SET status='published',revision=revision+1,version=?,base_revision=?,columns_json=?,selected_json=?,published_at=? WHERE course_key=? AND draft_id=?",
                       (version, state['revision'], _json(columns), _json([key for key in keys if key in selected]), now, course_key, draft_id))
            db.execute('UPDATE course_gradebook_state SET publication_id=?,revision=revision+1,version=? WHERE course_key=?',
                       (draft_id, version, course_key))
            return self._review(db, course_key, draft_id)

    def hide(self, course_key, draft_id, revision):
        with self.state._write() as db:
            _course(db, course_key, writable=True)
            book = _book(db, course_key, draft_id)
            _revision(book, revision)
            state = db.execute('SELECT * FROM course_gradebook_state WHERE course_key=?', (course_key,)).fetchone()
            if book['status'] != 'published' or state['publication_id'] != draft_id:
                raise PlatformConflict('현재 공개 중인 성적표만 비공개로 바꿀 수 있습니다.')
            db.execute("UPDATE course_gradebooks SET status='hidden',revision=revision+1 WHERE course_key=? AND draft_id=?", (course_key, draft_id))
            db.execute('UPDATE course_gradebook_state SET publication_id=NULL,revision=revision+1 WHERE course_key=?', (course_key,))
            return self._review(db, course_key, draft_id)

    def delete_draft(self, course_key, draft_id, revision):
        with self.state._write() as db:
            _course(db, course_key, writable=True)
            book = _book(db, course_key, draft_id)
            _revision(book, revision)
            if book['status'] != 'draft':
                raise PlatformConflict('공개 이력이 있는 성적표는 초안 삭제로 지울 수 없습니다. 현재 공개본은 비공개로 바꿀 수 있습니다.')
            db.execute('DELETE FROM course_gradebooks WHERE course_key=? AND draft_id=?', (course_key, draft_id))

    def student_view(self, course_key, credential, *, member_verifier=None):
        with self.state._connection() as db:
            db.execute('BEGIN')
            if credential.course_key != course_key:
                raise PlatformAccessDenied('이 수업의 인증으로 다시 로그인하세요.')
            StudentPrivacy._authenticate(db, credential, member_verifier)
            row = db.execute('''SELECT b.draft_id,b.title,b.published_at,b.version,b.columns_json,b.selected_json,r.values_json
                FROM course_gradebook_state current JOIN course_gradebooks b
                  ON b.course_key=current.course_key AND b.draft_id=current.publication_id AND b.status='published'
                JOIN course_gradebook_rows r ON r.course_key=b.course_key AND r.draft_id=b.draft_id
                WHERE b.course_key=? AND r.student_id=? AND r.student_key=?''',
                (course_key, credential.student_id, credential.student_key)).fetchone()
            if row is None:
                return None
            values, selected = json.loads(row['values_json']), set(json.loads(row['selected_json']))
            return {'publication_id': row['draft_id'], 'title': row['title'], 'published_at': row['published_at'],
                    'version': row['version'], 'items': [{'key': column['key'], 'label': column['label'], 'value': values.get(column['key'])}
                        for column in json.loads(row['columns_json']) if column['key'] in selected]}
