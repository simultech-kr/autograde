"""Personal Python lab reports. Opt-in per release, separate from code receipts.

Only instructor-approved templates and student-owned Git snapshots live here.
A save is not a submission. Published scores are projected on read and never
copied into the repository, so a withdrawn score cannot leak through an export.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import tarfile
from types import SimpleNamespace

from . import report_git
from .assignment_documents import unique_document_fields
from .platform_bundle import BundleError
from .platform_service import PlatformAPIError, PlatformBinaryResponse
from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .student_deadlines import effective_due
from .student_portal_data import _owned_query


_DEFAULTS = (
    ('purpose', '실험 목적', '이번 실습에서 확인하고 싶은 내용을 한 문장으로 적으세요.', True),
    ('prediction', '결과 예측', '실행 전에 예상한 출력과 그 이유를 적으세요.', False),
    ('experiment', '코드와 실행 결과', '어떤 입력을 사용했고 어떤 결과가 나왔나요? 코드나 실행 기록을 연결하세요.', True),
    ('analysis', '결과 해석', '예상과 실제 결과의 차이를 코드와 연결해 설명하세요.', True),
    ('reflection', '학습 회고', '다음 실험에서 바꿔 볼 조건은 무엇인가요?', False),
)
_MAX_HISTORY = 100
_MAX_REVISIONS = 1500
_MAX_REPOSITORY = 16 * 1024 * 1024
API = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/assignments/([A-Za-z0-9_-]{1,256})/report')


def initialize(db):
    report_git.initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS lab_report_templates (
        course_key TEXT NOT NULL, assignment_id TEXT NOT NULL, release_id TEXT NOT NULL,
        version INTEGER NOT NULL, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
        blocks_json TEXT NOT NULL, actor TEXT NOT NULL, changed_at TEXT NOT NULL,
        PRIMARY KEY(course_key,assignment_id,release_id,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS lab_report_revisions (
        course_key TEXT NOT NULL, assignment_id TEXT NOT NULL, release_id TEXT NOT NULL,
        student_id INTEGER NOT NULL REFERENCES platform_students(id),
        version INTEGER NOT NULL, template_version INTEGER NOT NULL,
        scope TEXT NOT NULL, commit_id TEXT NOT NULL, saved_at TEXT NOT NULL,
        content_id TEXT NOT NULL,
        PRIMARY KEY(course_key,assignment_id,release_id,student_id,version),
        UNIQUE(scope,commit_id))""")


def _json(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False, sort_keys=True)


def _validate_text(value, size, *, required=False, multiline=False):
    if not isinstance(value, str) or len(value) > size or required and not value.strip():
        raise PlatformConflict('보고서의 필수 항목과 글자 수를 확인하세요.')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]', value) or (
            not multiline and re.search(r'[\n\r\t]', value)):
        raise PlatformConflict('보고서에 허용되지 않는 제어 문자가 있습니다.')
    return value


_PYTHON_RELEASES = """SELECT a.course_key,a.assignment_id,a.release_id,a.title,a.active,
            a.ready,a.opens_at,a.due_at,a.updated_at FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        WHERE a.course_key=:course AND a.environment_package='python-3.12'
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions d WHERE d.assignment_id=a.assignment_id)
          AND a.assignment_id NOT IN (SELECT published_assignment_id FROM instructor_assignment_drafts
                                     WHERE published_assignment_id IS NOT NULL AND deleted_at IS NOT NULL)"""


def _release(db, course, assignment):
    row = db.execute(_PYTHON_RELEASES + ' AND a.assignment_id=:assignment',
                     dict(course=course, assignment=assignment)).fetchone()
    if not row:
        raise PlatformNotFound('Python 실습 과제를 찾을 수 없습니다.')
    return row


def _key(row):
    return row['course_key'], row['assignment_id'], row['release_id']


def available(state, course, assignment_id):
    try:
        with state._connection() as db:
            _release(db, course, assignment_id)
        return True
    except PlatformNotFound:
        return False


