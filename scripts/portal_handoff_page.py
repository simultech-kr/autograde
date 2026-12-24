"""Offline START.html for the browser-only Python institutional trial bundle."""

from __future__ import annotations

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
import re
from string import Template
from urllib.parse import quote

_FILES = (
    ("kit", "포털 설치 파일", "Autograde-Institution-Python.tar.gz"),
    ("grader", "격리 채점기", "Autograde-Python-Grader-linux-arm64.pyz"),
    ("runner", "모의 수업 점검 도구", "check-python-institution.pyz"),
    ("inspector", "설치 대조 도구", "Autograde-Inspect.pyz"),
)
_CATEGORIES = {"notices": "직접 고지", "nested": "하위 경로 고지", "supplements": "보충 자료"}
_KINDS = {"attested": "빌드 출처 서명 확인", "revision": "소스 커밋 대조", "copy": "사본 일치"}


def _digest(content: str) -> str:
    return b64encode(sha256(content.encode()).digest()).decode("ascii")


def _notice_link(path: str, label: str | None = None) -> str:
    # Strictly link to plain text within this archive, never URLs supplied by the report.
    if (not isinstance(path, str) or not path.startswith("notices/") or not path.endswith(".txt")
            or any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in path.split("/"))
            or re.search(r'[\x00-\x1f\x7f\\:#%?<>"]', path)):
        raise ValueError("Invalid notice path")
    return f'<a href="{quote(path, safe="/@+-._~")}">{escape(label or path)}</a>'


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("Invalid comparison text")
    return value


def _comparison(row: dict) -> tuple[str, str]:
    record = row.get("comparison")
    if not isinstance(record, dict) or set(record) != {"kind", "summary", "remaining", "commit"}:
        raise ValueError("Invalid comparison record")
    kind, commit = record["kind"], record["commit"]
    if not isinstance(kind, str) or kind not in _KINDS:
        raise ValueError("Invalid comparison kind")
    if not isinstance(commit, str) or not re.fullmatch("" if kind == "copy" else "[a-f0-9]{40}", commit):
        raise ValueError("Invalid comparison commit")
    paths, origins = row.get("upstream"), row.get("origins")
    if not isinstance(paths, list) or not paths or not isinstance(origins, dict):
        raise ValueError("Invalid upstream evidence")
    seen = {p.casefold() for key in _CATEGORIES for p in row.get(key, [])}
    links = []
    for path in paths:
        if not isinstance(path, str) or not path.startswith("notices/origins/") or path.casefold() in seen:
            raise ValueError("Invalid upstream notice path")
        seen.add(path.casefold())
        link = _notice_link(path, _text(origins.get(path)))
        links.append(f'<li>{link}<code>{escape(path)}</code></li>')
    source = f'<p>소스 커밋 <code>{commit}</code></p>' if commit else ""
    return kind, f"""<div data-category="upstream">
<b>{_KINDS[kind]}</b>
<p>{escape(_text(record['summary']))}</p>{source}
<ul>{''.join(links)}</ul>
<p><strong>추가 확인</strong> {escape(_text(record['remaining']))}</p></div>"""


def _component(row: dict) -> str:
    name = escape(row["name"])
    group = escape(row["group"])
    paths = []
    tags = []
    for key, label in _CATEGORIES.items():
        values = row.get(key, [])
        if not isinstance(values, list):
            raise ValueError("Invalid notice collection")
        if values:
            tags.append("direct" if key == "notices" else key)
            links = "".join(f"<li>{_notice_link(p)}</li>" for p in values)
            paths.append(f'<div data-category="{key}"><b>{label} {len(values)}</b><ul>{links}</ul></div>')
    if "direct" not in tags:
        tags.append("missing")
    badges = ['<span class="flag">직접 고지 있음</span>' if "direct" in tags else
              '<span class="flag warn">직접 고지 없음</span>']
    if "nested" in tags:
        badges.append('<span class="flag">하위 경로</span>')
    if "supplements" in tags:
        badges.append('<span class="flag">보충</span>')
    if "comparison" in row or "upstream" in row:
        kind, evidence = _comparison(row)
        tags.extend(("upstream", kind))
        badges.append(f'<span class="flag">{_KINDS[kind]}</span>')
        paths.insert(0, evidence)
    return f"""<details data-component data-group="{group}" data-tags="{' '.join(tags)}">
<summary><span><b>{name}</b> <small>{escape(row['version'])}</small></span>
<span>{group}</span><span>{escape(row.get('license') or '선언 확인 필요')}</span>
<span class="badges">{''.join(badges)}</span></summary>
<div class="files"><p>{escape(row['status'])}</p><code>{escape(row['path'])}</code>
{''.join(paths) or '<p>연결된 고지와 보충 자료가 없습니다.</p>'}</div></details>"""


