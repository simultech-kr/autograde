"""Read-only, course-scoped assignment view model (no private grading material)."""
import json
from urllib.parse import urlencode

from .assignment_choice import choice_context, numbered_registrations
from .platform_state import PlatformNotFound, utc_iso

_VISIBILITIES = {'all', 'draft', 'open', 'closed', 'scheduled', 'hidden', 'inactive', 'deleted'}


def has_results_view(item):
    """Offer the roster only after opening, retaining links to existing submissions."""
    return bool(item['assignment_id'] and item['active'] and item['visibility'] != 'deleted'
                and (item['visibility'] in {'open', 'closed'} or item['submission_count']))


def python_submission_methods(admin, course, items):
    """Project student-facing options once per page, without opening student bundles."""
    from .instructor_assignment_handoff import can_schedule_browser, can_share
    from .python_lab_sharing import shared_release_ids
    from .python_web_policy import release_revisions

    visible = [row for row in items if row["origin"] == "web" and row["language"] == "python"
               and can_share(course, row)]
    scheduled = _reservations(admin, course["course_key"], [
        row["assignment_id"] for row in items if can_schedule_browser(course, row)])
    if not visible:
        return scheduled
    key = course["course_key"]
    practice = shared_release_ids(admin, key, visible)
    web = release_revisions(admin, key, visible)
    labels = {
        (False, False): "IDE 제출만 가능",
        (True, False): "연습 ZIP · 제출은 IDE만",
        (False, True): "웹 파일 제출 · IDE",
        (True, True): "브라우저 실습·제출 · IDE",
    }
    return scheduled | {item["assignment_id"]: labels[item["assignment_id"] in practice, item["assignment_id"] in web]
                        for item in visible}


def _reservations(admin, course, assignments):
    """Report the instructor decision, never advertise current student access."""
    from . import python_lab_sharing, python_web_policy
    if not assignments:
        return {}
    with admin.state._connection() as db:
        db.execute('BEGIN')

        def allowed(policy):
            return {row[0] for row in db.execute(f"""
                WITH latest AS (SELECT MAX(id) AS event_id FROM instructor_assignment_events
                    WHERE course_key=? AND {policy._EVENTS} GROUP BY assignment_id)
                SELECT assignment_id FROM latest JOIN instructor_assignment_events ON id=event_id
                WHERE action=?""", (course, policy._ALLOW))}

        practice, web = allowed(python_lab_sharing), allowed(python_web_policy)
    return {key: "수령 전 · 브라우저 실습 예약됨" if key in practice and key in web else
            "수령 전 · 일부 권한만 예약" if key in practice or key in web else
            "수령 전 · 실습 예약 안 함" for key in assignments}


def assignment_catalog_context(form):
    """Carry only bounded list filters, never a caller-supplied destination.

    Invalid optional context must not prevent opening a valid detail page.
    The catalog itself still reports invalid search/filter input to its user.
    """
    context = {key: form[key] for key in ('q', 'visibility', 'page') if key in (form or {})}
    search = context.get('q', '')
    visibility = context.get('visibility', 'all')
    page = context.get('page', '1')
    if (not isinstance(search, str) or len(search) > 200 or
            not isinstance(visibility, str) or visibility not in _VISIBILITIES or
            not isinstance(page, str) or not page.isascii() or not page.isdecimal() or
            len(page) > 5 or not 1 <= int(page) <= 10000):
        return {}
    if 'page' in context:
        context['page'] = str(int(page))
    return context


def assignment_context_url(path, context):
    """Append validated list context to a trusted, server-constructed path."""
    query = urlencode(assignment_catalog_context(context))
    return path + ('?' + query if query else '')


def assignment_catalog_url(base, context):
    return assignment_context_url(base + '/assignments', context)


