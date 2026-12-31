"""Read-only instructor source viewer; never extracts, renders or runs uploads."""
from html import escape
import hashlib
import difflib
import tarfile
import unicodedata
from urllib.parse import quote

from .platform_bundle import BundleError, BundleStorageError
from .platform_state import PlatformNotFound
from .web_theme import THEME_CSS
from .instructor_responsive import RESPONSIVE_CSS, result_table
from .instructor_page import InstructorPageFragment
from .instructor_feedback import REVIEW_CSS, render_case_changes, render_feedback
from .submission_presentation import instructor_stage, score_pair
from .student_portal_view import KST, instant

MAX_SOURCE_BYTES = 256 * 1024
# The authenticated instructor controller owns any editable forms and CSRF.
GUIDANCE_SLOT = '<!-- instructor-submission-guidance -->'
MAX_LINES = 5000
MAX_RENDERED_CODE_BYTES = 256 * 1024
MAX_DIFF_LINES = 1000

COMPARISON_CSS = """
.diff-added{background:var(--success-bg);color:var(--success)}.diff-removed{background:var(--error-bg);color:var(--error)}
.comparison-head{display:flex;flex-wrap:wrap;gap:12px 32px;align-items:center;margin:12px 0 20px}
.comparison-head>div{display:grid;min-width:0;gap:4px}
.comparison-head strong{font-size:1.2rem;font-variant-numeric:tabular-nums}
.comparison-head time,.comparison-note{font-size:.875rem;color:var(--muted)}
.comparison-head a{padding-block:6px;min-height:40px;display:inline-flex;align-items:center}
.comparison-head .compare-jump{min-height:44px;border:1px solid var(--border);border-radius:var(--radius-md);padding:8px 14px}
.comparison-grid{display:grid;align-items:start;gap:16px;grid-template-columns:minmax(0,1fr)}
.comparison-grid>section{margin:0;min-width:0}
.comparison-grid section>h2{font-size:1.18rem;margin:0 0 6px}
.comparison-grid .case-changes .results-region{background:none;padding:0;border:0;margin:0}
.change-objective{font-weight:400;line-height:1.45;margin-top:4px}
.comparison-grid .case-changes .result-table caption{padding:0 0 10px}
.case-changes .cell-value .check-again{color:var(--error)}
.case-changes .cell-value .resolved{color:var(--success)}
.comparison-grid .source-code{max-height:75vh;margin:12px 0}
.comparison-grid .source-code code{font-size:.8125rem}
.comparison-grid .source-files{margin:0}
#compare-files:focus,#compare-head:focus{outline:2px solid var(--focus);outline-offset:3px}
#compare-files,#compare-head{scroll-margin-block:20px}
@media(min-width:1200px){
 .comparison-grid:has(.case-changes){grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
}
@media(min-width:1101px){
 .case-changes .result-table thead th:first-child{width:38%}
 .case-changes .result-table th,.case-changes .result-table td{padding:8px 6px}
 .case-changes .result-table td .cell-value span{display:block;white-space:normal;font-size:.8125rem}
}
@media(max-width:1100px){
 .case-changes .result-table tbody tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 4px}
 .case-changes .result-table tbody tr th{grid-column:1/-1;display:block}
 .case-changes .result-table tbody th .cell-label{display:none}
 .case-changes .result-table tbody td{display:block;border:none;font-size:.875rem}
 .case-changes .result-table tbody td .cell-value span{display:block}
 .case-changes .result-table tbody td .cell-label{font-size:.8125rem;margin-bottom:4px}
}
@media(max-width:640px){
 .comparison-head{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 .comparison-head time{font-size:.8125rem}
 .comparison-head .compare-jump{justify-content:center}
 .comparison-grid>section{padding:14px}
}
"""


class ComparisonUnavailable(ValueError):
    """Safe user-facing explanation, never a raw archive or filesystem error."""


def attention_reason(state, score=None, max_score=None):
    if state in {'rejected', 'infra_failed', 'assessment_failed'}:
        return '처리 실패 · 확인 필요'
    if score is not None and max_score is not None and score < max_score:
        return '감점 · 확인 필요'
    if not state:
        return '미제출'
    if state not in {'published', 'graded'}:
        return '처리 중'
    return '채점 완료'


