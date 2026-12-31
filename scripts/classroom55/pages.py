"""Adapt only the instructions in verified media. The software is kept byte for byte."""

from pathlib import Path

from scripts.classroom55 import BUILD_RELEASES as RELEASES
from scripts.delivery_signature.verify import _require
from scripts.qa_files import _read
from scripts.site55.guide import _hash

HERE = Path(__file__).resolve().parent


def once(page, before, after):
    _require(page.count(before) == 1, "기준 화면과 설치 안내의 구조가 다릅니다.")
    return page.replace(before, after)


def block(page, left, right):
    _require(
        page.count(left) == 1 and page.count(right) == 1, "화면의 범위를 확인하세요."
    )
    start = page.index(left) + len(left)
    return page[start : page.index(right, start)]


def canonical():
    # Share the exact HTTPS grammar of the two-seat offline inspector.
    js = _read(HERE.parent / "site55/assets/guide.js", 64 << 10).decode()
    opening = "function canonical(value){"
    return opening + block(js, opening, "function inputAddress(id){")


def setup(raw, image):
    page = raw.decode()
    original = block(page, "<script>", "</script>")
    marker = '<textarea rows="3" id="runner_image" required aria-describedby="runner_image_hint runner_image_error">'
    page = once(
        page,
        marker + "</textarea>",
        marker.replace(" id=", " readonly id=") + image + "</textarea>",
    )
    page = once(
        page,
        "채점 이미지 설치 도구가 출력한 저장소 이름부터 @sha256과 64자리 지문까지 모두 붙여 넣으세요.",
        "이 장비에 동봉한 Python 채점기의 주소입니다. check.py --check 출력과 대조하세요.",
    )
    page = once(
        page,
        '<main id="main" tabindex="-1">',
        '<main id="main" tabindex="-1">'
        '<a class="jump" href="../START.html#install">← 키트의 서버 설치 단계</a>',
    )
    # Keep one source of commands. A second unconditional install recipe would
    # silently drop the existing-proxy choice from the operator's first tab.
    left = "<h3>설치할 서버에서 진행</h3>"
    page = once(
        page,
        left + block(page, left, '<a class="jump" href="#machine">'),
        """
<h3>저장한 다음</h3>
<p>키트의 <code>server</code> 폴더에 <code>classroom.json</code>을 넣으세요.
안쪽 서버 ZIP은 풀지 마세요. <a href="SHA256SUMS">파일별 지문 목록</a>으로 복사 오류를 확인할 수 있습니다.</p>
<p>원래 열어 둔 키트의 <strong>서버 설치</strong> 탭으로 돌아가 프록시 설정을 확인하고 명령을 순서대로 실행하세요.
창을 닫았다면 <a href="../START.html#install">서버 설치 단계 다시 열기</a>를 선택하세요.</p>
""",
    )
    original_check = "function originError(text) {" + block(
        original, "function originError(text) {", "function networksError(lines)"
    )
    new = once(
        original,
        original_check,
        canonical()
        + """
function originError(text) {
    if (!canonical(text)) return '기관 HTTPS 주소와 포트를 확인하세요. 예시 주소·내부 포트·경로는 사용할 수 없습니다.';
}
""",
    )
    new = once(
        new,
        "return Object.fromEntries(controls.map(input => [input.id, input.value.trim()]));",
        """
    const fields = Object.fromEntries(controls.map(input => [input.id, input.value.trim()]));
    for(const key of ['web_url','api_url']) fields[key] = canonical(fields[key]) || fields[key];
    return fields;""",
    )
    new = once(
        new,
        "const profile = {schema:",
        """
    byId('web_url').value = web_url;
    byId('api_url').value = api_url;
    const profile = {schema:""",
    )
    page = once(page, _hash(original), _hash(new))
    return once(page, original, new).encode()