def render(report: dict) -> bytes:
    """Return a self-contained page. Input integrity is checked by the bundle builder."""
    if (report.get("production_approved") is not False or report.get("license_review_complete") is not False
            or not re.fullmatch(r"R[0-9]+\.[0-9]+", report.get("release", ""))
            or type(report.get("source_count")) is not int or report["source_count"] < 0):
        raise ValueError("Expected a trial report")
    downloads = []
    station = "station_sha256" in report
    if station and not re.fullmatch("[a-f0-9]{64}", report.get("student_sample_sha256", "")):
        raise ValueError("Invalid student sample SHA-256")
    files = _FILES + (("station", "학생 PC 점검 도구", "Autograde-Station.pyz"),) if station else _FILES
    for key, label, filename in files:
        digest = report[key + "_sha256"]
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Invalid SHA-256")
        downloads.append(f'<li><b>{label}</b> <a href="{filename}">{filename}</a><code>{digest}</code></li>')
    rows = report["components"]
    missing = sum(not row.get("notices") for row in rows)
    groups = "".join(f'<option value="{escape(g)}">{escape(g)}</option>'
                     for g in sorted({row["group"] for row in rows}))
    limits = "".join(f"<li>{escape(line)}</li>" for line in report.get("limits", []))
    if limits:
        limits = f'<details class="panel"><summary><b>검증 범위와 남은 검토 사항</b></summary><ul>{limits}</ul></details>'
    components = "\n".join(map(_component, rows))
    counts = Counter(row["comparison"]["kind"] for row in rows if "comparison" in row)
    css, js = _CSS, _JS
    release = report["release"]
    guide_end = "와 같습니다."
    cafe = release == "R10.42"
    studio = _STUDIO if release in ("R10.38", "R10.39", "R10.40", "R10.41", "R10.42") else ""
    if release in ("R10.39", "R10.40", "R10.41", "R10.42"):
        css += "\n#semester-check code{white-space:nowrap}"
        guide_end = "에 R10.39 정산 안내를 추가했습니다."
        if release in ("R10.40", "R10.41", "R10.42"):
            studio += _RECEIPT_RECOVERY
            guide_end = f"에 {release} 갱신과 모의 분반 점검 안내를 추가했습니다."
        if release in ("R10.41", "R10.42"):
            studio += _RESUME_PRACTICE
        if cafe:
            studio = _CAFE_REVIEW + studio
        studio += _SEMESTER_CHECK.substitute(release=release)
    jump = options = overview = ""
    if counts:
        css += _COMPARISON_CSS
        js += _COMPARISON_JS
        total = sum(counts.values())
        jump = f'<a class="btn" id="show-upstream" href="#components">출처 대조 {total}건 보기</a>'
        options = (f'<optgroup label="출처 대조"><option value="upstream">출처 대조 전체 {total}건</option>'
                   + "".join(f'<option value="{k}">{label} {counts[k]}건</option>'
                             for k, label in _KINDS.items() if counts[k]) + "</optgroup>")
        breakdown = " · ".join(f"{label} {counts[k]}건" for k, label in _KINDS.items() if counts[k])
        overview = f"""<div class="panel" id="comparison-info"><h3>웹 패키지 출처 대조 {total}건</h3>
<p>{breakdown}</p>
<p>고지 유형에서 대조 방법을 선택하고 각 항목을 열어 근거 파일과 추가 확인 사항을 살펴보세요.
출처 대조는 직접 고지 건수와 별도로 집계하며 재배포 허용 여부는 따로 검토해야 합니다.</p></div>"""
    return _PAGE.substitute(
        file_count=len(downloads), station=_STATION.substitute(sample=report["student_sample_sha256"]) if station else "",
        upgrade=_UPGRADE_GUIDES.get(release, ""), studio=studio, guide_end=guide_end,
        cafe_jump='<a class="btn" href="#cafe-review">카페 실습 시연</a>' if cafe else "",
        release=release, sources=f"{report['source_count']:,}", downloads="".join(downloads),
        components=components, groups=groups, total=len(rows), missing=missing, limits=limits,
        jump=jump, options=options, overview=overview,
        nested=sum(bool(row.get("nested")) for row in rows), direct=len(rows) - missing,
        css=css, css_hash=_digest(css), js=js, js_hash=_digest(js),
    ).encode("utf-8")