def _e(value):
    return escape(str(value if value is not None else ''), quote=True)


def _time(value):
    try:
        moment = instant(value) if isinstance(value, str) else None
        if moment is None or moment.tzinfo is None:
            return '시각 확인 필요'
        return f'<time datetime="{_e(value)}">{moment.astimezone(KST):%Y-%m-%d %H:%M:%S} KST</time>'
    except (ValueError, OverflowError):
        return '시각 확인 필요'


def _visible_controls(text):
    # Bidi overrides and zero-width control characters must not disguise source.
    return ''.join(f'\\u{ord(c):04x}' if unicodedata.category(c) in {'Cc', 'Cf'} and c not in '\n\t' else c
                   for c in text.replace('\r\n', '\n').replace('\r', '\n'))


def _source_preview(text, positions=()):
    lines = _visible_controls(text).split('\n')
    rendered, size = [], 0
    truncated = len(lines) > MAX_LINES
    marked = set()
    for number, line in enumerate(lines[:MAX_LINES], 1):
        numbered = f'{number:4} | {line}'
        escaped = _e(numbered)
        if number in positions:
            escaped = f'<span id="source-line-{number}" class="review-hit" tabindex="-1">{escaped}</span>'
        if size + len(escaped.encode('utf-8')) + 1 > MAX_RENDERED_CODE_BYTES:
            # One original character expands to at most six escaped UTF-8 bytes.
            # Trim before escaping, never through an HTML entity or UTF-8 sequence.
            remaining = max(0, (MAX_RENDERED_CODE_BYTES - size - 1) // 6)
            rendered.append(_e(numbered[:remaining]))
            truncated = True
            break
        if number in positions:
            marked.add(number)
        rendered.append(escaped)
        size += len(escaped.encode('utf-8')) + 1
    return '\n'.join(rendered), truncated, marked


def _comparison_source(store, row, entry):
    if entry is None:
        return ''
    if entry.size > MAX_SOURCE_BYTES:
        raise ComparisonUnavailable('파일이 256 KiB를 초과하여 비교를 생략합니다.')
    artifact = store.get(row['source_digest'])
    with tarfile.open(artifact.path, mode='r:gz') as archive:
        member = archive.getmember(entry.path)
        if not member.isfile() or member.size != entry.size:
            raise BundleStorageError('source changed')
        with archive.extractfile(member) as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) != entry.size or 'sha256:' + hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise BundleStorageError('source changed')
    if b'\x00' in raw:
        raise ComparisonUnavailable('바이너리 파일은 코드 비교를 제공하지 않습니다.')
    try:
        text = _visible_controls(raw.decode('utf-8-sig'))
    except UnicodeDecodeError:
        raise ComparisonUnavailable('UTF-8이 아닌 파일은 코드 비교를 제공하지 않습니다.') from None
    if len(text.splitlines()) > MAX_DIFF_LINES:
        raise ComparisonUnavailable('1,000줄을 초과하여 비교를 생략합니다. 제출 원본 화면에서 확인하세요.')
    return text