def _setting(db, key, version=None):
    where = '' if version is None else ' AND version=?'
    record = db.execute("""SELECT version,enabled,blocks_json FROM lab_report_templates
                      WHERE course_key=? AND assignment_id=? AND release_id=?""" + where +
                        ' ORDER BY version DESC LIMIT 1', key if version is None else (*key, version)).fetchone()
    if record:
        return dict(enabled=bool(record['enabled']), version=record['version'],
                    blocks=json.loads(record['blocks_json']))
    if version is not None:
        raise PlatformNotFound('사용한 보고서 양식을 찾을 수 없습니다.')
    return dict(enabled=False, version=0, blocks=[
        dict(id=i, title=t, prompt=p, required=r) for i, t, p, r in _DEFAULTS])


def setting(state, course, assignment_id):
    with state._connection() as db:
        return _setting(db, _key(_release(db, course, assignment_id)))


def configure(state, course, assignment_id, *, enabled, version, blocks, actor, reauthorize=None):
    if (not isinstance(blocks, list) or not 1 <= len(blocks) <= 16 or type(enabled) is not bool
            or type(version) is not int or not isinstance(actor, str) or not actor.strip()):
        raise PlatformConflict('양식에 블록을 1~16개 등록하세요.')
    fields = []
    for i, block in enumerate(blocks, 1):
        if not isinstance(block, dict) or type(block.get('required')) is not bool:
            raise PlatformConflict('필수 작성 여부를 확인하세요.')
        fields.append(dict(id=f'part_{i}', title=_validate_text(block.get('title'), 80, required=True).strip(),
                           prompt=_validate_text(block.get('prompt'), 400, multiline=True).strip(),
                           required=block['required']))
    if reauthorize:
        reauthorize()
    with state._write() as db:
        key = _key(_release(db, course, assignment_id))
        current = _setting(db, key)
        if current['version'] != version:
            raise PlatformConflict('다른 창에서 양식이 변경됐습니다. 새로고침 후 다시 확인하세요.')
        if current['enabled'] == enabled and current['blocks'] == fields:
            return current
        db.execute("""INSERT INTO lab_report_templates
            (course_key,assignment_id,release_id,version,enabled,blocks_json,actor,changed_at)
            VALUES (?,?,?,?,?,?,?,?)""", (*key, version + 1, enabled, _json(fields), actor, utc_iso()))
        return _setting(db, key)


def enabled_assignments(state, course, items):
    ids = {i['assignment_id'] for i in items if i.get('environment_package') == 'python-3.12'}
    if not ids:
        return set()
    with state._connection() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_report_templates'").fetchone():
            return set()
        return ids.intersection(r[0] for r in db.execute("""
            SELECT t.assignment_id FROM lab_report_templates t
            JOIN bundle_assignment_releases a USING(course_key,assignment_id,release_id)
            WHERE t.course_key=? AND t.enabled=1 AND t.version=(
              SELECT max(v.version) FROM lab_report_templates v WHERE v.course_key=t.course_key
                AND v.assignment_id=t.assignment_id AND v.release_id=t.release_id)""", (course,)))


