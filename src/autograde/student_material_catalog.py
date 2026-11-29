"""One searchable list of a student's assigned files and course-wide papers."""
from .exam_papers import _course
from .platform_state import PlatformAccessDenied
from .student_portal_data import validate_credential

# Bound the result size even when each row has long multi-byte guidance.
PAGE_SIZE = 10

_PERSONAL = """
    SELECT m.material_id AS id,'material' AS kind,m.title,f.filename,f.format,f.size_bytes,
           m.updated_at,m.opens_at,m.closes_at,:material_now AS now,
           m.revision,f.file_revision,v.edition,m.instructions,v.change_note,
           COALESCE(r.request_count,0)>0 AS requested
    FROM student_materials m
    JOIN student_material_files f ON f.material_id=m.material_id AND f.student_id=:student
    JOIN student_material_versions v ON v.material_id=m.material_id
    LEFT JOIN student_material_requests r ON r.material_id=m.material_id AND r.student_id=f.student_id
    WHERE m.course_key=:course AND m.status='published'"""
_COMMON = """
    SELECT paper_id,'exam',title,paper_id || '.pdf','pdf',pdf_size_bytes,
           updated_at,opens_at,closes_at,:exam_now,revision,1,1,instructions,'',0
    FROM exam_papers WHERE course_key=:course AND status='published'"""
_COLUMNS = """id,kind,title,filename,format,size_bytes,updated_at,opens_at,closes_at,now,
              revision,file_revision,edition,instructions,change_note,requested"""


def material_catalog(portal, course, credential, *, query='', file_format='all', page=1):
    if credential.course_key != course:
        raise PlatformAccessDenied("수강 상태를 다시 확인하세요.")
    sources = []
    params = {'course': course, 'student': credential.student_id, 'format': file_format,
              'query': query.strip().casefold(), 'limit': PAGE_SIZE}
    if portal.student_materials is not None:
        sources.append(_PERSONAL)
        params['material_now'] = portal.student_materials._now()
    if portal.exam_papers is not None:
        sources.append(_COMMON)
        params['exam_now'] = portal.exam_papers._now()
    items, total, page_number = [], 0, 1
    if sources:
        # Match only names already visible to the student. Treat % and _ literally.
        cte = 'WITH owned(' + _COLUMNS + ') AS (' + ' UNION ALL '.join(sources) + '''), visible AS (
            SELECT *,CASE WHEN now<opens_at THEN 'scheduled' WHEN now>=closes_at THEN 'closed'
                          ELSE 'open' END AS availability FROM owned
        ), matching AS (
            SELECT * FROM visible WHERE (:format='all' OR format=:format)
                AND (:query='' OR instr(casefold(title),:query)>0 OR
                    (availability='open' AND instr(casefold(filename),:query)>0))
        ) '''
        with portal.services[course].state._connection() as db:
            db.execute('BEGIN')
            _course(db, course, active=True)
            validate_credential(db, credential)
            db.create_function('casefold', 1, str.casefold, deterministic=True)
            total = db.execute(cte + 'SELECT COUNT(*) FROM matching', params).fetchone()[0]
            page_number = min(page, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE))
            params['offset'] = (page_number - 1) * PAGE_SIZE
            for row in db.execute(cte + '''SELECT * FROM matching
                    ORDER BY (availability!='open'),updated_at DESC,id LIMIT :limit OFFSET :offset''', params):
                opened = row['availability'] == 'open'
                item = {key: row[key] for key in ('id','kind','title','format','updated_at','opens_at','closes_at',
                                                   'availability','revision','file_revision','edition')}
                segment = 'materials' if row['kind'] == 'material' else 'exam-papers'
                items.append({**item, 'filename': row['filename'] if opened else None,
                              'size_bytes': row['size_bytes'] if opened else None,
                              'instructions': row['instructions'] if opened else '',
                              'change_note': row['change_note'] if opened else '', 'requested': bool(row['requested']),
                              'download_path': f'/student/api/course/{course}/{segment}/{row["id"]}/download' if opened else None})
    return {'items': items, 'total': total, 'page': page_number, 'page_size': PAGE_SIZE,
            'truncated': total > page_number * PAGE_SIZE}