def render_comparison(state, store, course_key, submission_id, previous_id, file_index=None, *, fragment=False, review_query=''):
    suffix = _e(review_query)
    previous, current = state.get_instructor_submission_comparison(
        course_key=course_key, submission_id=submission_id, previous_id=previous_id)
    submissions = '/courses/' + quote(course_key, safe='') + '/instructor/submissions/'
    base = submissions + quote(submission_id, safe='')
    root = base + '/compare/' + quote(previous_id, safe='')
    body = (('' if fragment else f'<nav class="page-actions"><a href="{base}{suffix}">제출 이력으로 돌아가기</a></nav><h1>제출 코드 비교</h1>') +
            f'<h2 id="compare-head" tabindex="-1">{_e(current["student_key"])} · {_e(current["title"])}</h2>')
    before_score = '미확정' if previous['score'] is None else score_pair(previous['score'], previous['max_score'])
    after_score = '미확정' if current['score'] is None else score_pair(current['score'], current['max_score'])
    delta = '비교 불가'
    if previous['score'] is not None and current['score'] is not None and previous['max_score'] == current['max_score']:
        delta = f'{current["score"] - previous["score"]:+g}'
    body += (f'<div class="comparison-head"><div><a href="{submissions}{quote(previous_id, safe="")}{suffix}">이전 코드와 피드백</a>'
             f'<strong>{_e(before_score)}</strong>{_time(previous["received_at"])}</div>'
             f'<div><a href="{base}{suffix}">현재 코드와 피드백</a><strong>{_e(after_score)}</strong>{_time(current["received_at"])}</div>'
             f'<div><span>점수 증감</span><strong>{_e(delta)}</strong></div>'
             '<a class="compare-jump" href="#compare-files">코드 변화 보기 ↓</a></div>'
             '<div class="comparison-grid">')
    body += render_case_changes(previous, current)
    body += '<section id="compare-files" tabindex="-1" aria-label="코드 변화">'
    status = 200
    try:
        if store is None:
            raise BundleStorageError('source unavailable')
        artifacts = [store.get(row['source_digest']) for row in (previous, current)]
        if any(a.metadata.kind != 'submission' or a.digest != row['source_digest']
               for a, row in zip(artifacts, (previous, current))):
            raise BundleStorageError('not source')
        old, new = [{entry.path: entry for entry in a.metadata.files} for a in artifacts]
        paths = sorted(set(old) | set(new))
        if file_index is None and len(paths) == 1:
            file_index = 0
        if file_index is not None and not 0 <= file_index < len(paths):
            raise PlatformNotFound('file unavailable')
        start = ((file_index or 0) // 200) * 200
        if len(paths) > 1:
            body += '<h2>파일 변경 목록</h2><ul class="source-files">'
            for index in range(start, min(start + 200, len(paths))):
                name = paths[index]
                change = '추가' if name not in old else '삭제' if name not in new else '변경 없음' if old[name].sha256 == new[name].sha256 else '수정'
                body += f'<li>{change} · <a href="{root}/files/{index}{suffix}">{_e(_visible_controls(name))}</a></li>'
            body += '</ul>'
        if start:
            body += f'<a href="{root}/files/{start - 200}{suffix}">이전 파일 200개</a> '
        if start + 200 < len(paths):
            body += f'<a href="{root}/files/{start + 200}{suffix}">다음 파일 200개</a>'
        if current['source_digest'] == previous['source_digest']:
            if len(paths) == 1:
                body += '<h2>' + _e(_visible_controls(paths[0])) + '</h2>'
            body += '<p>두 제출은 동일한 소스입니다. 제출 시각과 접수번호는 별도로 보존됩니다.</p>'
        elif file_index is None:
            body += '<p>변경 내용을 볼 파일을 선택하세요.</p>'
        else:
            name = paths[file_index]
            body += '<h2>' + _e(_visible_controls(name)) + '</h2>'
            body += '<p class="comparison-note">− 이전 제출에서 삭제 · + 현재 제출에 추가</p>'
            try:
                before = _comparison_source(store, previous, old.get(name))
                after = _comparison_source(store, current, new.get(name))
                lines = difflib.unified_diff(before.splitlines(), after.splitlines(), fromfile='이전 제출', tofile='현재 제출', lineterm='')
                rendered, size = [], 0
                for line in lines:
                    escaped = _e(line)
                    if line.startswith(('+', '-')):
                        escaped = '<span class="' + ('diff-added' if line.startswith('+') else 'diff-removed') + '">' + escaped + '</span>'
                    size += len(escaped.encode('utf-8')) + 1
                    if size > MAX_RENDERED_CODE_BYTES:
                        body += '<p>비교 표시 한도(256 KiB)에 도달해 일부만 표시합니다.</p>'
                        break
                    rendered.append(escaped)
                body += ('<pre class="source-code" tabindex="0" role="region" aria-label="코드 변경 비교"><code>' + '\n'.join(rendered) + '</code></pre>') if rendered else '<p>정규화된 텍스트 내용에 차이가 없습니다.</p>'
            except ComparisonUnavailable as exc:
                body += '<p>' + _e(exc) + '</p>'
            body += ('<p class="comparison-note">줄바꿈은 정규화하여 비교합니다. '
                     '코드 변경과 점수 변화의 인과관계를 자동 판정하지 않습니다.</p>')
    except (BundleError, OSError, tarfile.TarError, KeyError):
        status = 503
        body += '<p role="alert">제출 원본을 읽을 수 없습니다. 보관 상태를 확인하세요.</p>'
    body += '<a href="#compare-head">점수로 돌아가기 ↑</a></section></div>'
    if fragment:
        return InstructorPageFragment('제출 코드 비교', body, status, COMPARISON_CSS)
    return status, ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>제출 코드 비교</title><style>body{margin:0;font:16px/1.6 system-ui}main{max-width:1200px;margin:24px auto;padding:24px}'
        + THEME_CSS + RESPONSIVE_CSS + COMPARISON_CSS + '</style></head><body class="responsive-instructor"><main>' + body + '</main></body></html>')