_UPGRADE = Template("""<section class="panel" id="upgrade" aria-labelledby="upgrade-title">
<h2 id="upgrade-title">기존 $previous 서버를 갱신하시나요?</h2>
<p>등록된 수업과 계정을 유지합니다. 처음 설치한다면 <a href="#setup">신규 설치 순서</a>로 이동하세요.</p>${scope}
<details><summary><b>갱신 계획 확인과 기존 버전 복귀</b></summary>
<ol>
<li>배포 파일의 SHA-256을 대조하고 새 폴더에 풉니다. ${release}의 <code>source</code> 폴더에서 기존 서버의
<code>deployment.json</code> 절대 경로를 지정해 계획만 확인하세요. 새 설치와 관리자 생성을 반복하지 마세요.
<pre><code>bash scripts/deploy/macos.sh upgrade-plan --profile "/기존설치경로/deployment.json"</code></pre></li>
<li>전환 값이 <code>$transition</code>인지 확인하세요. 학생은 답안을 저장하고 공용 PC에서 로그아웃합니다.</li>
<li>제출과 채점이 끝나면 <a href="INSTALL.md">설치 안내서 9장</a>에 따라 $stop 설치 폴더 밖에 수업 백업을 만드세요.
백업 경로와 SHA-256을 따로 보관하고 서버와 학생 포털을 함께 갱신하세요.</li>
<li>재시작 후 교수자 계정으로 새 편집기를 받아 <b>작업본 저장 → 파일 확인 → 작업본 열기</b>를 진행하세요.
모의 학생의 연습과 공식 제출, 기존 점수와 전체 학생 제출물을 확인하세요.</li>
<li>복귀할 때도 $release 도구에서 <code>rollback-plan</code>을 확인하고 새 백업을 만드세요.
$rollback</li>
</ol></details></section>
""")

def _upgrade(*, previous, release, transition, rollback, stop="서비스를 중지하고", scope=""):
    return _UPGRADE.substitute(previous=previous, release=release, transition=transition,
                               rollback=rollback, stop=stop, scope=scope)


_UPGRADE_GUIDES = {
    "R10.42": _upgrade(
        previous="R10.41", release="R10.42", transition="cafe-review-r10.41-r10.42",
        scope="<p><b>기관 설치형 서버 전용</b> · 개인용 Mac 시연 앱과 파일럿 서버에는 이 절차를 적용하지 마세요. "
              "R10.40을 사용 중이면 먼저 R10.41로 갱신하세요.</p>",
        stop="포털을 중지하세요. <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
             "오류가 있으면 갱신을 멈추고 <code>logs/portal.log</code>와 마지막 제출·채점 상태를 확인하세요. "
             "정상 종료를 확인한 뒤",
        rollback="데이터베이스 형식과 프록시 설정은 그대로 유지합니다. "
                 "R10.41로 복귀하면 카페 초안 만들기와 평가 항목 비교가 사라집니다. "
                 "기존 초안은 과제 관리에서, 코드 변경은 제출 비교에서 <code>main.py</code>를 선택해 확인하세요."),
    "R10.36": _upgrade(previous="R10.35", release="R10.36", transition="faculty-draft-r10.35-r10.36",
                       rollback="R10.35에서는 작업본을 열려면 별도로 보관한 R10.36 편집기가 필요합니다."),
    "R10.37": _upgrade(
        previous="R10.36", release="R10.37", transition="portal-drain-r10.36-r10.37",
        rollback="실행 중인 R10.37 서버를 중지하면 <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
                 "오류가 나면 마지막 접수·채점 상태와 <code>logs/portal.log</code>를 먼저 확인하세요. "
                 "R10.35를 사용하고 있다면 먼저 R10.36으로 갱신하세요."),
    "R10.41": _upgrade(
        previous="R10.40", release="R10.41", transition="resume-practice-r10.40-r10.41",
        stop="실행 중인 포털을 중지하세요. <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
             "오류가 나면 갱신을 멈추고 <code>logs/portal.log</code>와 마지막 제출·채점 상태를 확인하세요. "
             "정상 종료를 확인한 뒤",
        rollback="R10.40으로 복귀하면 파일을 직접 제출할 수 있지만 선택한 파일로 실습을 시작하는 기능은 제공되지 않습니다. "
                 "데이터베이스 형식과 프록시 설정은 그대로 유지합니다. R10.39에서는 먼저 R10.40으로 갱신하세요."),
    "R10.40": _upgrade(
        previous="R10.39", release="R10.40", transition="receipt-recovery-r10.39-r10.40",
        stop="실행 중인 포털을 중지하세요. <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
             "오류가 나면 갱신을 멈추고 <code>logs/portal.log</code>와 마지막 제출·채점 상태를 확인하세요. "
             "정상 종료를 확인한 뒤",
        rollback="R10.39로 복귀하면 접수 직후 조회가 끊겼을 때 <b>상태 새로고침</b>으로 결과를 확인하세요. "
                 "데이터베이스 형식과 프록시 설정은 그대로 유지합니다. R10.38에서는 먼저 R10.39로 갱신하세요."),
    "R10.39": _upgrade(
        previous="R10.38", release="R10.39", transition="semester-check-r10.38-r10.39",
        rollback="중지 시 <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
                 "오류가 있으면 <code>logs/portal.log</code>와 마지막 접수를 확인하세요. "
                 "R10.38에서는 학기당 한 번에 500건까지 내려받으며 정산 대조 도구를 제공하지 않습니다. "
                 "R10.37 사용자는 먼저 R10.38로 갱신하세요."),
    "R10.38": _upgrade(
        previous="R10.37", release="R10.38", transition="faculty-studio-r10.37-r10.38",
        rollback="실행 중인 포털을 중지한 후 <code>portal_shutdown</code>이 <code>clean</code>인지 확인하세요. "
                 "오류가 나면 갱신을 멈추고 마지막 접수·채점 상태와 <code>logs/portal.log</code>를 확인하세요. "
                 "R10.37로 돌아가면 포털에서는 경량 편집기만 받을 수 있습니다. "
                 "R10.36을 사용 중이라면 먼저 R10.37로 갱신하세요."),
}


