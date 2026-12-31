"""Instructor-only evidence from completed Python example checks."""
from html import escape
import math


def _points(value):
    return type(value) in (int, float) and 0 <= value <= 500000 and math.isfinite(value)


def validated_examples(draft, job):
    """Confirm which tests distinguish the examples, even when total points agree."""
    from .assignment_admin import valid_python_feedback
    from .assignment_admin_operations import python_scores_match

    tests = draft.get('tests') or []
    if (draft.get('language') != 'python' or draft.get('mode') != 'direct'
            or draft.get('result_policy') not in ('immediate', 'after_deadline')
            or draft.get('published_assignment_id') or draft.get('validation_outdated')
            or job.get('status') != 'succeeded' or job.get('revision') != draft.get('revision')
            or not job.get('job_id') or job['job_id'] != (draft.get('latest_check') or {}).get('job_id')
            or not 1 <= len(tests) <= 50 or not _points(draft.get('negative_score'))
            or any(not _points(t.get('weight')) or not t['weight'] or type(t.get('public')) is not bool
                   for t in tests)):
        return ''
    cases = (job.get('details') or {}).get('cases') or []
    if ([c.get('case') for c in cases] != ['solution', 'negative']
            or any(c.get('passed') is not True or c.get('reason') for c in cases)):
        return ''
    rubric = cases[1].get('preview')
    if not valid_python_feedback(rubric, draft):
        return ''
    points = [rubric[f'case_{i}']['score'] for i in range(1, len(tests) + 1)]
    total = math.fsum(t['weight'] for t in tests)
    if any(not _points(case.get(field)) or not python_scores_match(case[field], score, total)
           for case, score in zip(cases, (total, math.fsum(points)))
           for field in ('score', 'expected_score')):
        return ''
    groups, rows, different = [], [], []
    for public, name in ((True, '공개'), (False, '비공개')):
        indices = [i for i, test in enumerate(tests) if test['public'] == public]
        if indices:
            earned = math.fsum(points[i] for i in indices)
            maximum = math.fsum(tests[i]['weight'] for i in indices)
            groups.append(f'{name} {earned:.12g} / {maximum:.12g}점')
    for i, (test, score) in enumerate(zip(tests, points)):
        visibility = '공개' if test['public'] else '비공개'
        title = escape(str(test.get('title') or '제목 없음'))
        if not score:
            different.append(str(i + 1))
        rows.append(f'<li><a href="#test_{i}_output" data-check-edit>{i+1}번 · {visibility} · {title}</a>'
                    f'<span class="verdict {"match" if score else "mismatch"}">'
                    f'{"출력 일치" if score else "출력 불일치"}</span>'
                    f'<span>{score:.12g} / {test["weight"]:.12g}점</span></li>')
    return ('<section class="check-breakdown" data-check-passed aria-label="정답과 오답 비교">'
            '<h4>어떤 테스트에서 오답을 가려냈나요?</h4>'
            f'<p>정답은 {len(tests)}개 모두 통과했습니다. 오답은 <strong>{", ".join(different)}번</strong>에서 '
            '출력이 달랐습니다.</p>'
            f'<p>오답 점수 · {" · ".join(groups)}</p>'
            '<details><summary>오답의 테스트별 결과 보기</summary>'
            '<p class="hint">의도한 테스트에서 오답을 가려냈는지 확인하세요. 항목을 선택하면 예상 출력으로 이동합니다.</p>'
            f'<ol>{"".join(rows)}</ol></details></section>')


def score_breakdown(draft, job):
    """Map a complete ordered check to editable tests only on its original revision."""
    latest = draft.get('latest_check') or {}
    if (draft.get('language') != 'python' or draft.get('mode') != 'direct'
            or draft.get('published_assignment_id') or draft.get('validation_outdated')
            or job.get('status') != 'failed' or job.get('revision') != draft.get('revision')
            or not job.get('job_id') or job['job_id'] != latest.get('job_id')):
        return ''
    tests = draft.get('tests') or []
    if not 1 <= len(tests) <= 50:
        return ''
    cases = [case for case in (job.get('details') or {}).get('cases', []) if case.get('passed') is False]
    if len(cases) != 1:
        return ''
    case = cases[0]
    statuses = case.get('test_statuses')
    expected, actual = case.get('expected_score'), case.get('score')
    if (case.get('case') not in ('negative', 'solution') or case.get('reason')
            or not isinstance(statuses, list) or len(statuses) != len(tests)
            or any(s not in ('passed', 'failed') for s in statuses)
            or not all(_points(v) for v in (actual, expected)) or actual == expected
            or not all(_points(t.get('weight')) and t['weight'] > 0 for t in tests)):
        return ''
    negative = case['case'] == 'negative'
    label = '오답' if negative else '정답'
    matches = statuses.count('passed')
    intro = (f'{label} 예제의 기대 점수는 {expected:g}점이고 실제 점수는 {actual:g}점입니다. '
             f'{len(tests)}개 중 {matches}개에서 출력이 일치했습니다.')
    edit = ''
    if negative and matches == len(tests):
        advice = ('현재 테스트로는 정답과 오답을 구별할 수 없습니다. 오답 기대 점수는 만점으로 설정할 수 없습니다. ')
        if len(tests) < 50:
            advice += '오답에서만 결과가 달라지는 경계값을 테스트에 추가하거나 오답 코드를 수정하세요.'
            edit = (f'<a class="button secondary" href="#test_{len(tests)}_title" '
                    'data-check-edit data-check-add>테스트 추가</a>')
        else:
            advice += '테스트 50개를 모두 사용했습니다. 아래에서 기존 테스트를 선택해 경계값을 넣거나 오답 코드를 수정하세요.'
    elif negative:
        advice = ('오답이 의도한 테스트에서만 틀렸다면 기대 점수를 실제 점수로 변경하세요. '
                  '다른 테스트도 통과했거나 놓쳤다면 오답 코드와 해당 테스트를 확인하세요.')
        edit = '<a class="button secondary" href="#negative_score" data-check-edit>오답 기대 점수 수정</a>'
    else:
        advice = '정답은 모든 테스트를 통과해야 합니다. 출력이 다른 테스트의 예상값, 공백과 마지막 줄바꿈을 확인하세요.'
    rows = []
    for i, (test, status) in enumerate(zip(tests, statuses)):
        passed = status == 'passed'
        points = test['weight']
        title = escape(str(test.get('title') or '제목 없음'))
        rows.append(f'<li><a href="#test_{i}_output" data-check-edit>케이스 {i+1} · {title}</a>'
                    f'<span class="verdict {"match" if passed else "mismatch"}">'
                    f'{"출력 일치" if passed else "출력 불일치"}</span>'
                    f'<span>{points if passed else 0:g} / {points:g}점</span></li>')
    return (f'<section class="check-breakdown" data-check-breakdown aria-label="{label} 예제 검증 상세">'
            f'<h4>{label} 예제에서 점수가 달라진 이유</h4><p>{intro}</p>'
            f'<p>{advice}</p><p class="hint">케이스를 선택하면 해당 테스트 편집란으로 이동합니다.</p>'
            f'<ol>{"".join(rows)}</ol><div class="actions">{edit}'
            '<a href="#draft-grading">채점 코드 확인</a></div>'
            '<p class="hint">수정한 영역을 저장하고 서버 검증을 다시 시작하세요. 검증만으로 학생에게 공개되지 않습니다.</p>'
            '</section>')