def course_reports(state, course, *, search='', page=1):
    """A single snapshot of one section. Aggregate only the visible page, without reading Git blobs."""
    if not isinstance(search, str) or len(search) > 200:
        raise ValueError('과제명은 200자 이하로 검색하세요.')
    if type(page) is not int or not 1 <= page <= 10000:
        raise ValueError('목록 페이지를 확인하세요.')
    # Exclude intermediate validation jobs without a published draft, as in the assignment catalog.
    matching = _PYTHON_RELEASES + """
        AND instr(lower(a.title), lower(:search)) > 0
        AND (NOT EXISTS (SELECT 1 FROM instructor_assignment_jobs j WHERE j.assignment_id=a.assignment_id)
          OR a.assignment_id IN (SELECT published_assignment_id FROM instructor_assignment_drafts
                                 WHERE course_key=:course AND published_assignment_id IS NOT NULL))"""
    params = dict(course=course, search=search, now=utc_iso())
    with state._connection() as db:
        db.execute('BEGIN')
        count = db.execute('SELECT COUNT(*) FROM (' + matching + ')', params).fetchone()[0]
        pages = max(1, (count + 19) // 20)
        page = min(page, pages)
        params['offset'] = (page - 1) * 20
        rows = db.execute('WITH eligible AS (' + matching + """), visible AS (
            SELECT e.*,t.enabled,t.version,
                CASE WHEN NOT e.active THEN 'inactive' WHEN NOT e.ready THEN 'hidden'
                     WHEN e.opens_at>:now THEN 'scheduled' WHEN e.due_at<=:now THEN 'closed'
                     ELSE 'open' END AS visibility
            FROM eligible e LEFT JOIN lab_report_templates t
              ON t.course_key=e.course_key AND t.assignment_id=e.assignment_id AND t.release_id=e.release_id
             AND t.version=(SELECT max(v.version) FROM lab_report_templates v WHERE v.course_key=e.course_key
                           AND v.assignment_id=e.assignment_id AND v.release_id=e.release_id)
            ORDER BY e.active DESC,e.ready DESC,t.enabled DESC,e.updated_at DESC,e.assignment_id
            LIMIT 20 OFFSET :offset
        )
        SELECT v.*,count(DISTINCT r.student_id) AS students,max(r.saved_at) AS last_saved
        FROM visible v LEFT JOIN lab_report_revisions r USING (course_key,assignment_id,release_id)
        GROUP BY v.course_key,v.assignment_id,v.release_id
        ORDER BY v.active DESC,v.ready DESC,v.enabled DESC,v.updated_at DESC,v.assignment_id""", params).fetchall()
    return dict(items=[dict(row) for row in rows], count=count, pages=pages, page=page)


def list_reports(state, course, assignment_id, *, overview=False):
    """List saved drafts, or include current enrollment and receipt status for the teacher.

    Read the template, latest drafts and roster in one SQLite snapshot. A saved
    draft is still reviewable after enrollment ends. It never counts as code.
    """
    with state._connection() as db:
        db.execute('BEGIN')
        release = _release(db, course, assignment_id)
        key = _key(release)
        reports = [dict(r) for r in db.execute("""
            WITH latest AS (
                SELECT course_key,assignment_id,release_id,student_id,max(version) AS version
                FROM lab_report_revisions
                WHERE course_key=? AND assignment_id=? AND release_id=?
                GROUP BY course_key,assignment_id,release_id,student_id
            )
            SELECT r.student_id,s.student_key,p.name AS student_name,r.saved_at,r.commit_id AS "commit",r.version,r.template_version
            FROM latest JOIN lab_report_revisions r USING(course_key,assignment_id,release_id,student_id,version)
            JOIN platform_students s ON s.id=r.student_id
            LEFT JOIN admin_student_profiles p ON p.student_id=s.id
            ORDER BY r.saved_at DESC,s.student_key""", key)]
        if not overview:
            return reports
        template = _setting(db, key)
        # Never describe students as behind on work they cannot yet see.
        if (not template['enabled'] or not release['active'] or not release['ready']
                or (release['opens_at'] and release['opens_at'] > utc_iso())):
            return dict(setting=template, roster=None, reports=reports)
        # Count an official receipt immediately, even while grading is queued.
        # Neither IDE acceptance, an unconfirmed request nor a previous release
        # is a receipt for this edition. No Git objects or grades are read.
        roster = db.execute("""
            SELECT s.id AS student_id,s.student_key,p.name AS student_name,
                   EXISTS (SELECT 1 FROM bundle_submission_requests r
                           JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
                             AND t.student_id=r.student_id AND t.assignment_id=r.assignment_id
                             AND t.received_at=r.received_at AND t.course_key=:course AND t.release_id=:release
                           WHERE r.student_id=s.id AND r.assignment_id=:assignment) AS submitted
            FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id AND s.active=1
            LEFT JOIN admin_student_profiles p ON p.student_id=s.id
            WHERE e.course_key=:course AND e.active=1 ORDER BY s.student_key,s.id""",
            dict(course=course, assignment=assignment_id, release=release['release_id']))
        remaining = {r['student_id']: r for r in reports}
        current = [dict(row, report=remaining.pop(row['student_id'], None)) for row in roster]
        return dict(setting=template, roster=current, reports=list(remaining.values()))


def _versions(db, owner, commit=''):
    where = ' FROM lab_report_revisions WHERE course_key=? AND assignment_id=? AND release_id=? AND student_id=?'
    latest = db.execute('SELECT *' + where + ' ORDER BY version DESC LIMIT 1', owner).fetchone()
    selected = latest
    if commit:
        selected = db.execute('SELECT *' + where + ' AND commit_id=?', (*owner, commit)).fetchone()
        if not selected:
            raise PlatformNotFound('보고서 버전을 찾을 수 없습니다.')
    return latest, selected


def _history(db, owner):
    return [dict(r) for r in db.execute("""
        SELECT version,commit_id AS "commit",saved_at FROM lab_report_revisions
        WHERE course_key=? AND assignment_id=? AND release_id=? AND student_id=?
        ORDER BY version DESC LIMIT ?""", (*owner, _MAX_HISTORY))]


def _submissions(db, credential, assignment, now, specific=None):
    # Share all visibility gates with the existing student gradebook.
    sql, params, _ = _owned_query(db, credential, now, assignment)
    sql += """SELECT o.submission_id,o.version,o.received_at,o.score,o.max_score,o.code_version
              FROM owned o JOIN bundle_submission_receipts t ON t.submission_id=o.submission_id
              JOIN bundle_submission_requests r ON r.submission_id=t.submission_id
                AND r.source_digest=t.source_digest AND r.source_size_bytes=t.source_size_bytes
              JOIN bundle_assignment_releases a ON a.assignment_id=o.assignment_id
              WHERE t.release_id=a.release_id AND o.state!='rejected'"""
    if specific is not None:
        sql += ' AND o.submission_id=?'
        params += (specific,)
    return [dict(r) for r in db.execute(sql + ' ORDER BY o.version DESC LIMIT 100', params)]


def _public(row):
    return {k: row[k] for k in ('submission_id', 'version', 'received_at', 'score', 'max_score')}


def _files(blocks, template_version):
    files, order, text = {}, [], []
    for block in blocks:
        identifier = block['id']
        files[f'blocks/{identifier}.md'] = block['markdown'].encode()
        text.append('## ' + block['title'] + '\n\n' + block['markdown'])
        meta = {k: block[k] for k in ('id', 'title', 'prompt', 'required')}
        ev = block['evidence']
        if ev:
            name = f'evidence/{identifier}.py'
            files[name] = ev['source'].encode()
            meta['evidence'] = {k: v for k, v in ev.items() if k not in ('source', 'stdin', 'stdout')}
            if ev['kind'] == 'browser':
                files[f'evidence/{identifier}.in'] = ev['stdin'].encode()
                files[f'evidence/{identifier}.out'] = ev['stdout'].encode()
                text.append(f'[브라우저 실행 코드]({name}) · 학생 제공, 서버 미검증 · '
                            f'[입력](evidence/{identifier}.in) · [출력](evidence/{identifier}.out)')
            else:
                text.append(f"[제출 코드 v{ev['version']}]({name}) · {ev['received_at']}")
        order.append(meta)
    files['report.md'] = ('\n\n'.join(text) + '\n').encode()
    files['report.json'] = _json(dict(template_version=template_version, blocks=order)).encode()
    return files


def _snapshot(db, selected, credential, assignment, now):
    files = report_git.read(db, selected['scope'], selected['commit_id'])
    document = json.loads(files['report.json'])
    blocks = document['blocks']
    for b in blocks:
        name = b['id']
        b['markdown'] = files[f'blocks/{name}.md'].decode()
        ev = b.setdefault('evidence', None)
        if ev:
            ev['source'] = files[f'evidence/{name}.py'].decode()
            if ev['kind'] == 'browser':
                ev.update(stdin=files[f'evidence/{name}.in'].decode(), stdout=files[f'evidence/{name}.out'].decode())
            else:
                current = _submissions(db, credential, assignment, now, ev['submission_id'])
                ev.update(score=None, max_score=None)
                if current and current[0]['code_version'] == ev['code_version']:
                    ev.update(_public(current[0]))
                del ev['code_version']
    return blocks


def inspect_report(state, course, assignment_id, student_id, commit=''):
    with state._connection() as db:
        db.execute('BEGIN')
        key = _key(_release(db, course, assignment_id))
        owner = (*key, student_id)
        _, selected = _versions(db, owner, commit)
        if not selected:
            raise PlatformNotFound('저장된 보고서가 없습니다.')
        identity = SimpleNamespace(student_id=student_id, course_key=course)
        student = db.execute("""SELECT s.student_key,p.name FROM platform_students s
                                LEFT JOIN admin_student_profiles p ON p.student_id=s.id WHERE s.id=?""",
                             (student_id,)).fetchone()
        try:
            blocks = _snapshot(db, selected, identity, assignment_id, utc_iso())
        except report_git.ReportGitError as exc:
            raise PlatformConflict('보고서 저장본의 무결성을 확인하지 못했습니다.') from exc
        return dict(student_key=student['student_key'], student_name=student['name'],
                    version=selected['version'], saved_at=selected['saved_at'],
                    template_version=selected['template_version'], commit=selected['commit_id'],
                    history=_history(db, owner), blocks=blocks)


_ACTIONS = {
    'load': set(), 'save': {'base', 'blocks', 'template_version'},
    'version': {'commit'}, 'export': {'commit'}, 'source': {'submission_id'},
}


def _invalid(message='보고서 형식을 확인하세요.'):
    raise PlatformAPIError(400, 'invalid_report', message)


def _text(value, limit):
    try:
        _validate_text(value, limit, multiline=True)
    except PlatformConflict:
        _invalid('본문과 실행 기록의 길이 또는 제어 문자를 확인하세요.')
    if len(value.encode()) > limit:
        _invalid('본문과 실행 기록의 크기를 줄이세요.')


def _submission_id(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9_-]{1,256}', value):
        _invalid()
    return value


def _decode(data):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64171}', data):
        _invalid()
    try:
        raw = base64.urlsafe_b64decode(data + '=' * (-len(data) % 4))
        if len(raw) > 48128 or base64.urlsafe_b64encode(raw).rstrip(b'=') != data.encode():
            _invalid()
        blocks = json.loads(raw.decode(), object_pairs_hook=unique_document_fields)
    except (ValueError, RecursionError):
        _invalid()
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 20:
        _invalid('보고서는 1~20개 블록으로 구성하세요.')
    seen, attached = set(), 0
    for b in blocks:
        if (not isinstance(b, dict) or set(b) != {'id', 'title', 'prompt', 'required', 'markdown', 'evidence'}
                or type(b['required']) is not bool or not isinstance(b['id'], str) or b['id'] in seen):
            _invalid()
        seen.add(b['id'])
        try:
            _validate_text(b['title'], 80, required=True)
            _validate_text(b['prompt'], 400, multiline=True)
        except PlatformConflict:
            _invalid('블록 제목과 작성 안내를 확인하세요.')
        _text(b['markdown'], 8192)
        ev = b['evidence']
        if ev is None:
            continue
        attached += 1
        if not isinstance(ev, dict) or attached > 4:
            _invalid('코드와 실행 기록은 최대 4개까지 연결할 수 있습니다.')
        if ev.get('kind') == 'submission' and set(ev) == {'kind', 'submission_id'}:
            _submission_id(ev['submission_id'])
        elif ev.get('kind') == 'browser' and set(ev) == {'kind', 'source', 'stdin', 'stdout'}:
            _text(ev['source'], 32768)
            _text(ev['stdin'], 4096)
            _text(ev['stdout'], 4096)
        else:
            _invalid('제출본에는 본인의 제출 번호만 연결할 수 있습니다.')
    return blocks