class InstructorAssignmentCatalog:
    def __init__(self, state):
        self.state = state

    _QUERY = f"""
    WITH items AS (
      SELECT d.draft_id AS item_id,d.draft_id,d.published_assignment_id AS assignment_id,
        json_extract(d.document_json,'$.title') AS title,
        json_extract(d.document_json,'$.language') AS language,'web' AS origin,
        d.revision,j.revision AS checked_revision,j.status AS check_status,
        CASE WHEN r.assignment_id IS NOT NULL THEN r.due_at
             ELSE json_extract(d.document_json,'$.due_at') END AS due_at,
        CASE WHEN r.assignment_id IS NOT NULL THEN r.opens_at
             ELSE json_extract(d.document_json,'$.opens_at') END AS opens_at,
        r.active,r.ready,COALESCE(x.deleted_at,d.updated_at) AS updated_at,r.result_policy,x.deleted_at,r.environment_package,r.max_score
      FROM instructor_assignment_drafts d
      LEFT JOIN bundle_assignment_releases r ON r.assignment_id=d.published_assignment_id AND r.course_key=d.course_key
      LEFT JOIN instructor_assignment_deletions x ON x.assignment_id=r.assignment_id AND x.course_key=d.course_key
      LEFT JOIN instructor_assignment_jobs j ON j.job_id=(SELECT job_id FROM instructor_assignment_jobs
        WHERE draft_id=d.draft_id ORDER BY created_at DESC,rowid DESC LIMIT 1)
      WHERE d.course_key=:course AND d.deleted_at IS NULL
      UNION ALL
      SELECT r.assignment_id,NULL,r.assignment_id,r.title,NULL,'cli',NULL,NULL,
        (SELECT status FROM bundle_release_checks WHERE assignment_id=r.assignment_id ORDER BY id DESC LIMIT 1),
        r.due_at,r.opens_at,r.active,r.ready,COALESCE(x.deleted_at,r.updated_at),r.result_policy,x.deleted_at,r.environment_package,r.max_score
      FROM bundle_assignment_releases r
      LEFT JOIN instructor_assignment_deletions x ON x.assignment_id=r.assignment_id AND x.course_key=r.course_key
      WHERE r.course_key=:course
        AND NOT EXISTS (SELECT 1 FROM instructor_assignment_drafts WHERE published_assignment_id=r.assignment_id AND deleted_at IS NULL)
        AND NOT EXISTS (SELECT 1 FROM instructor_assignment_jobs WHERE assignment_id=r.assignment_id)
    ), classified AS (
      SELECT *,CASE WHEN deleted_at IS NOT NULL THEN 'deleted' WHEN assignment_id IS NULL THEN 'draft'
        WHEN NOT active THEN 'inactive' WHEN NOT ready THEN 'hidden'
        WHEN opens_at>:now THEN 'scheduled' WHEN due_at<=:now THEN 'closed' ELSE 'open' END AS visibility
      FROM items
    ), named AS (
      SELECT c.*,COALESCE(r.position,d.position) AS display_number,
        COUNT(*) OVER (PARTITION BY c.deleted_at IS NULL, c.title COLLATE NOCASE) AS same_title
      FROM classified c
      LEFT JOIN ({numbered_registrations('bundle')}) r ON r.id=c.assignment_id
      LEFT JOIN ({numbered_registrations('draft')}) d ON c.assignment_id IS NULL AND d.id=c.draft_id
    )
    """

    def semester(self, course, admin):
        """All batches for the selected section, in the same snapshot as validation freshness."""
        from .python_semester import semester_members

        with self.state._connection() as connection:
            connection.execute('BEGIN')
            now = utc_iso()
            visible, published = {}, set()
            for item in semester_members(connection, course):
                if item["removed"]:
                    continue
                if item["published_assignment_id"]:
                    if item["request_key"] in published:
                        continue
                    published.add(item["request_key"])
                visible[item["draft_id"]] = item
            if not visible:
                return now, []
            rows = connection.execute(self._QUERY + """
                SELECT * FROM classified WHERE visibility<>'deleted'
                AND draft_id IN (SELECT value FROM json_each(:ids))
            """, {'course': course, 'now': now, 'ids': json.dumps(list(visible))}).fetchall()
            passed = [r['draft_id'] for r in rows if r['visibility'] == 'draft' and
                      r['check_status'] == 'succeeded' and r['revision'] == r['checked_revision']]
            stale = admin.outdated_validations(course, passed, _connection=connection)
        return now, [dict(r, lesson=visible[r['draft_id']]['lesson'],
                          replacement=visible[r['draft_id']]['root_id'] != r['draft_id'],
                          stale=r['draft_id'] in stale) for r in rows]

    # SQLite can otherwise visit every past submission for a student before
    # filtering by assignment. Put both keys ahead of each indexed lookup.
    # The rowid tie-break is shared by the overview and the live board.
    _LATEST = """
        , roster AS (
            SELECT e.id, e.student_id FROM platform_enrollments e
            JOIN platform_students s ON s.id=e.student_id AND s.active=1
            WHERE e.course_key=:course AND e.active=1
        ), latest AS (
            SELECT r.student_id, r.assignment_id, r.received_at, r.rowid AS request_order, r.state
            FROM target t CROSS JOIN roster e
            CROSS JOIN bundle_submission_requests r ON r.rowid=(
                SELECT rowid FROM bundle_submission_requests
                WHERE student_id=e.student_id AND assignment_id=t.assignment_id
                ORDER BY received_at DESC, rowid DESC LIMIT 1
            )
        )
    """

    def _open_progress(self, connection, parameters):
        """Pick the next action across all open releases in this catalog snapshot."""
        # Match the results view's latest request per active student and release.
        # No receipt/grade join: an official request may still be in the queue.
        row = connection.execute(self._QUERY + """
            , target AS (
                SELECT assignment_id,title,due_at,same_title,display_number,COUNT(*) OVER () AS total
                FROM named WHERE visibility='open' AND active=1 AND ready=1
            )
        """ + self._LATEST + """
            SELECT a.*,COUNT(r.request_order) OVER () AS received
            FROM target a LEFT JOIN latest r ON r.assignment_id=a.assignment_id
            ORDER BY r.received_at DESC,r.request_order DESC,a.due_at IS NULL,a.due_at,a.assignment_id
            LIMIT 1
        """, parameters).fetchone()
        if row is None:
            return 0, {'received': 0, 'assignment_id': None, 'title': None, 'title_context': None, 'due_at': None}
        context = ''
        if row['same_title'] > 1:
            context = choice_context(row['due_at'], row['display_number'])
        return row['total'], {'received': row['received'], 'assignment_id': row['assignment_id'],
                              'title': row['title'], 'title_context': context, 'due_at': row['due_at']}

    def course_overview(self, course, *, include_progress, assignment_id=None):
        """Five nearest open releases or one exact release. Count only active students."""
        if assignment_id is not None and not isinstance(assignment_id, str):
            raise ValueError("조회할 과제를 다시 선택하세요.")
        if assignment_id is not None and include_progress:
            raise ValueError("개별 과제 조회에는 수업 전체 진행 상황을 포함할 수 없습니다.")
        params = {'course': course, 'now': utc_iso(), 'assignment': assignment_id}
        with self.state._connection() as db:
            db.execute('BEGIN')
            progress = self._open_progress(db, params)[1] if include_progress else None
            rows = db.execute(self._QUERY + """
                , target AS (
                    SELECT assignment_id, title, due_at, opens_at, display_number, same_title,
                           environment_package, active, ready, visibility, origin, language,
                           COUNT(*) OVER () AS total
                    FROM named WHERE visibility='open' AND active=1 AND ready=1
                      AND (:assignment IS NULL OR assignment_id=:assignment)
                    ORDER BY due_at IS NULL, due_at, display_number DESC, assignment_id LIMIT 5
                )
            """ + self._LATEST + """
                , accepted AS (
                    SELECT a.assignment_id, COUNT(DISTINCT a.enrollment_id) AS accepted_students
                    FROM target t CROSS JOIN roster e
                    CROSS JOIN platform_assignment_acceptances a
                      ON a.assignment_id=t.assignment_id AND a.enrollment_id=e.id
                    WHERE a.delivery_mode='bundle' GROUP BY a.assignment_id
                ), receipts AS (
                    -- A retry in place is one receipt. Any two distinct rows suffice.
                    SELECT r.assignment_id, COUNT(*) AS received,
                           SUM(EXISTS(
                               SELECT 1 FROM bundle_submission_requests other
                               WHERE other.student_id=r.student_id AND other.assignment_id=r.assignment_id
                               LIMIT 1 OFFSET 1
                           )) AS resubmitted,
                           SUM(state='published') AS published,
                           SUM(state IN ('received','accepted','queued','running','graded')) AS waiting,
                           SUM(state IN ('rejected','infra_failed','assessment_failed','failed')) AS errors
                    FROM latest r GROUP BY r.assignment_id
                )
                SELECT t.*, (SELECT COUNT(*) FROM roster) AS enrolled,
                       COALESCE(a.accepted_students,0) AS accepted_students,
                       COALESCE(r.received,0) AS submitted_students,
                       COALESCE(r.resubmitted,0) AS resubmitted_students,
                       COALESCE(r.published,0) AS published_students,
                       COALESCE(r.waiting,0) AS waiting, COALESCE(r.errors,0) AS errors
                FROM target t LEFT JOIN accepted a ON a.assignment_id=t.assignment_id
                LEFT JOIN receipts r ON r.assignment_id=t.assignment_id
                ORDER BY t.due_at IS NULL,t.due_at,t.display_number DESC,t.assignment_id
            """, params).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item['title_context'] = (choice_context(item['due_at'], item['display_number'])
                                     if item['same_title'] > 1 else '')
            items.append(item)
        result = {'items': items, 'count': rows[0]['total'] if rows else 0, 'generated_at': params['now']}
        if progress:
            result['progress'] = progress
        return result

    def list(self, course, *, search='', visibility='all', page=1, assignment_id=None, include_deleted=False,
             include_progress=False, include_extensions=False):
        if not isinstance(search, str) or len(search) > 200:
            raise ValueError('검색어는 200자 이하로 입력하세요.')
        if visibility not in _VISIBILITIES:
            raise ValueError('과제 상태를 다시 선택하세요.')
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= 10000:
            raise ValueError('목록 페이지를 확인하세요.')
        parameters = {'course': course, 'search': search, 'visibility': visibility, 'now': utc_iso(),
                      'assignment': assignment_id, 'include_deleted': int(include_deleted)}
        where = """ WHERE instr(lower(title),lower(:search))>0
          AND ((:visibility='all' AND (:include_deleted=1 OR visibility<>'deleted')) OR visibility=:visibility)
          AND (:assignment IS NULL OR assignment_id=:assignment)"""
        progress = None
        with self.state._connection() as connection:
            # Count and page refer to the same snapshot while submissions continue.
            connection.execute('BEGIN')
            if include_progress is True and visibility == 'open' and not search and assignment_id is None:
                count, progress = self._open_progress(connection, parameters)
            else:
                count = connection.execute(self._QUERY + 'SELECT COUNT(*) FROM classified' + where, parameters).fetchone()[0]
            pages = max(1, (count + 19) // 20)
            page = min(page, pages)
            parameters['offset'] = (page - 1) * 20
            rows = connection.execute(self._QUERY + '''SELECT *,
              (SELECT COUNT(DISTINCT enrollment_id) FROM platform_assignment_acceptances a WHERE a.assignment_id=named.assignment_id AND a.delivery_mode='bundle') AS accepted_students,
              (SELECT COUNT(DISTINCT student_id) FROM bundle_submission_requests s WHERE s.assignment_id=named.assignment_id) AS submitted_students,
              (SELECT COUNT(*) FROM bundle_submission_requests s WHERE s.assignment_id=named.assignment_id) AS submission_count
              FROM named''' + where + ' ORDER BY updated_at DESC,item_id LIMIT 20 OFFSET :offset', parameters).fetchall()
            # Only the private management list requests this. Class-wide
            # announcements, projections and filters keep the section cutoff.
            extensions = {}
            if include_extensions:
                from .student_deadlines import pending_extensions
                ids = [r['assignment_id'] for r in rows if r['assignment_id'] and r['due_at']]
                extensions = pending_extensions(connection, course, ids, parameters['now'])
        items = []
        for row in rows:
            item = dict(row)
            if impact := extensions.get(item['assignment_id']):
                item['extensions'] = {'count': impact['count'], 'latest': impact['latest']}
            kind = 'bundle' if item['assignment_id'] else 'draft'
            item['title_context'] = (choice_context(item['due_at'], item['display_number'], kind=kind)
                                     if item.pop('same_title') > 1 else '')
            items.append(item)
        result = {'items': items, 'count': count, 'page': page, 'pages': pages, 'generated_at': parameters['now']}
        if progress is not None:
            result['progress'] = progress
        return result

    def release_choices(self, course, *, ids=None, search='', page=1):
        """Public identity only, no roster or grading joins, including hidden evidence by ID."""
        if not isinstance(search, str) or len(search) > 200 or not 1 <= page <= 10000:
            raise ValueError('과제 검색어나 페이지 번호를 확인하세요.')
        bounded = ids is None
        if not bounded and not ids:
            return []
        where = ("visibility<>'deleted' AND instr(lower(title),lower(:search))>0"
                 if bounded else "assignment_id IN (SELECT value FROM json_each(:ids))")
        query = self._QUERY + f"""
            SELECT assignment_id,title,display_number,same_title,visibility,due_at,max_score,
                   COUNT(*) OVER () AS total
            FROM named WHERE assignment_id IS NOT NULL AND {where}
            ORDER BY updated_at DESC,item_id LIMIT :cap OFFSET :offset"""
        with self.state._connection() as db:
            rows = db.execute(query, dict(course=course, now=utc_iso(), ids=json.dumps(list(ids or ())),
                search=search, cap=20 if bounded else -1, offset=(page - 1) * 20 if bounded else 0)).fetchall()
        return [dict(r, title_context=choice_context(r['due_at'], r['display_number'])
                     if r['same_title'] > 1 else '') for r in rows]

    def get_release(self, course, assignment_id):
        # Explicit instructor detail links retain read access to grading evidence
        # and restoration controls; ordinary catalog browsing excludes trash.
        result = self.list(course, assignment_id=assignment_id, include_deleted=True)
        if not result['items']:
            raise PlatformNotFound('현재 수업의 공개본을 찾을 수 없습니다.')
        return result['items'][0]