_CAFE_REVIEW = """<section class="panel" id="cafe-review" aria-labelledby="cafe-title">
<h3 id="cafe-title">교수자 시연 · 캠퍼스 카페 02 주문 수량 검증</h3>
<p>모의 분반에서 파일 업로드 없이 출제합니다. 정답과 비공개 테스트가 보이는 동안은 화면 공유를 중지하세요.</p>
<ol>
<li><b>교수자</b> · 과제 관리 → 새 과제 등록 → 캠퍼스 카페 실습 3회 → <b>02 초안 만들기</b>를 누르세요.
일정을 확인하고 <b>현재 저장 버전 검증 시작</b>을 누르세요. 원본의 정답 100점과 검증용 오답 60점을 확인합니다.</li>
<li><b>공개 준비</b> · 학생 미리보기에서 공개 예제 2개를 살펴보고 시험 분반에만 과제를 공개하세요.
<a href="#receipt-recovery">실습 설정</a>에서 연습 ZIP 배포와 웹 공식 제출을 모두 허용하세요.</li>
<li><b>모의 학생</b> · 공개 예제를 통과하는 검증용 오답을 제출하세요. 힌트를 읽고 허용 범위의 최댓값도
포함하도록 고친 뒤 다시 제출합니다. 이번 점수 100점과 이전 최고 60점을 확인하세요.</li>
<li><b>교수자</b> · 제출 이력에서 <b>직전 제출과 코드 비교</b>를 여세요.
선택한 두 제출의 점수 차이 +40점, <b>새로 통과 2개</b>와 바뀐 코드 줄을 함께 확인하세요.</li>
</ol>
<p><a href="#semester-check">성적표와 제출 코드 대조</a>에서 전체 학생의 파일을 같은 점수 기준으로 확인하세요.</p>
</section>
"""


_RESUME_PRACTICE = """<section class="panel" id="resume-practice" aria-labelledby="resume-title">
<h3 id="resume-title">저장한 파일로 Python 실습 이어가기</h3>
<ol>
<li>모의 학생 계정으로 <b>웹에서 공식 제출</b> 또는 <b>웹에서 다시 제출</b>을 누르세요.
저장한 <code>main.py</code>를 선택한 뒤 미리보기에서 <b>선택한 파일로 실습</b>을 누르세요.</li>
<li>이 탭에서 작성한 다른 코드를 유지하려면 <b>취소</b>를 선택하세요.
저장한 답안으로 교체하려면 <b>작성한 코드를 파일 내용으로 바꾸기</b>를 누르세요.</li>
<li>수정 후 <b>제출 전 확인하기</b>를 누르고 과제와 코드를 다시 확인하세요.
<b>이 코드로 공식 제출</b>을 눌러야 전송됩니다. 공용 PC에서 로그아웃하고 내려받은 파일을 지우세요.</li>
</ol>
<p><b>학생용 과제 ZIP</b>을 서버에서 새로 내려받으세요. 실행 환경의 고지 문서가 R10.40의 9개에서
R10.41의 14개로 늘었습니다. 이미 내려받은 파일은 자동으로 바뀌지 않습니다.</p>
</section>
"""

_RECEIPT_RECOVERY = """<section class="panel" id="receipt-recovery" aria-labelledby="receipt-title">
<h3 id="receipt-title">Python 실습 설정과 제출 결과 확인</h3>
<p><b>교수자</b> · 학생 안내를 복사하기 전에 <b>실습 설정 열기</b>를 누르세요.
읽기 전용 화면에서는 <b>실습 상태 확인</b>을 누르세요. 연습 ZIP 배포와 웹 공식 제출을 모두 허용하면
<b>브라우저 실습 · 2/2</b>가 표시됩니다.</p>
<p>시작 코드의 BOM을 제거하고 줄바꿈을 LF로 통일한 뒤 UTF-8 기준 32 KiB를 초과하면 경고가 표시됩니다.
브라우저 실행과 웹 제출 전에 <code>main.py</code>를 32 KiB 이하로 줄이세요.</p>
<p><b>모의 학생</b> · 과제 목록에서 웹 공식 제출을 한 번만 하고 접수번호를 확인하세요.
접수 후 연결이 잠시 끊겨도 결과 화면을 열어 두면 답안을 다시 보내지 않고 같은 접수번호의 처리 상태를 자동으로 조회합니다.</p>
<p>접수 영역에서 이번 제출의 버전과 상태를 확인하세요. 점수가 공개되면 이번 점수를 확인하고
<b>점수와 이전 최고점 보기</b>를 누르세요. 접수번호를 받지 못했다면 <b>접수번호만 조회</b>를 먼저 누르세요.</p>
</section>
"""