def _match_template(blocks, template):
    fields = {field['id']: field for field in template['blocks']}
    for b in blocks:
        field = fields.pop(b['id'], None)
        if field is None:
            if not re.fullmatch('extra_[0-9a-f]{32}', b['id']) or b['required'] or b['prompt']:
                _invalid('추가 기록의 제목과 작성 내용을 확인하세요.')
        elif not all(b[k] == value for k, value in field.items()):
            _invalid('교수자가 정한 작성 항목은 변경할 수 없습니다.')
    if fields:
        _invalid('양식의 모든 블록을 유지하세요. 초안은 비워 두어도 됩니다.')


def _source(store, row):
    """Read exactly one declared Python source. No extraction, imports or execution."""
    try:
        artifact = store.get(row['code_version'])
        file = next((f for f in artifact.metadata.files if f.path == 'main.py'), None)
        if artifact.metadata.kind != 'submission' or not file or file.size > 32768:
            raise ValueError()
        with tarfile.open(artifact.path, 'r:gz') as archive:
            member = archive.getmember('main.py')
            if not member.isfile() or member.size != file.size:
                raise ValueError()
            with archive.extractfile(member) as stream:
                content = stream.read(32769)
        if len(content) != file.size or 'sha256:' + hashlib.sha256(content).hexdigest() != file.sha256:
            raise ValueError()
        source = content.decode()
        _text(source, 32768)
        return source
    except (BundleError, KeyError, OSError, EOFError, ValueError, tarfile.TarError) as exc:
        raise PlatformAPIError(422, 'report_source_unavailable',
                               '제출본에서 32 KiB 이하의 UTF-8 main.py를 확인할 수 없습니다.') from exc