def _overview(row, history, root, best, stage, history_offset, suffix):
    score = '미확정' if row['score'] is None else score_pair(row['score'], row['max_score'])
    best_score = score_pair(best['score'], best['max_score']) if best else '기록 없음'
    selected = next((h for h in history if h['submission_id'] == row['submission_id']), None)
    version = f'#{selected["version"]} 제출' if selected else '선택한 제출'
    jump = ''
    if not history_offset and history and history[0]['submission_id'] != row['submission_id']:
        latest = quote(history[0]['submission_id'], safe='')
        jump = f' · <a href="{root.rsplit("/", 1)[0]}/{latest}{suffix}">최신 제출 보기</a>'
    return (f'<div class="review-head"><div><h2>{_e(row["student_key"])} · {_e(row["title"])}</h2>'
            f'<p>{version} · {_e(stage(row))}{jump}</p><p>{_time(row["received_at"])}</p></div>'
            f'<div class="review-score"><div><span>선택한 제출</span><strong>{_e(score)}</strong></div>'
            f'<div><span>이전 최고점</span><strong>{_e(best_score)}</strong></div></div></div>')


def _preview_file(artifact, entry, positions):
    if entry.size > MAX_SOURCE_BYTES:
        return '<p>256 KiB를 초과하여 웹 미리보기를 제공하지 않습니다.</p>', set()
    with tarfile.open(artifact.path, mode='r:gz') as archive:
        member = archive.getmember(entry.path)
        if not member.isfile() or member.size != entry.size:
            raise BundleStorageError('source changed')
        with archive.extractfile(member) as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) != entry.size or 'sha256:' + hashlib.sha256(raw).hexdigest() != entry.sha256:
        raise BundleStorageError('source changed')
    try:
        text = raw.decode('utf-8-sig', errors='strict') if b'\x00' not in raw else None
    except UnicodeDecodeError:
        text = None
    if text is None:
        return '<p>바이너리 또는 UTF-8이 아닌 파일은 미리보기를 제공하지 않습니다.</p>', set()
    preview, truncated, marked = _source_preview(text, positions)
    html = ('<pre class="source-code" tabindex="0" role="region" aria-label="제출 코드 원문 · 가로 스크롤 가능">'
            '<code>' + preview + '</code></pre>')
    if truncated:
        html += '<p>표시 한도(5,000줄 또는 변환 후 256 KiB)에 도달해 일부만 표시합니다.</p>'
    html += '<p class="hint">줄 번호 표시 · 제어/방향 전환 문자는 \\uXXXX로 표시합니다.</p>'
    return html, marked