_SEMESTER_CHECK = Template("""<section class="panel" id="semester-check" aria-labelledby="semester-title">
<h3 id="semester-title">성적표와 제출 코드 대조</h3>
<p>학기 과제 정산에서 같은 줄의 <b>점수 CSV · 제출물 ZIP · 대조 도구</b>를 받습니다.
개인 PC에서 HTML을 Chrome으로 열고 두 파일을 선택해 원본과 일치하는지 확인하세요.</p>
<p>과제당 500건, 학기 전체 2,000건까지 받을 수 있습니다. 파일 크기나 항목 수가 한도를 넘으면 과제나 페이지를 나눠 받으세요.</p>
<p>기존 Nginx 설정은 자동으로 변경되지 않습니다. <a href="INSTALL.md">$release 설치 안내</a>의
<code>check.html</code> 경로와 응답 제한 시간을 확인하세요.</p></section>
""")

_STUDIO = """<section class="panel" id="faculty-studio" aria-labelledby="studio-title">
<h3 id="studio-title">설치 후 교수자용 모의 채점 편집기 확인</h3>
<ol>
<li>교수자 전용 PC에서 화면 공유를 중단하세요. 포털에서 <b>과제 관리 → 새 과제 등록 → 오프라인에서 Python 과제 만들기</b>를 엽니다.</li>
<li>저장 위치를 확인하고 <b>모의 채점 편집기 받기</b>를 누르세요. <b>Python 과제 편집기 받기</b>만 보이면
코드 실행이 없는 경량판입니다. 설치 대조에서 학생용 Python 연습 환경을 확인하세요.</li>
<li>Chrome에서 <code>MAKE-LESSON.html</code>을 열고 예제를 선택하세요. <b>모의 채점 열기 → 세 코드 실행</b>에서
정답·예시 오답·시작 코드의 결과를 비교한 뒤 교수자용 ZIP을 포털에 가져와 검증하세요.</li>
</ol>
<p>모의 채점 결과는 성적에 반영되지 않습니다. 편집기와 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다.
학생에게는 <b>학생용 연습 ZIP</b>만 전달하세요.</p></section>
"""


_STATION = Template("""
<div class="panel" id="station"><h3>학생 PC에서 연결과 Python 실행 확인</h3>
<p>기관의 실제 HTTPS 주소 두 개를 입력하세요. 아래 명령은 학생 PC에서 계정 없이 실행하며 성적을 기록하지 않습니다.</p>
<pre><code>python3.12 -ISB Autograde-Station.pyz --portal-url https://portal.example.edu --api-url https://grader.example.edu --report routes.json</code></pre>
<p>예제 실행에는 Chrome과 Playwright가 설치된 Python 환경이 필요합니다. 별도 전달받은 자전거 대여료 연습용 학생 ZIP을
압축을 풀지 않고 같은 폴더에 놓으세요. 교수자용 ZIP에는 정답이 들어 있어 학생 PC에 복사하면 안 됩니다.</p>
<p>학생 ZIP의 SHA-256 <code>$sample</code></p>
<pre><code>python3.12 -IB Autograde-Station.pyz --portal-url https://portal.example.edu --api-url https://grader.example.edu --lab Autograde-Python-Lab.zip --report browser.json</code></pre>
<p>보고서는 매번 새 파일명으로 저장하세요. 실행 결과 0은 통과, 1은 입력·저장 오류, 2는 경고 또는 실패입니다.
점검 결과의 R10.34는 호환되는 실행 환경 버전입니다. 실제 과제 제출과 성적 확인은 시험 분반에서 진행하세요.</p></div>""")


_JS = """
const get = id => document.getElementById(id);
const rows = Array.from(document.querySelectorAll('[data-component]'), el => ({
  el, group: el.dataset.group, tags: el.dataset.tags.split(' '), text: el.textContent.toLowerCase()
}));
const query = get('query'), group = get('group'), filter = get('filter');
function update() {
  const tokens = query.value.trim().toLowerCase().split(/\\s+/);
  let shown = 0;
  for (const row of rows) {
    row.el.hidden = !!(group.value && group.value !== row.group) ||
      (filter.value !== 'all' && !row.tags.includes(filter.value)) ||
      !tokens.every(word => row.text.includes(word));
    if (!row.el.hidden) shown++;
  }
  get('count').textContent = '전체 ' + rows.length + '건 중 ' + shown + '건 표시';
  get('empty').hidden = shown > 0;
}
query.addEventListener('input', update);
group.addEventListener('change', update);
filter.addEventListener('change', update);
get('reset').addEventListener('click', () => {
  group.value = query.value = '';
  filter.value = 'all';
  update();
  query.focus();
});
get('controls').hidden = false;
update();
"""