def _owned(db, credential, assignment, now, submission_id):
    rows = _submissions(db, credential, assignment, now, submission_id)
    if not rows:
        raise PlatformNotFound()
    return rows[0]


def _save(db, owner, head, template, base, blocks, sources, credential, now):
    _match_template(blocks, template)
    digest = hashlib.sha256(_json(blocks).encode()).hexdigest()
    # Also handles a lost response followed by the same autosave.
    if head and digest == head['content_id']:
        return head
    parent = head['commit_id'] if head else ''
    if parent != base:
        raise PlatformConflict()
    version = head['version'] + 1 if head else 1
    if version > _MAX_REVISIONS:
        raise PlatformAPIError(413, 'report_history_full', '저장 이력 한도에 도달했습니다. 교수자에게 문의하세요.')
    for block in blocks:
        ev = block['evidence']
        if ev and ev['kind'] == 'submission':
            sid = ev['submission_id']
            row = _owned(db, credential, owner[1], now, sid)
            source_digest, source = sources[sid]
            if row['code_version'] != source_digest:
                raise PlatformConflict()
            ev.update({k: row[k] for k in ('version', 'received_at', 'code_version')}, source=source)
    scope = head['scope'] if head else secrets.token_hex(32)
    commit = report_git.write(db, scope, _files(blocks, template['version']),
                              parent=parent or None, timestamp=now, message=f'Save report v{version}')
    if not report_git.fits_budget(db, scope, max_bytes=_MAX_REPOSITORY):
        raise PlatformAPIError(413, 'report_history_full', '저장 공간 한도에 도달했습니다. 교수자에게 문의하세요.')
    db.execute("""INSERT INTO lab_report_revisions
        (course_key,assignment_id,release_id,student_id,version,template_version,scope,commit_id,saved_at,content_id)
        VALUES (?,?,?,?,?,?,?,?,?,?)""", (*owner, version, template['version'], scope, commit, now, digest))
    return _versions(db, owner)[0]