def first_class(raw, edition, *, number=55):
    _require(type(number) is int and number in RELEASES and edition in ("standard", "google"),
             "안내문의 버전과 설치판을 확인하세요.")
    page = raw.decode()
    _require(f'id="release">R10.49.{number}</span>' in page, "첫 수업 안내 버전이 다릅니다.")
    original = block(page, "<script>", "</script>")
    style = block(page, "<style>", "</style>")
    if edition == "standard":
        page = once(page, '<option value="google">Google 계정</option>', "")
        page = once(
            page,
            ("분반의 로그인 방식에 따라 안내와 인쇄 내용이 바뀝니다. 서버 설정은 유지됩니다."
             if number == 55 else "수업에 맞는 로그인 방식을 고르세요. 이 파일의 안내만 바뀌며 서버 설정은 유지됩니다."),
            "표준판은 학번·비밀번호를 사용합니다. 학생에게는 저장한 학생 안내 파일만 전달하세요.",
        )
        page = once(
            page,
            "Google 로그인 안내를 선택하거나 안내 파일을 따로 저장하려면",
            "안내 파일을 따로 저장하려면",
        )
    if number == 55:
        page = once(page, '<label for="portal">포털 주소 (선택)</label>',
                    '<label for="portal">포털 주소</label>')
    page = once(
        page,
        'placeholder="https://portal.example.edu:20010"',
        'placeholder="https://학교의 포털 주소"',
    )
    page = once(
        page,
        '<button id="apply" type="button">주소 적용</button>\n</div>\n</div>',
        """
</div>
<div class="tool for-ide">
<label for="ide">IDE용 API 주소 (선택)</label>
<input id="ide" type="text" inputmode="url" dir="ltr" autocomplete="off" autocapitalize="off"
       spellcheck="false" aria-describedby="status ide-hint" placeholder="브라우저만 쓰면 비워 두세요">
</div>
<button id="apply" type="button">주소 적용</button>
</div>
<p class="help" id="ide-hint">설치한 서버 주소를 입력하세요. 비밀번호나 수령 코드는 입력하지 마세요.</p>""",
    )
    if number == 55:
        page = once(page, "주소를 적용하면 안내 파일에 바로 가기가 포함됩니다. 입력 내용은 이 창에만 유지됩니다.",
                    "주소 적용 후 선택한 역할의 안내를 저장하세요.")
        page = once(page, "첫 수업 안내 원본에서 학생 탭을 열고 학생 안내만 저장하세요.",
                    "학생에게는 전산 담당자가 따로 저장한 학생 안내 파일만 전달하세요.")
    else:
        page = once(page, "주소는 선택 사항입니다.", "포털 주소를 입력하고 학생 안내만 전달하세요.")
    page = once(
        page,
        "외부 ZIP을 풀고 <strong>START.html</strong>에서 두 HTTPS 주소와 채점 환경을 설정하세요.",
        "신규 설치 키트의 채점기를 확인하고 <strong>server/START.html</strong>에서 두 HTTPS 주소를 입력하세요.",
    )
    page = once(
        page,
        '<div class="config" hidden>',
        '<div class="config" hidden>'
        '<a class="back-to-kit" href="../START.html#classroom">← 수업 점검으로 돌아가기</a>',
    )
    page = once(
        page,
        '<p class="route" data-path="/app/student">학생 포털 · /app/student</p>',
        '<p class="route" data-path="/app/student">학생 포털 · /app/student</p>'
        '<p id="ide-instructions" hidden>IDE로 제출할 때는 서버 주소에 <code></code>를 입력하세요. '
        "포털에서 해당 과제의 수령 코드를 발급해 IDE에 입력하세요.</p>",
    )
    script = _read(HERE / "handout.js", 16 << 10).decode()
    if number >= 56:
        # The server base must still satisfy the seat inspector. Only a student
        # link can carry the single, public course selector from the invitation.
        script = once(script, "const portal=canonical(field.value.trim()), api=canonical(ide.value.trim());",
                      r"""const value=field.value.trim();
  const invite=/^(https:\/\/[^/?#]+)(\/app\/student\?course_key=[a-z0-9_-]{1,96})$/.exec(value);
  const portal=canonical(invite ? invite[1] : value), api=canonical(ide.value.trim());""")
        script = once(script, "field.value=address=portal;",
                      "field.value=address=portal+(invite ? invite[2] : '');")
        script = once(script, "link.href=portal+route.dataset.path;",
                      "link.href=invite && item.id==='student' ? address : portal+route.dataset.path;")
        script = once(script, "포털의 HTTPS 주소를 입력하세요. 예시 도메인, 내부 포트와 경로는 제외하세요.",
                      "포털의 HTTPS 주소 또는 수업 개요에서 복사한 초대 링크를 입력하세요.")
    # Reuse the release's role content and role-only export. Keep the two
    # inputs and all operator links outside the exported document.
    script = canonical() + script
    start = "function validOrigin(value) {"
    end = "function handout() {"
    new = once(original, start + block(original, start, end), script + "\n")
    new = once(
        new,
        "copy.querySelector('.buttons').remove();",
        "copy.querySelector('.buttons').remove();\n  copy.querySelector('#ide-instructions[hidden]')?.remove();",
    )
    new = once(
        new,
        "policy.content = policy.content.replace(\"script-src 'unsafe-inline'\", \"script-src 'none'\");",
        """policy.content = policy.content.replace(/script-src [^;]+/, "script-src 'none'");""",
    )
    new = once(
        new,
        "field.addEventListener('keydown',"
        + block(
            new,
            "field.addEventListener('keydown',",
            "tabs.forEach(tab => tab.addEventListener('click',",
        ),
        "",
    )
    new = once(
        new,
        "field.value = ''; method.value = 'portal'; chooseMethod(); apply(''); feedback(hint);",
        "field.value = ide.value = ''; method.value = 'portal'; chooseMethod(); resetAddresses();",
    )
    new = once(new, "current.style.scrollMarginTop = '100vh';", "")
    css = (
        style
        + """
article {scroll-margin-top:100vh}
.back-to-kit {display:inline-flex;align-items:center;min-height:44px;margin-bottom:6px}
.options {grid-template-columns:minmax(149px,0.56fr) 1fr 1fr auto;align-items:end;gap:12px;margin:12px 0}
.options .tool {display:grid;grid-template-columns:minmax(0,1fr);gap:5px;padding:0;min-width:0}
.tool input,.tool select,#apply {min-width:0;width:100%;height:46px}
.options label {margin-right:0}
.buttons {align-self:start}
.buttons button {height:46px}
.banner .route a {max-width:100%}
@media(max-width:940px){
  .options {grid-template-columns:1fr 1fr}
  .options .tool:first-child {grid-column:1/3;grid-template-columns:auto minmax(150px,1fr)}
  .options #apply {grid-column:1/3}
}
@media(max-width:610px){
  .options,.options .tool:first-child {grid-template-columns:minmax(0,1fr)}
  .options .tool:first-child,.options #apply {grid-column:1}
}
#ide-instructions {margin-top:8px; font-size:15px}
#ide-instructions code {display:inline;overflow-wrap:anywhere}
html {scrollbar-gutter:stable}
"""
    )
    page = once(page, style, css)
    page = once(page, original, new)
    page = once(
        page,
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'",
        f"style-src {_hash(css)}; script-src {_hash(new)}",
    )
    return page.encode()