_COMPARISON_JS = """
get('show-upstream').addEventListener('click', event => {
  event.preventDefault();
  query.value = group.value = '';
  filter.value = 'upstream';
  update();
  filter.focus({preventScroll:true});
  get('components').scrollIntoView();
});
"""

_COMPARISON_CSS = """
#comparison-info{border-left:4px solid var(--blue)}
[data-category="upstream"]{padding:.9rem 1rem;background:var(--bg);border-radius:8px}
[data-category="upstream"] p{margin-top:.35rem}
[data-category="upstream"] li code{display:block}
[data-category="upstream"] a{font-weight:600}
@media(min-width:801px){.controls{grid-template-columns:1.65fr 1fr 1.35fr auto}}
"""

_CSS = """
:root{color-scheme:light dark;--bg:#f4f7fb;--paper:#fff;--ink:#11223e;--text:#44546f;--line:#d6dfed;
 --blue:#174eae;--soft:#e9f0fd;--amber:#874307;--warning:#fff1d7}
@media(prefers-color-scheme:dark){:root{--bg:#0c1421;--paper:#151f31;--ink:#eef4ff;--text:#b7c8e3;
 --line:#344665;--blue:#9ec5ff;--soft:#20385d;--amber:#ffca80;--warning:#413023}}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.65 system-ui,sans-serif;
 word-break:keep-all;overflow-wrap:anywhere}
a{color:var(--blue);text-underline-offset:3px}
:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
.skip{position:absolute;top:-10rem;padding:.6rem;background:var(--paper)}
.skip:focus{top:0}
header{background:var(--paper);border-bottom:1px solid var(--line)}
.bar,main{width:min(1120px,100% - 36px);margin:auto}
.bar,nav,.brand,.actions,.badges,.meta{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.bar,.meta{justify-content:space-between}
.bar{padding:12px 0}
.brand{font-size:1.2rem;letter-spacing:-.5px}
.brand span{background:#194fb7;color:white;border-radius:8px;padding:4px 8px;font:700 1rem/1.5 monospace}
nav a,.btn,button{display:inline-flex;align-items:center;padding:.55rem .9rem;min-height:44px;
 border-radius:8px;text-decoration:none;font-weight:650}
nav a{color:var(--ink)}
nav a:hover,button:hover,.btn:hover,summary:hover{background:var(--soft)}
.btn,button{background:var(--paper);border:1px solid var(--line);color:var(--blue)}
.primary{background:#194fb7;border-color:#194fb7;color:#fff}
.primary:hover{background:#103b91}
button,summary{cursor:pointer}
main{padding-bottom:5rem}
section{margin:2.4rem 0;scroll-margin-top:1rem}
h1,h2,h3,b,strong{color:var(--ink)}
h1,h2,h3,p{margin:0}
h1,h2,h3{line-height:1.32;letter-spacing:-.04em}
h1{font-size:clamp(1.8rem,4vw,2.5rem);margin:.5rem 0}
h2{font-size:1.45rem;margin-bottom:.7rem}
h3{font-size:1.1rem}
small,.meta{color:var(--text);font-size:.88rem}
.hero,.cards,.controls{display:grid;gap:1rem}
.hero{grid-template-columns:1.5fr 1fr;align-items:center;gap:2rem}
.cards{grid-template-columns:repeat(2,minmax(0,1fr))}
.actions,.controls,.meta,.cards,.panel{margin-top:1rem}
.eyebrow{color:var(--blue);font-size:.9rem;font-weight:700}
aside,article,.panel,.index{border:1px solid var(--line);border-radius:12px;background:var(--paper)}
aside,article,.panel{padding:1.1rem 1.25rem}
aside,article p,.panel p,.files,li,label,input,select,button{font-size:.94rem}
aside p,article p,.panel p,.files div{margin-top:.55rem}
.flag{font-size:.81rem;padding:3px 9px;color:var(--blue);background:var(--soft);font-weight:650;border-radius:6px}
.warn{background:var(--warning);color:var(--amber)}
code{font: .87rem/1.6 ui-monospace,monospace;word-break:break-all}
pre{white-space:pre-wrap;margin:.7rem 0 0;background:var(--bg);color:var(--ink);
 padding:.65rem .85rem;border-radius:6px;line-height:1.4}
pre code{word-break:normal;overflow-wrap:anywhere}
details.panel{padding:0}
summary{padding:.9rem 1.2rem;color:var(--ink);border-radius:10px}
ul{margin:.4rem 0 0;padding:0;list-style:none}
li{padding:.25rem 0}
details.panel ul{padding:0 1.2rem 1rem}
#hashes code{display:block;user-select:all}
.controls{grid-template-columns:2fr 1fr 1fr auto;align-items:end}
input,select,button{font-family:inherit;min-height:44px}
input,select{display:block;width:100%;margin-top:4px;padding:.55rem;background:var(--paper);color:var(--ink);
 border:1px solid #8092ac;border-radius:7px}
label,.hero>*,article,.controls>*,summary>*{min-width:0}
.index{margin-top:.55rem}
.index details+details{border-top:1px solid var(--line)}
.index summary{display:grid;align-items:center;gap:.6rem;grid-template-columns:1rem 1.65fr 1fr 1fr 1.45fr;
 font-size:.91rem;min-height:3.6rem}
.index summary::-webkit-details-marker{display:none}
.index summary:before{content:'+';color:var(--blue);font-size:1.25rem;font-weight:bold}
.index details[open]>summary:before{content:'−'}
.badges{gap:5px}
.files{padding:0 1.25rem 1.2rem 2.9rem}
#empty{padding:1rem}
@media(max-width:800px){
 .hero,.cards{grid-template-columns:1fr;gap:1rem}
 .controls{grid-template-columns:1fr 1fr}
 .index summary{grid-template-columns:1rem 1fr 1fr;gap:.3rem .6rem}
 .index summary>span:first-child,.badges{grid-column:2/-1}
 .index summary>span:nth-child(2){grid-column:2}
 nav{gap:0}nav a{padding:.45rem .65rem}
 section{margin:1.6rem 0}
}
@media(max-width:480px){
 .controls{grid-template-columns:1fr}
 .actions a{width:100%;justify-content:center}
 .bar,main{width:calc(100% - 24px)}
 aside,article,.panel,summary{padding:.9rem}
 .files{padding:0 .95rem .95rem}
}
@media print{
 nav,.skip,.controls{display:none}
 body{background:white;color:black}
 article{break-inside:avoid}
}
"""