def _access(db, course, assignment, now):
    release = _release(db, course, assignment)
    if not release['active'] or not release['ready'] or (release['opens_at'] and release['opens_at'] > now):
        raise PlatformNotFound()
    current = _setting(db, _key(release))
    if not current['enabled']:
        raise PlatformNotFound()
    return release, current


def request(portal, course, assignment, cookies, form):
    from .python_web_submission import _authorize
    if not all(isinstance(v, str) for v in form.values()):
        _invalid()
    action = form.get('action')
    if action not in _ACTIONS or set(form) != {'csrf', 'action'} | _ACTIONS[action]:
        _invalid()
    if 'commit' in form and not re.fullmatch('[a-f0-9]{40}', form['commit']):
        _invalid()
    service, credential, recheck = _authorize(portal, course, cookies, form)
    identity = dict(schema_version=1, course_key=course, student_key=credential.student_key, assignment_id=assignment)
    saving = action == 'save'
    sources = {}
    if saving:
        if (not re.fullmatch('[1-9][0-9]{0,9}', form['template_version'])
                or not re.fullmatch('(?:[a-f0-9]{40})?', form['base'])):
            _invalid()
        blocks = _decode(form['blocks'])
        # Read bundles before taking SQLite's writer lock. Recheck ownership
        # and the exact receipt digest inside the transaction below.
        ids = {b['evidence']['submission_id'] for b in blocks if b['evidence']
               and b['evidence']['kind'] == 'submission'}
        if ids:
            with service.state._connection() as db:
                db.execute('BEGIN')
                recheck(db)
                now = utc_iso(service._aware_now())
                _access(db, course, assignment, now)
                rows = [_owned(db, credential, assignment, now, sid) for sid in ids]
            sources = {r['submission_id']: (r['code_version'], _source(service.bundle_store, r)) for r in rows}
    with service.state._write() if saving else service.state._connection() as db:
        if not saving:
            db.execute('BEGIN')
        recheck(db)
        now = utc_iso(service._aware_now())
        release, template = _access(db, course, assignment, now)
        deadline = effective_due(db, assignment, credential.student_id, release['due_at'])
        editable = not deadline or now < deadline
        if action == 'source':
            row = _owned(db, credential, assignment, now, _submission_id(form['submission_id']))
            return dict(identity, evidence=dict(_public(row), kind='submission', source=_source(service.bundle_store, row)))
        key = _key(release)
        owner = (*key, credential.student_id)
        head, selected = _versions(db, owner, form.get('commit', ''))
        if action == 'export':
            data = report_git.export_zip(db, selected['scope'], selected['commit_id'])
            return PlatformBinaryResponse(200, data, {'Content-Type': 'application/zip',
                                          'Content-Disposition': 'attachment; filename="report.git.zip"'})
        if head:
            template = _setting(db, key, head['template_version'])
        if saving:
            if not editable:
                raise PlatformAPIError(403, 'report_closed', '마감된 실습입니다. 저장한 보고서는 읽을 수 있습니다.')
            if int(form['template_version']) != template['version']:
                raise PlatformConflict()
            head = selected = _save(db, owner, head, template, form['base'], blocks, sources, credential, now)
        content = (_snapshot(db, selected, credential, assignment, now) if selected else
                   [dict(field, markdown='', evidence=None) for field in template['blocks']])
        return dict(identity, title=release['title'], editable=editable, template_version=template['version'],
                    head=head['commit_id'] if head else '', commit=selected['commit_id'] if selected else '',
                    blocks=content, history=_history(db, owner),
                    submissions=[_public(s) for s in _submissions(db, credential, assignment, now)])
