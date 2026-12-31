"""Decode only public grading fields after the caller has authorized a result."""
import json

from . import platform_grader
from .assignment_documents import unique_document_fields


def read_public_grade(connection, row, *, exact_keys=False):
    # Stored JSON may escape Unicode. Bound bytes before decoding, even if an
    # old import bypassed the grader's 64 KiB limit on the public document.
    data = connection.execute("""
        SELECT CAST(rubric_json AS BLOB), CAST(diagnostics_json AS BLOB)
        FROM bundle_submission_results WHERE submission_id=?
          AND typeof(rubric_json)='text' AND typeof(diagnostics_json)='text'
          AND length(CAST(rubric_json AS BLOB)) + length(CAST(diagnostics_json AS BLOB)) <= 524288
          AND json_valid(rubric_json) AND json_valid(diagnostics_json)
        """, (row['submission_id'],)).fetchone()
    try:
        if data is None:
            raise ValueError()
        rubric, diagnostics = (json.loads(value.decode('utf-8'), object_pairs_hook=unique_document_fields)
                               for value in data)
        if not isinstance(rubric, dict) or not isinstance(diagnostics, list):
            raise ValueError()
        result = platform_grader.sanitize_grade_result({
            'score': row['score'], 'max_score': row['max_score'], 'rubric': rubric, 'diagnostics': diagnostics,
        }, assignment_max_score=row['max_score'])
        # A display label may be normalized or dropped for presentation. A
        # rubric case binding must never change identity in this projection.
        if exact_keys and rubric.keys() != result.rubric.keys():
            raise ValueError()
        return result
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise platform_grader.GradingError('invalid_grade_result', 'Stored grading feedback is unavailable') from None