_PAGE = Template("""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-$css_hash'; script-src 'sha256-$js_hash'; connect-src 'none'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Autograde $release · Python 수업 포털 설치</title>
<style>$css</style>
</head><body>
<a class="skip" href="#main">본문으로 이동</a>
<header><div class="bar">
<div class="brand"><span aria-hidden="true">A_</span><strong>Autograde</strong><small>$release</small></div>
<nav aria-label="설치 안내"><a href="#setup">설치 순서</a><a href="#inspection">설치 대조</a><a href="#components">구성 요소</a></nav>
</div></header>
<main id="main">
<section class="hero" aria-labelledby="title">
<div>
<p class="eyebrow">기관 IT 담당자용 · 브라우저 수업 시험</p>
<h1 id="title">Python 수업 포털 설치</h1>
<p>전용 시험 서버에서 모의 수업을 열고, 학생이 브라우저에서 답안을 실행하고 제출하면 교수자가 점수와 코드를 확인하는 과정까지 점검하세요.</p>
<div class="actions"><a class="btn primary" href="INSTALL.md">설치 안내서 열기</a>
<a class="btn" href="#setup">준비 사항과 명령 보기</a>$cafe_jump$jump</div>
</div>
<aside aria-label="시험 범위"><span class="flag warn">운영 미승인 · 라이선스 검토 중</span>
<p><b>시험 환경</b> Apple Silicon Mac · macOS · Docker Linux ARM64. 다른 CPU 환경은 이 묶음에서 검증하지 않았습니다.</p>
<p><b>학생 실행</b> Pyodide Python 3.12.7<br><b>서버 채점</b> 격리된 Python 3.12.14</p>
<p>안내 화면은 오프라인으로 열립니다. 공개 시연용 ZIP은 별도입니다.</p></aside>
</section>
${upgrade}<section id="setup" aria-labelledby="setup-title">
<h2 id="setup-title">설치 순서</h2>
<p>새 시험 장비와 모의 계정을 사용하세요. 각 단계가 성공한 뒤 다음으로 진행하세요.</p>
<div class="cards">
<article data-step="1"><h3>01　배포 파일 확인</h3>
<p>압축을 풀기 전에 받은 ZIP의 SHA-256을 계산해 <b>배포처에서 별도 경로로 받은 값</b>과 대조하세요. 다르면 실행을 중단하고 원본을 다시 요청하세요.</p>
<p>일치하면 ZIP을 새 폴더에 풀고 이 페이지가 있는 폴더에서 <a href="SHA256SUMS">파일별 해시 목록</a>을 검사하세요.</p>
<pre><code>shasum -a 256 -c SHA256SUMS</code></pre></article>
<article data-step="2"><h3>02　서버 환경 준비</h3>
<p>설치기가 사용하는 <code>python3</code>가 Python 3.12인지 확인하세요. Node.js 24.15 이상 24.x 또는 26.x, Git, Nginx, Docker의 Linux ARM64 엔진과 containerd 이미지 저장소가 필요합니다.</p>
<p>서버 설치 중 pip와 npm이 외부 저장소나 기관 미러에 접속합니다. 웹과 API에 사용할 HTTPS 주소 두 개와 인증서도 준비하세요.</p>
<pre><code>python3 --version
python3.12 --version
node --version
docker info --format '{{.OSType}} {{.Architecture}}'</code></pre></article>
<article data-step="3"><h3>03　채점기 검증과 등록</h3>
<p><a href="GRADER.md">채점기 안내서</a>를 읽고 먼저 파일만 검증하세요. 통과하면 로컬 Docker에 이미지를 등록하고 확인하세요.</p>
<pre><code>python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz --verify-only</code></pre>
<pre><code>python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz --install
python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz --check</code></pre>
<p>출력한 이미지 참조 전체를 설치 프로필의 <code>runner_image</code>에 넣으세요.</p></article>
<article data-step="4"><h3>04　포털 설치와 모의 수업</h3>
<p><a href="INSTALL.md">설치 안내서</a>는 설치 파일 안의 <code>Autograde-Institution-Python/START-HERE.md</code>${guide_end} 안내서의 상대 경로는 압축을 푼 위치를 기준으로 봅니다.</p>
<p>Mac에서는 <code>source</code> 폴더에서 아래 예시를 복사하고 안내서 2단계에 맞게 설정하세요. 안내서의 Ubuntu 실행기는 <code>macos.sh</code>로 바꾸세요.</p>
<pre><code>cp -n config/deployment/institution-macos.example.json ../classroom.local</code></pre>
<p>프로필을 편집하고 계획을 검토한 다음 설치를 실행하세요.</p>
<pre><code>bash scripts/deploy/macos.sh plan --profile ../classroom.local</code></pre>
<pre><code>bash scripts/deploy/macos.sh install --profile ../classroom.local</code></pre>
<p>관리자 생성, 서버 시작, HTTPS 연결을 마치고 모의 학생으로 제출과 재제출을 시험하세요.</p></article>
</div>
${studio}<details class="panel" id="hashes"><summary><b>설치 파일과 점검 도구 ${file_count}개</b> · SHA-256 보기</summary>
<ul>$downloads</ul></details>$station
</section>
<section id="inspection" aria-labelledby="inspection-title">
<h2 id="inspection-title">설치 대조</h2>
<div class="panel"><h3>설치한 서버에서 새 점검 결과 만들기</h3>
<p>이 페이지가 있는 폴더로 돌아오세요. <code>/absolute/root</code>에는 실제 설치 폴더를, <code>/absolute/new-review</code>에는 설치 폴더 밖에 아직 없는 새 경로를 지정하세요.</p>
<pre><code>python3.12 -ISB Autograde-Inspect.pyz --kit Autograde-Institution-Python.tar.gz --root /absolute/root --output /absolute/new-review</code></pre>
<p>아래는 배포 전 시험 환경에서 만든 참고 결과입니다. 해당 기관의 점검 결과는 위 명령으로 지정한 새 폴더에서 확인하세요.</p>
<div class="actions"><a class="btn" href="installed/index.html">시험 설치 결과</a>
<a class="btn" href="differences/index.html">차이점 확인</a>
<a class="btn" href="installed/components.cdx.json">구성 명세서 · CycloneDX</a></div></div>
$limits
</section>
<section id="components" aria-labelledby="components-title">
<h2 id="components-title">구성 요소와 고지 원문</h2>
<p>배포 원본 $sources개 · 구성 항목 $total건 중 <b>직접 고지 $direct건</b>, <b>직접 고지 없음 $missing건</b></p>
<p>하위 경로 고지가 있는 $nested건은 위 집계와 겹칠 수 있습니다. 하위 경로 고지와 보충 자료는 직접 고지에 포함하지 않습니다. 항목을 열어 적용 범위와 원문을 확인하세요.</p>
$overview<div class="controls" id="controls" hidden>
<label>구성 요소 검색<input id="query" type="search" placeholder="이름, 버전, 경로, 라이선스" autocomplete="off" aria-controls="results"></label>
<label>사용 영역<select id="group" aria-controls="results"><option value="">모든 영역</option>$groups</select></label>
<label>고지 유형<select id="filter" aria-controls="results">
<option value="all">모든 항목</option><option value="missing">직접 고지 없음</option>
<option value="direct">직접 고지 있음</option><option value="nested">하위 경로 고지</option>
<option value="supplements">보충 자료</option>$options</select></label>
<button id="reset" type="button">초기화</button>
</div>
<div class="meta"><span id="count" role="status" aria-live="polite">전체 $total건</span><a href="review.json">검토 기록 · JSON</a></div>
<div class="index" id="results"><p id="empty" hidden>검색 결과가 없습니다. 검색어를 줄이거나 필터를 초기화하세요.</p>
$components</div>
<p class="meta"><a href="#main">맨 위로 이동 ↑</a></p>
</section>
</main><script>$js</script>
</body></html>
""")