def _review_source(row, store, root, file_index, suffix):
    if store is None:
        raise BundleStorageError('source storage unavailable')
    artifact = store.get(row['source_digest'])
    if artifact.metadata.kind != 'submission' or artifact.digest != row['source_digest']:
        raise BundleStorageError('not the selected source bundle')
    files = artifact.metadata.files
    if file_index is not None and not 0 <= file_index < len(files):
        raise PlatformNotFound('file not found')
    index_for = {entry.path: n for n, entry in enumerate(files)}
    feedback = row.get('public_feedback') if row.get('feedback_state') == 'available' else None
    positions = {}
    if feedback:
        for item in (*feedback['rubric'].values(), *feedback['diagnostics']):
            if item.get('path') in index_for and item.get('line'):
                positions.setdefault(item['path'], set()).add(item['line'])
        if file_index is None:
            # Prefer a diagnostic in this receipt. Never open a similarly named
            # file from a different directory or fetch a student-supplied URL.
            file_index = next((index_for[path] for path in (*positions, 'main.py', 'main.cpp', 'main.c')
                               if path in index_for), None)
    source = ''
    selected, marked = None, set()
    if file_index is not None:
        entry = files[file_index]
        selected = entry.path
        preview, marked = _preview_file(artifact, entry, positions.get(selected, ()))
        source = ('<div class="review-panel review-source" id="review-source">'
                  f'<div class="review-file-title"><h3>제출 코드 · <code>{_e(_visible_controls(selected))}</code></h3>'
                  f'<a href="{root}/files/{file_index}/download">원본 다운로드</a></div>' + preview + '</div>')

    def location(item):
        path, line = item.get('path'), item.get('line')
        if not path:
            return ''
        label = _e(path)
        if line:
            label += f':{line}'
            if item.get('column'):
                label += f':{item["column"]}'
        if path == selected and line in marked:
            return f'<a class="review-location" href="#source-line-{line}">{label}</a>'
        if path != selected and path in index_for:
            return f'<a class="review-location" href="{root}/files/{index_for[path]}{suffix}#review-source">{label}</a>'
        return f'<span class="review-location">{label}</span>'

    assessment = render_feedback(row, location)
    if source and feedback:
        workbench = '<div class="review-workbench">' + assessment + source + '</div>'
    else:
        workbench = assessment + source
    start = ((file_index or 0) // 200) * 200
    listing = (f'<div class="review-files" id="review-files"><h3>제출 파일 · {len(files)}개</h3>'
               f'<p>원본 SHA-256 <code>{_e(artifact.digest)}</code></p><ul class="source-files">')
    for index in range(start, min(start + 200, len(files))):
        entry = files[index]
        label = _visible_controls(entry.path)
        label = label[:200] + '…' if len(label) > 200 else label
        listing += (f'<li><a href="{root}/files/{index}{suffix}#review-source">{_e(label)}</a> ({entry.size} bytes) '
                    f'· <a href="{root}/files/{index}/download">원본 파일 다운로드</a></li>')
    listing += '</ul>'
    if start:
        listing += f'<a href="{root}/files/{start - 200}{suffix}#review-files">이전 파일 200개</a> '
    if start + 200 < len(files):
        listing += f'<a href="{root}/files/{start + 200}{suffix}#review-files">다음 파일 200개</a>'
    if not files:
        listing += '<p>제출된 파일이 없습니다.</p>'
    elif file_index is None:
        listing += '<p>위에서 확인할 파일을 선택하세요.</p>'
    return workbench, listing + '</div>'


def render_review(state, store, course_key, submission_id, file_index=None, history_offset=0, *, fragment=False, review_query=''):
    suffix = _e(review_query)
    row, history = state.get_instructor_submission_review(
        course_key=course_key, submission_id=submission_id, offset=history_offset, include_feedback=True)
    base = '/courses/' + quote(course_key, safe='') + '/instructor'
    root = base + '/submissions/' + quote(submission_id, safe='')
    def stage(attempt):
        return instructor_stage(attempt['state'], valid_score=attempt['score'] is not None,
                                published_at=attempt['published_at'], assignment_ready=row['assignment_ready'])

    body = ('' if fragment else f'<p><a href="{base}">수업 관리</a> · <a href="{base}/submissions">제출·채점 현황</a></p><h1>제출 코드 확인</h1>')
    best = state.get_bundle_previous_best(submission_id)
    body += _overview(row, history, root, best, stage, history_offset, suffix)
    if fragment and not history_offset:
        body += GUIDANCE_SLOT
    status = 200
    try:
        workbench, listing = _review_source(row, store, root, file_index, suffix)
        body += workbench
    except (BundleError, OSError, tarfile.TarError, KeyError):
        status, listing = 503, ''
        body += '<p class="error" role="alert">제출 원본을 읽을 수 없습니다. 보관 상태를 확인하고 다시 시도하세요.</p>'
    body += (f'<div class="page-actions"><a href="{root}/download.zip">이 접수의 제출 원본 ZIP 다운로드</a>'
             '<a href="#review-history">제출 이력·코드 비교</a></div>')
    if row['failure_code']:
        body += f'<p class="error">실패 코드: {_e(row["failure_code"])}</p>'
    body += listing
    body += '<details id="review-history"' + (' open' if file_index is None else '') + '><summary>이 학생의 동일 과제 제출 이력 (100건씩)</summary>'
    timeline = []
    for item in history[:100]:
        url = base + '/submissions/' + quote(item['submission_id'], safe='')
        delta = '—'
        if item['score'] is not None and item['previous_score'] is not None and item['max_score'] == item['previous_max_score']:
            delta = f'{item["score"] - item["previous_score"]:+g}'
        earned = '미확정' if item['score'] is None else score_pair(item['score'], item['max_score'])
        comparison = '첫 제출'
        if item['previous_id']:
            comparison = f'<a href="{url}/compare/{quote(item["previous_id"], safe="")}{suffix}">직전 제출과 코드 비교</a>'
            if item['source_digest'] == item['previous_digest']:
                comparison += '<br>동일 소스 재제출'
        timeline.append((f'<a href="{url}{suffix}">#{item["version"]} 제출' + (' · 선택됨' if item['submission_id'] == submission_id else '') + '</a>',
                         _time(item['received_at']), '<code>' + _e(item['source_digest']) + '</code>',
                         _e(earned), _e(delta), _e(stage(item)), comparison,
                         f'<a href="{url}/download.zip">원본 ZIP 다운로드</a>'))
    body += result_table(('접수 순번', '제출 시각 (한국 시간)', '코드 버전 (SHA-256)', '점수', '직전 대비 증감', '상태', '코드 비교', '원본 다운로드'), timeline, '학생별 점수·코드 변경 이력')
    body += '<p>순번은 보관된 접수 순서이며 SHA-256은 제출 묶음의 식별값입니다. 증감은 바로 이전 제출과 같은 배점일 때만 계산합니다. 미채점·실패·배점 변경은 0점으로 간주하지 않습니다. 과제 릴리스별 이력이며 과거에 중복 처리된 제출 클릭은 복원할 수 없습니다.</p>'
    if history_offset:
        body += f'<a href="{root}/history/{max(0, history_offset - 100)}{suffix}">더 최근 제출 100건</a> '
    if len(history) > 100:
        body += f'<a href="{root}/history/{history_offset + 100}{suffix}">이전 제출 100건</a>'
    body += '</details>'
    body += ('<details><summary>접수 정보와 점수 기준</summary>'
             f'<p>과제 {_e(row["assignment_key"])} / 릴리스 {_e(row["release_id"])}</p>'
             f'<p>제출 ID <code>{_e(submission_id)}</code> · {_e(attention_reason(row["state"], row["score"], row["max_score"]))}</p>'
             '<p>선택한 제출 이전 최고점: ' + (f'{score_pair(best["score"], best["max_score"])} · {_time(best["received_at"])} (공개 결과만)' if best else '이전 공개 점수 없음') + '</p>'
             '<p>제출 당시 원본을 읽기 전용으로 표시합니다. 열람만으로 코드가 실행되거나 점수가 바뀌지 않습니다. '
             '감점이나 실패는 부정행위 판정이 아닙니다. 비공개 채점 자료는 포함하지 않습니다.</p></details>')
    if fragment:
        return InstructorPageFragment('제출 코드 확인', body, status, REVIEW_CSS)
    style = ('body{margin:0;font:16px/1.6 system-ui}main{max-width:1200px;margin:24px auto;padding:24px}'
             'code{overflow-wrap:anywhere}li{margin:6px 0}a{overflow-wrap:anywhere}.notice{padding:16px}' + THEME_CSS + RESPONSIVE_CSS + REVIEW_CSS)
    return status, ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<title>제출 코드 확인 · Autograde</title><style>' + style + '</style></head>'
                    '<body class="responsive-instructor"><main>' + body + '</main></body></html>')
