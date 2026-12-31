"""Read-only, pre-publication review of an actual validated Python release."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import PurePosixPath
import tarfile
from urllib.parse import urlencode

from . import python_lab_browser
from .assignment_admin import practice_examples, valid_python_feedback
from .assignment_documents import starter_readme
from .instructor_assignment_catalog import assignment_catalog_context, assignment_context_url
from .instructor_assignment_downloads import InstructorAssignmentDownloads
from .instructor_assignment_handoff import starter_size_warning
from .instructor_page import InstructorPageFragment
from .platform_bundle import BundleError, BundleStore
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .python_lab_export import normalized_starter


def _e(value):
    return escape(str(value), quote=True)


def _negative(draft):
    job = draft.get("latest_check") or {}
    return next((c for c in job.get("details", {}).get("cases", ())
                 if c.get("case") == "negative" and c.get("passed") is True), {})


def needs_feedback_check(draft):
    return (draft["language"] == "python" and draft["result_policy"] != "score_only"
            and not valid_python_feedback(_negative(draft).get("preview"), draft))


def preview_link(draft, path, context):
    job = draft.get("latest_check") or {}
    if draft["language"] != "python" or not job.get("job_id"):
        return ""
    query = urlencode(dict(revision=draft["revision"], check=job["job_id"],
                           **assignment_catalog_context(context)))
    guidance = '브라우저로 수업할 때는 미리보기에서 실습 자료와 서버 준비 상태도 확인하세요.'
    if draft.get("mode") == "direct" and not practice_examples(draft):
        guidance = ('브라우저 실습에 필요한 연습 예제가 없습니다. '
                    '<a href="#test_0_title">테스트·배점 직접 편집</a>에서 공개할 연습 예제를 선택하세요. '
                    'IDE 전용 과제는 그대로 공개할 수 있습니다.')
    return (f'<div class="notice"><strong>공개 전 학생 화면 확인</strong>'
            f'<p>저장 버전 {draft["revision"]}의 배포 파일과 결과 공개 범위를 확인하세요. '
            '저장하지 않은 입력은 포함되지 않습니다. 학생의 수령·제출 기록은 생기지 않습니다.</p>'
            f'<p>{guidance}</p>'
            f'<a class="ui-action secondary" data-student-preview-link target="_blank" rel="noopener noreferrer" '
            f'href="{_e(path + "/student-preview?" + query)}">학생 화면 미리보기 ↗</a>'
            '<div role="status" data-student-preview-status></div></div>')


def _validated(admin, course, draft_id, query):
    """Pin both the draft and its check. A recheck can keep the same revision."""
    admin._course(course, publishing=True)
    with admin.state._connection() as conn:
        conn.execute("BEGIN")
        draft = admin.get_draft(course, draft_id, _connection=conn)
        if draft["language"] != "python" or not admin.python_enabled:
            raise PlatformNotFound()
        job = draft["latest_check"]
        if (not draft["can_publish"] or str(draft["revision"]) != query.get("revision")
                or job["job_id"] != query.get("check") or job["course_key"] != course):
            raise PlatformConflict()
        release = admin._release(conn, course, job["assignment_id"])
        checked = conn.execute(
            "SELECT status FROM bundle_release_checks WHERE assignment_id=? ORDER BY id DESC LIMIT 1",
            (job["assignment_id"],)).fetchone()
        if (not checked or checked[0] != "passed" or not release["active"] or release["ready"]
                or release["release_id"] != f'revision-{draft["revision"]}-{job["job_id"]}'
                or release["environment_package"] != "python-3.12"
                or release["rubric_version"] != "fixed-stdio-oci-v1"
                or release["runner_image"] != admin.runner_image
                or any(release[k] != draft[k] for k in ("result_policy", "title", "max_score", "opens_at", "due_at"))):
            raise PlatformConflict()
        # Recheck older jobs against the current accidental-disclosure guard.
        admin._check_python_starter(conn, draft_id, draft)
        return draft, release["starter_digest"]


def _files(web, digest, draft):
    # A preview must not issue a claim, obtain a device session or log a download.
    store = web.bundle_store or BundleStore(web.assignments.paths.bundles)
    _, files, _ = InstructorAssignmentDownloads(web.assignments, store)._bundle(digest, "starter")
    if (files.get("README.md") != starter_readme(draft).encode()
            or "main.py" not in files or len(files["main.py"]) > 512 * 1024
            or any(name != "main.py" and PurePosixPath(name).suffix.lower() not in {".md", ".txt"}
                   for name in files)):
        raise ValueError("starter")
    return files


def _when(value, default):
    if not value:
        return default
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return instant.astimezone(timezone(timedelta(hours=9))).strftime("%Y.%m.%d %H:%M KST")


def _student_files(files, draft):
    examples = len(practice_examples(draft))
    note = f'제출 전 연습 예제 {examples}개' if examples else '지정된 연습 예제 없음'
    body = (
        '<section class="preview-panel" id="receive" data-preview-before>'
        '<span class="ui-badge" data-tone="info">01 &nbsp; 과제 수령</span>'
        '<h3>학생이 받는 파일</h3>'
        f'<p class="hint">{len(files)}개 파일 · {note}</p>'
        '<div class="preview-file"><h4>README.md</h4>'
        '<label><input type="checkbox" data-preview-expand> 설명 전체 펼치기</label></div>'
        f'<pre tabindex="0" aria-label="학생용 문제 설명"><code data-preview-readme>{_e(files["README.md"].decode())}</code></pre>'
        '<h4>main.py</h4>'
        f'<pre tabindex="0" aria-label="학생용 시작 코드"><code data-preview-source>{_e(files["main.py"].decode())}</code></pre>'
    )
    extra = sorted(files.keys() - {"main.py", "README.md"})
    if extra:
        body += '<p class="notice warning">추가 문서도 학생에게 전달됩니다. 정답이나 비공개 입력이 없는지 확인하세요.</p>'
        remaining = 128 * 1024
        for name in extra:
            content = files[name]
            body += f'<details><summary>{_e(name)} · {len(content):,} B</summary>'
            try:
                if len(content) > remaining or b"\0" in content:
                    raise ValueError()
                body += '<pre tabindex="0"><code>' + _e(content.decode("utf-8-sig")) + '</code></pre>'
                remaining -= len(content)
            except ValueError:
                body += '<p>크기 또는 인코딩 때문에 표시할 수 없습니다. 업로드한 원본에서 이 문서를 확인하세요.</p>'
            body += '</details>'
    return body + '</section>'


def _result(draft, deadline):
    # Use the actual sanitized response from the instructor's negative example.
    # Never rebuild feedback from raw tests or interpolate solution code here.
    negative = _negative(draft)
    body = ('<section class="preview-panel" id="result" data-preview-result>'
            '<span class="ui-badge" data-tone="info">02 &nbsp; 공식 제출</span>'
            '<h3>채점 후 학생이 보는 결과</h3>')
    policy = draft["result_policy"]
    if policy == "after_deadline":
        body += (f'<p class="notice warning">마감 전에는 공개 대기 상태만 표시됩니다. '
                 f'아래는 {deadline} 이후 공개될 결과입니다.</p>')
    if negative:
        body += (f'<div class="preview-score"><span>검증용 오답</span>'
                 f'<strong>{negative["score"]:g} / {draft["max_score"]:g}점</strong></div>')
    if policy == "score_only":
        return body + '<p>점수만 공개합니다. 평가 항목, 입출력 비교와 힌트는 학생에게 표시되지 않습니다.</p></section>'
    rubric = negative.get("preview")
    if "preview" not in negative:
        return body + ('<p class="notice warning">이 검증에는 학생용 피드백 기록이 없습니다. '
                       '과제 작성 화면의 4단계에서 현재 저장 버전을 다시 검증하세요.</p></section>')
    if not valid_python_feedback(rubric, draft):
        raise ValueError("Invalid cached grading feedback")
    failures = [item for item in rubric.values() if item["status"] == "failed"]
    body += (f'<p class="hint">수정 필요 {len(failures)}개 · 항목을 펼쳐 평가 요소와 안내를 확인하세요.</p>')
    order = {"failed": 0, "blocked": 1, "passed": 2}
    labels = {"passed": "통과", "blocked": "미실행", "failed": "수정 필요"}
    for number, check in enumerate(sorted(rubric.values(), key=lambda item: order[item["status"]])):
        status = check["status"]
        tone = {"passed": "success", "blocked": "warning", "failed": "error"}[status]
        label = _e(check["title"])
        if check.get("line"):
            label += ' · ' + _e(check["line"]) + '행'
        if "score" in check and "max_score" in check:
            label += f' · {check["score"]:g}/{check["max_score"]:g}점'
        body += (f'<details{" open" if not number else ""}><summary><span class="ui-badge" '
                 f'data-tone="{tone}">{labels[status]}</span> {label}</summary>'
                 f'<p class="preview-text">{_e(check["feedback"])}</p>')
        if check.get("hint"):
            body += f'<p class="preview-text notice">{_e(check["hint"])}</p>'
        body += '</details>'
    return body + '</section>'


def _browser_checks(admin, draft, files):
    """Check the same student files for both the preview and the final decision."""
    main = normalized_starter(files["main.py"])
    units = len(main.encode("utf-16-le")) // 2
    changes = []
    if set(files) != {"README.md", "main.py"}:
        changes.append("추가 문서는 강의자료로 옮기고 README.md와 main.py만 남기세요.")
    if units > 24_000:
        changes.append(f"main.py를 {units:,}자에서 24,000자 이내로 줄이세요.")
    size_warning = starter_size_warning(len(main.encode("utf-8")))
    if size_warning:
        changes.append(size_warning)
    if "\0" in main:
        changes.append("main.py에서 NUL 문자를 제거하세요.")
    try:
        python_lab_browser._template(admin)
    except python_lab_browser.LabUnavailable:
        runtime = False
    else:
        runtime = True
    return len(practice_examples(draft)), changes, runtime


def practice_draft_notice(policy):
    if policy == "immediate":
        text = ("학생은 직접 선택해 서버에 main.py 임시본 한 개를 저장할 수 있습니다. "
                "교수자 명단과 채점 이력에는 공식 제출만 반영됩니다.")
    else:
        text = "점수와 피드백을 즉시 공개하지 않는 과제에서는 서버 임시 저장이 제공되지 않습니다."
    return f'<p class="hint" data-practice-draft-notice>{text}</p>'


def publication_controls(draft):
    if draft["mode"] != "direct" or not practice_examples(draft):
        return ""
    job = draft.get("latest_check") or {}
    if not job.get("job_id"):
        return ""
    upcoming = bool(draft.get("opens_at") and draft["opens_at"] > utc_iso())
    when = _when(draft["opens_at"], "") + " 시작" if upcoming else "공개 즉시 시작"
    mode = "schedule" if upcoming else "browser"
    button = "과제 공개 및 브라우저 실습 예약" if upcoming else "과제와 브라우저 실습 함께 공개"
    return (f'<fieldset data-publication-choice data-browser-button="{button}">'
            f'<legend>학생 제출 방식 · {when}</legend>'
            f'<input type="hidden" name="browser_check" value="{_e(job["job_id"])}">'
            '<label><input type="radio" name="delivery" value="ide" autocomplete="off" checked> IDE 전용</label>'
            f'<label><input type="radio" name="delivery" value="{mode}" autocomplete="off"> '
            '브라우저 + IDE</label>'
            '<div data-browser-consent><p>브라우저 실습을 선택하면 아래 두 항목을 모두 확인하세요. '
            '준비가 되지 않으면 과제도 공개되지 않습니다.</p>'
            '<label><input type="checkbox" name="confirm_practice" autocomplete="off" value="yes"> '
            '수강생에게 문제, 시작 코드와 공개 연습 예제를 ZIP으로 제공합니다.</label>'
            '<label><input type="checkbox" name="confirm_web" autocomplete="off" value="yes"> '
            '학생이 웹에서 제출한 코드도 공식 채점하고 성적에 반영합니다.</label>'
            + practice_draft_notice(draft.get("result_policy")) + '</div></fieldset>')


def prepare_publication(web, course, draft_id, revision, form):
    """Resolve a browser choice without granting anything or holding a write lock."""
    from .python_web_policy import BrowserPublication

    delivery = form.get("delivery")
    if delivery in (None, "ide"):
        if ("confirm_practice" in form or "confirm_web" in form
                or delivery is None and "browser_check" in form):
            raise ValueError("학생 제출 방식을 다시 선택하세요.")
        return None
    if (delivery not in ("browser", "schedule") or form.get("confirm_practice") != "yes"
            or form.get("confirm_web") != "yes" or not form.get("browser_check")):
        raise ValueError("브라우저 실습의 연습 ZIP 배포와 웹 제출 성적 반영을 모두 확인하세요.")
    try:
        draft, digest = _validated(web.assignments, course, draft_id,
                                   {"revision": str(revision), "check": form["browser_check"]})
        files = _files(web, digest, draft)
        examples, changes, runtime = _browser_checks(web.assignments, draft, files)
    except PlatformConflict:
        raise PlatformConflict("초안의 검증본 또는 공개 상태가 변경되었습니다. 최신 상태를 확인하세요.") from None
    except (ValueError, OSError, BundleError, tarfile.TarError, KeyError, TypeError):
        raise PlatformConflict("학생용 자료를 확인할 수 없습니다. 학생 화면 미리보기에서 배포 파일을 확인하세요.") from None
    if not examples or draft["mode"] != "direct":
        raise PlatformConflict("테스트·배점에서 공개 연습 예제를 한 개 이상 선택하고 다시 검증하세요.")
    if changes:
        raise PlatformConflict(" ".join(changes))
    if not runtime:
        raise PlatformConflict("운영자에게 브라우저용 Python 실습 환경 설치와 버전 확인을 요청하세요.")
    job = draft["latest_check"]
    return BrowserPublication(job["job_id"], job["assignment_id"], digest, draft["opens_at"],
                              draft["due_at"], delivery == "schedule")


def _browser_readiness(admin, draft, files, path, new_path):
    """Advisory only. Inspect the verified student bundle, never the private answer or original upload."""
    examples, changes, runtime = _browser_checks(admin, draft, files)
    if examples:
        exercise = f'학생에게 공개할 예제 {examples}개'
    elif draft["mode"] == "direct":
        exercise = ('한 항목에서 ‘학생에게 이 케이스 공개’와 ‘제출 전 연습 예제로 제공’을 모두 선택하세요.'
                    f'<a class="ui-action secondary" href="{_e(path)}#test_0_title">테스트·배점 수정</a>')
    else:
        exercise = ('고정 예제에는 연습 항목을 추가할 수 없습니다. '
                    f'<a class="ui-action secondary" href="{_e(new_path)}#assignment-author">직접 작성으로 새 과제 만들기</a>')

    package = "README.md와 main.py 두 파일 · 시작 코드 길이 적합"
    if changes:
        package = (" ".join(changes) +
                   f'<a class="ui-action secondary" href="{_e(path)}#draft-starter">학생 배포 자료 수정</a>')

    checks = (
        ("examples", "연습 예제", bool(examples), exercise),
        ("files", "학생용 ZIP", not changes, package),
        ("runtime", "실습 서버", runtime, "브라우저용 Python 실행 환경 확인" if runtime else
         "운영자에게 서버용 Python 실습실 설치와 버전 확인을 요청하세요."),
    )
    passed = sum(ok for _, _, ok, _ in checks)
    rows = "".join(
        f'<li data-lab-check="{key}"><strong>{label}</strong>'
        f'<span class="ui-badge" data-tone="{"success" if ok else "warning"}">'
        f'{"확인" if ok else "준비 필요"}</span><p>{detail}</p></li>'
        for key, label, ok, detail in checks
    )
    if passed == len(checks):
        next_step = ('공개 단계에서 ‘브라우저 + IDE’를 선택하고 연습 ZIP 배포와 웹 제출 성적 반영을 확인하세요. '
                     '공개 후 수령 기간 전에는 ‘브라우저 실습 설정’에서 예약을 관리할 수 있습니다. '
                     '수령 중에는 연습 ZIP 공유와 웹 제출의 성적 반영을 확인하고 허용하세요. 이 점검으로는 권한이 변경되지 않습니다.')
    else:
        next_step = ('IDE 전용 과제는 그대로 공개할 수 있습니다. 브라우저에서도 실습하려면 공개 전에 표시된 항목을 준비하세요.')
        if not examples or changes:
            next_step += ' 과제 자료를 수정하면 저장하고 다시 검증하세요.'
    return ('<aside class="preview-lab" data-browser-readiness aria-labelledby="preview-lab-heading">'
            f'<h3 id="preview-lab-heading">교수자용 · 브라우저 실습 사전 점검 {passed}/{len(checks)}</h3>'
            f'<ul>{rows}</ul><p>{next_step}</p></aside>')


def _page(draft, files, path, readiness):
    start = _when(draft["opens_at"], "공개 즉시")
    deadline = _when(draft["due_at"], "마감 없음")
    policy = {"score_only": "점수만 공개", "immediate": "채점 직후 공개",
              "after_deadline": "마감 후 공개"}[draft["result_policy"]]
    body = (f'<div class="preview-heading"><span class="ui-badge" data-tone="success">검증 통과 · 저장 버전 {draft["revision"]}</span>'
            f'<h3>{_e(draft["title"])}</h3><p>Python 3.12 · {draft["max_score"]:g}점 만점 · {policy}</p>'
            f'<p>수령 시작 {start} &nbsp; / &nbsp; 제출 마감 {deadline}</p></div>'
            '<div class="ui-actions preview-nav"><a class="ui-action" href="#receive">수령 파일</a>'
            '<a class="ui-action" href="#result">채점 결과</a>'
            f'<a class="ui-action quiet" href="{_e(path)}#draft-publish">공개 단계로 돌아가기</a></div>'
            + readiness + '<div class="preview-panels">' + _student_files(files, draft) + _result(draft, deadline) + '</div>'
            '<p class="hint">교수자 검증에 사용한 답안으로 확인한 예시입니다. 학생별 답안과 오류에 따라 안내가 달라집니다. '
            '이 화면에서는 수령·제출·공개 기록을 만들지 않습니다.</p>')
    return InstructorPageFragment("학생 화면 미리보기", body, styles=STYLE)


def student_preview(web, course, draft_id, query):
    if web.principal and web.principal.read_only:
        raise PlatformAccessDenied()
    path = assignment_context_url(web._base(course) + "/drafts/" + draft_id, query)
    try:
        draft, digest = _validated(web.assignments, course["course_key"], draft_id, query)
        files = _files(web, digest, draft)
        new_path = assignment_context_url(web._base(course) + "/assignments/new", query)
        return _page(draft, files, path, _browser_readiness(web.assignments, draft, files, path, new_path))
    except PlatformConflict:
        reason = '과제 상태나 검증 버전이 바뀌었습니다. 과제 작성 화면에서 최신 공개 상태를 확인하세요.'
    except (ValueError, OSError, BundleError, tarfile.TarError, KeyError, TypeError):
        reason = ('검증한 학생 자료를 확인할 수 없습니다. 공개를 보류하세요. '
                  '4단계에 검증 버튼이 있으면 다시 검증하고, 버튼이 없거나 문제가 계속되면 관리자에게 배포 파일 복구를 요청하세요.')
    return InstructorPageFragment("미리보기를 열 수 없습니다",
        f'<p class="notice warning">{reason}</p><a class="ui-action" href="{_e(path)}#draft-validation">과제 작성으로 돌아가기</a>',
        status=409)


STYLE = """
.preview-heading h3{font-size:1.4rem;line-height:1.4;margin:10px 0}
.preview-heading p{margin:4px 0;color:var(--muted);font-size:14px}
.preview-nav{margin:16px 0}
.preview-lab{margin:0 0 18px;padding:16px;background:var(--surface-raised);border:1px solid var(--border);border-radius:6px}
.preview-lab h3{margin:0;font-size:16px}
.preview-lab ul{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:14px 20px;padding:0;margin:12px 0;list-style:none}
.preview-lab li{min-width:0;font-size:14px;overflow-wrap:anywhere}
.preview-lab .ui-badge{margin-left:8px}
.preview-lab p{font-size:14px;line-height:1.55;margin:4px 0 0}
.preview-lab li p{color:var(--muted)}
.preview-lab li .ui-action{display:flex;width:fit-content;margin-top:6px}
.preview-lab>p{border-top:1px solid var(--border);padding-top:10px}
.preview-panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr));gap:18px;align-items:start}
.shell .preview-panels .preview-panel{min-width:0;overflow-wrap:anywhere;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:20px;margin:0}
.preview-file{display:flex;align-items:center;justify-content:space-between;gap:4px 8px;flex-wrap:wrap;margin:10px 0 4px}
.preview-panel .preview-file h4{margin:0}
.preview-panel .preview-file label{display:flex;align-items:center;gap:6px;font-size:13px;min-height:40px;cursor:pointer;margin:0}
.preview-file:has(input:checked)+pre{max-height:none}
.preview-panel h3{margin:10px 0 0;font-size:18px;letter-spacing:-.02em}
.preview-panel h4{margin:16px 0 6px;font-size:14px}
.preview-panel pre,.preview-panel .preview-text{font-size:14px;white-space:pre-wrap;word-break:normal;overflow-wrap:anywhere}
.preview-panel pre{max-height:23rem;overflow:auto;background:var(--surface-raised);color:var(--text);border:1px solid var(--border);border-radius:4px;padding:14px;margin:0;tab-size:4}
.preview-panel code{font:14px/1.6 ui-monospace,Menlo,monospace;color:inherit;background:transparent}
.preview-panel .hint{font-size:14px;margin:6px 0 12px}
.preview-panel details{border-top:1px solid var(--border);margin:0;padding:5px 0}
.preview-panel summary{font-weight:600;cursor:pointer;font-size:14px;line-height:1.6;padding:10px 0}
.preview-panel .notice{font-size:14px;line-height:1.65}
.preview-score{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 16px;background:var(--soft);margin:16px 0 10px}
.preview-score strong{font-size:1.35rem;color:var(--link)}
@media(max-width:540px){.shell .preview-panels .preview-panel{padding:14px}.preview-panel pre{padding:10px}}
"""
