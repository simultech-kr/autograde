"""Project published fixed-grader verdicts for one private rubric assessment.

No execution, input/output data or free-text grader feedback belongs in the
rubric ledger. Case numbers refer to the immutable release, never the order of
keys in a feedback object or the student's most recent submission.
"""
import math

from .platform_state import PlatformConflict, _review_feedback
from .rubric_engine import content_hash


# Never select the draft, example contents or grader data into the editor.
# A template has an empty tests array and three fixed evaluation steps.
_LAYOUT = """
    WITH definitions AS (
        SELECT CASE WHEN json_valid(d.document_json) THEN d.document_json ELSE '{}' END AS doc,
               a.max_score, COUNT(*) OVER () AS n
        FROM bundle_assignment_releases a
        JOIN instructor_assignment_drafts d ON d.course_key=a.course_key
          AND d.published_assignment_id=a.assignment_id AND d.deleted_at IS NULL
        WHERE a.course_key=? AND a.assignment_id=? AND a.ready=1 AND a.active=1
          AND a.rubric_version IN ('fixed-stdio-v1','fixed-stdio-oci-v1')
          AND a.result_policy IN ('immediate','after_deadline')
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
        LIMIT 1
    )
    SELECT json_extract(doc,'$.mode') AS mode, max_score, t.key,
           CASE WHEN t.type='object' THEN
             CASE WHEN json_type(t.value,'$.weight') IN ('integer','real')
                    AND (SELECT COUNT(*) FROM json_each(t.value) WHERE key='weight')=1
                  THEN json_extract(t.value,'$.weight') END
           END AS weight
    FROM definitions LEFT JOIN json_each(doc,'$.tests') t ON 1
    WHERE n=1 AND json_type(doc,'$.tests')='array'
      AND json_array_length(doc,'$.tests') BETWEEN 0 AND 50
      AND json_extract(doc,'$.mode') IN ('template','direct')
      AND json_extract(doc,'$.language') IN ('c','cpp','python')
      AND (SELECT COUNT(*) FROM json_each(doc) WHERE key IN ('tests','language','mode'))=3
    ORDER BY t.key
"""


def case_weights(db, course, assignment):
    rows = db.execute(_LAYOUT, (course, assignment)).fetchall()
    if not rows:
        return {}
    first = rows[0]
    if first['mode'] == 'template':
        if first['key'] is None and first['max_score'] == 10:
            return {'compile': 2, 'execution': 3, 'output': 5}
        return {}
    if any(row['key'] != i or row['weight'] is None or not 0 < row['weight'] <= 10000
           for i, row in enumerate(rows)):
        return {}
    weights = {f'case_{i}': row['weight'] for i, row in enumerate(rows, 1)}
    if not math.isclose(sum(weights.values()), first['max_score'], rel_tol=1e-12):
        return {}
    return weights


def bound_cases(document):
    return list(dict.fromkeys(key for criterion in document['criteria']
                              if criterion['evaluator_kind'] == 'deterministic'
                              for key in criterion['evidence']['case_ids']))


def _valid_verdicts(weights, rubric, score):
    """Check consistency only. Never derive a case outcome from a score."""
    if not weights or rubric.keys() != set(weights) | {'compile'}:
        return False
    compile_item = rubric['compile']
    if 'compile' not in weights and ('max_score' in compile_item or 'score' in compile_item):
        return False
    if compile_item.get('status') not in ('passed', 'failed', 'blocked'):
        return False
    total = 0
    for key, weight in weights.items():
        item = rubric[key]
        status = item.get('status')
        if status not in ('passed', 'failed', 'blocked'):
            return False
        if key != 'compile' and compile_item['status'] != 'passed' and status != 'blocked':
            return False
        if key == 'output' and rubric['execution'].get('status') != 'passed' and status != 'blocked':
            return False
        if item.get('max_score') != weight or item.get('score') != (weight if status == 'passed' else 0):
            return False
        total += item['score']
    return math.isclose(total, score, rel_tol=1e-12)


def case_snapshot(state, db, document, submission):
    """Read within the caller's snapshot. Repeat under the course write lock."""
    keys = bound_cases(document)
    course = document['course_key']
    sid = submission['submission_id']
    receipt = state._review_receipt(db, course, sid)
    if (receipt['assignment_id'] != document['assignment_id']
            or any(receipt[field] != submission[field] for field in ('student_key', 'source_digest', 'received_at'))
            or receipt['state'] == 'rejected'):
        raise PlatformConflict('제출 정보가 변경되었습니다. 같은 제출을 다시 열어 주세요.')

    status, feedback = _review_feedback(db, course, receipt, exact_keys=True)
    verdicts, binding = {}, None
    if receipt['state'] in ('infra_failed', 'assessment_failed'):
        status = 'infrastructure_error'
    elif status == 'available':
        weights = case_weights(db, course, document['assignment_id'])
        rubric = feedback['rubric']
        if not _valid_verdicts(weights, rubric, receipt['score']):
            status = 'unavailable'
        else:
            record = db.execute("""
                SELECT g.result_id,g.created_at,g.published_at,t.release_id,
                       t.rubric_version,t.assessment_digest,t.dataset_digest
                FROM bundle_submission_results g JOIN bundle_submission_receipts t USING(submission_id)
                WHERE g.submission_id=?""", (sid,)).fetchone()
            if (not record or not isinstance(record['result_id'], str) or not record['result_id'].strip()
                    or not set(keys).intersection(weights)):
                status = 'unavailable'
            else:
                status = 'verified' if set(keys).issubset(weights) else 'partially_verified'
                binding = dict(record)
                for key in keys:
                    if key in weights:
                        verdict = rubric[key]['status']
                        verdicts[key] = 'infrastructure_error' if verdict == 'blocked' else verdict
    default = 'infrastructure_error' if status == 'infrastructure_error' else 'pending'
    tests = [{'case_id': key, 'status': verdicts.get(key, default)} for key in keys]
    # A pending/blocked snapshot is not an assertion that a test ran.
    prefix = 'result_' if binding else 'unverified_'
    handle = prefix + content_hash([course, document['assignment_id'], sid, receipt['student_id'],
                                    receipt['source_digest'], status, binding, tests])
    # Display-only comparison. Do not copy a student's grade into the private
    # ledger, derive test outcomes from it or persist a second gradebook.
    score = (receipt['score'], receipt['max_score']) if binding else None
    return {'status': status, 'grading_run_id': handle, 'tests': tests, 'published_score': score}
