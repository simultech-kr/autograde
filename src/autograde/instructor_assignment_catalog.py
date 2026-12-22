"""Read-only, course-scoped assignment view model (no private grading material)."""
import json
from urllib.parse import urlencode

from .assignment_choice import choice_context
from .platform_state import PlatformNotFound, utc_iso


_VISIBILITIES = {'all', 'draft', 'open', 'closed', 'scheduled', 'hidden', 'inactive', 'deleted'}


def has_results_view(item):
    """Offer the roster only after opening, retaining links to existing submissions."""
    return bool(item['assignment_id'] and item['active'] and item['visibility'] != 'deleted'
                and (item['visibility'] in {'open', 'closed'} or item['submission_count']))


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

    _QUERY = """
    WITH items AS (
      SELECT d.draft_id AS item_id,d.draft_id,d.published_assignment_id AS assignment_id,
        json_extract(d.document_json,'$.title') AS title,
        json_extract(d.document_json,'$.language') AS language,'web' AS origin,
        d.revision,j.revision AS checked_revision,j.status AS check_status,
        CASE WHEN r.assignment_id IS NOT NULL THEN r.due_at
             ELSE json_extract(d.document_json,'$.due_at') END AS due_at,
        CASE WHEN r.assignment_id IS NOT NULL THEN r.opens_at
             ELSE json_extract(d.document_json,'$.opens_at') END AS opens_at,
        r.active,r.ready,COALESCE(x.deleted_at,d.updated_at) AS updated_at,r.result_policy,x.deleted_at
      FROM instructor_assignment_drafts d
      LEFT JOIN bundle_assignment_releases r ON r.assignment_id=d.published_assignment_id AND r.course_key=d.course_key
      LEFT JOIN instructor_assignment_deletions x ON x.assignment_id=r.assignment_id AND x.course_key=d.course_key
      LEFT JOIN instructor_assignment_jobs j ON j.job_id=(SELECT job_id FROM instructor_assignment_jobs
        WHERE draft_id=d.draft_id ORDER BY created_at DESC,rowid DESC LIMIT 1)
      WHERE d.course_key=:course AND d.deleted_at IS NULL
      UNION ALL
      SELECT r.assignment_id,NULL,r.assignment_id,r.title,NULL,'cli',NULL,NULL,
        (SELECT status FROM bundle_release_checks WHERE assignment_id=r.assignment_id ORDER BY id DESC LIMIT 1),
        r.due_at,r.opens_at,r.active,r.ready,COALESCE(x.deleted_at,r.updated_at),r.result_policy,x.deleted_at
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
      SELECT *,COUNT(*) OVER (PARTITION BY deleted_at IS NULL, title COLLATE NOCASE) AS same_title,
        COUNT(*) OVER (PARTITION BY deleted_at IS NULL, title COLLATE NOCASE,
                       substr(due_at,1,16)) AS same_minute
      FROM classified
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
            """, dict(course=course, now=now, ids=json.dumps(list(visible)))).fetchall()
            passed = [r['draft_id'] for r in rows if r['visibility'] == 'draft' and
                      r['check_status'] == 'succeeded' and r['revision'] == r['checked_revision']]
            stale = admin.outdated_validations(course, passed, _connection=connection)
        return now, [dict(r, lesson=visible[r['draft_id']]['lesson'],
                          replacement=visible[r['draft_id']]['root_id'] != r['draft_id'],
                          stale=r['draft_id'] in stale) for r in rows]

    def list(self, course, *, search='', visibility='all', page=1, assignment_id=None, include_deleted=False):
        if not isinstance(search, str) or len(search) > 200:
            raise ValueError('검색어는 200자 이하로 입력하세요.')
        if visibility not in _VISIBILITIES:
            raise ValueError('과제 상태를 다시 선택하세요.')
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= 10000:
            raise ValueError('목록 페이지를 확인하세요.')
        parameters = dict(course=course, search=search, visibility=visibility, now=utc_iso(), assignment=assignment_id,
                          include_deleted=int(include_deleted))
        where = """ WHERE instr(lower(title),lower(:search))>0
          AND ((:visibility='all' AND (:include_deleted=1 OR visibility<>'deleted')) OR visibility=:visibility)
          AND (:assignment IS NULL OR assignment_id=:assignment)"""
        with self.state._connection() as connection:
            # Count and page refer to the same snapshot while submissions continue.
            connection.execute('BEGIN')
            count = connection.execute(self._QUERY + 'SELECT COUNT(*) FROM classified' + where, parameters).fetchone()[0]
            pages = max(1, (count + 19) // 20)
            page = min(page, pages)
            parameters['offset'] = (page - 1) * 20
            rows = connection.execute(self._QUERY + '''SELECT *,
              (SELECT COUNT(DISTINCT enrollment_id) FROM platform_assignment_acceptances a WHERE a.assignment_id=named.assignment_id AND a.delivery_mode='bundle') AS accepted_students,
              (SELECT COUNT(DISTINCT student_id) FROM bundle_submission_requests s WHERE s.assignment_id=named.assignment_id) AS submitted_students,
              (SELECT COUNT(*) FROM bundle_submission_requests s WHERE s.assignment_id=named.assignment_id) AS submission_count
              FROM named''' + where + ' ORDER BY updated_at DESC,item_id LIMIT 20 OFFSET :offset', parameters).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item['title_context'] = choice_context(item['due_at'], item['assignment_id'] or item['draft_id'],
                same_title=item.pop('same_title'), same_minute=item.pop('same_minute'))
            items.append(item)
        return dict(items=items, count=count, page=page, pages=pages,
                    generated_at=parameters['now'])

    def get_release(self, course, assignment_id):
        # Explicit instructor detail links retain read access to grading evidence
        # and restoration controls; ordinary catalog browsing excludes trash.
        result = self.list(course, assignment_id=assignment_id, include_deleted=True)
        if not result['items']:
            raise PlatformNotFound('현재 수업의 공개본을 찾을 수 없습니다.')
        return result['items'][0]
