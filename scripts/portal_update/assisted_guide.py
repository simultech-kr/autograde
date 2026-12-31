"""Add offline failure guidance to the reviewed Mac and Ubuntu operator pages."""
from hashlib import sha256
from html import escape
import re

from scripts import build_connection_update as kit
from scripts.portal_update import ubuntu_connection_guide
from scripts.portal_update.assisted_diagnostics import CATALOG
from scripts.qa_files import _require

_UBUNTU = "5347289e8bb4ef653e8e12bb36abeb87789233615481acf3670ffb52195679ab"
_OLD = "Autograde-Portal-Update-6927bcf50145"
_NEW = "Autograde-Portal-Maintenance-6927bcf50145"

_STYLE = """<style>
.platform{display:inline-block;margin-left:.4em}
#support{background:var(--surface);border:1px solid var(--edge);border-radius:10px;margin:16px 0}
#support summary{color:var(--accent);padding:12px 16px;font-weight:700;cursor:pointer}
#support summary:hover{background:var(--tint);border-radius:inherit}
#support summary:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
#support article{border-top:1px solid var(--edge);padding:6px clamp(16px,3vw,26px) 18px}
#support dl{margin:10px 0 0}
#support dl div{display:grid;grid-template-columns:minmax(0,1fr) 2fr;gap:4px 16px;
  padding:10px 0;border-top:1px solid var(--edge);break-inside:avoid}
#support dt code{color:var(--accent);font-weight:bold}
#support dd{margin:0;color:var(--muted)}
#support dd b{color:var(--ink)}
#support dl:last-child dd b{display:block}
#support dl div:target{background:var(--tint);outline:2px solid var(--accent);outline-offset:2px;scroll-margin:1rem}
@media(max-width:640px){#support dl div{grid-template-columns:1fr}.platform{margin-left:0}}
@media print{.platform{display:none}#support{border:0}#support article{padding:0}
  #support summary{padding:0;break-after:avoid}#support::details-content{content-visibility:visible}
  #support dl div{grid-template-columns:1fr 2fr;padding:5px 0}#support dd{color:black}}
</style>
"""


def _support():
    rows = "".join(
        f'<div id="{escape(code)}"><dt><code>{escape(code)}</code><small>'
        f"{escape(stage)}</small></dt>"
        f"<dd><b>{escape(message)}</b>{escape(action)}</dd></div>\n"
        for code, (stage, message, action) in sorted(CATALOG.items())
    )
    return f"""<details id="support">
<summary>오류 코드와 복구 순서</summary>
<article>
<p><b>다음 명령을 실행하지 마세요.</b> 도구는 자동으로 재시도하지 않습니다.
작업과 빌드가 끝났는지 확인하고 백업, 직전 실행 환경과 전환 기록을 보존하세요.</p>
<p class="gate"><b>지원 요청</b> · 이 안내서의 지문과 일치하는 갱신 도구에서
<code>classroom_update</code>가 출력한 <b>실패 응답 JSON 한 줄만</b> 전달하세요.
<code>ok</code>가 <code>false</code>이고 <code>code</code>가 아래 목록에 있어야 합니다.
다른 도구의 출력, 명령줄, 경로, 비밀번호와 인증 정보, 학생 정보, 화면 캡처와 원본 로그는 보내지 마세요.</p>
<h3>먼저 전환 상태 <code>state</code>를 확인하세요</h3>
<dl>
<div><dt><code>previous_restored</code></dt>
<dd>전환을 시작할 때 쓰던 프로그램으로 돌아갔습니다. 서버를 중지한 채 <code>upgrade-plan</code>으로 현재 판을 확인하세요.</dd></div>
<div><dt><code>recovery_required</code></dt>
<dd>서버와 자동 재시작을 중지한 채 아래의 <b>중단 복구</b> 절차를 따르세요. 복구가 실패하면 작업을 멈추세요.</dd></div>
<div><dt><code>unknown</code></dt>
<dd>현재 설치 상태를 확정할 수 없습니다. 응답이 없어도 다시 적용하지 마세요.
작업이 끝나면 <code>upgrade-plan</code>으로 현재 판을 확인하고 중단 기록이 있으면 전환 중단 복구를 따르세요.</dd></div>
</dl>
<p>중단 복구를 위해 새 Bash 창을 열었다면 1단계에서 원래 설치판과 경로를 확인하고
2단계의 함수 정의까지만 다시 실행하세요. <code>source</code>가 사라져도 직접 만들지 마세요.</p>
<p>원인을 확인할 수 없는 백업 단계 오류라면 백업 경로와 설치 소유자의 읽기 권한도 확인하세요.</p>
<p><b>이전 도구의 시험 결과</b> · Ubuntu AMD64 에뮬레이션 첫 시험에서는 오래된 백업을 거부한 뒤 갱신 명령이 실패했습니다.
원인은 확인되지 않았습니다. 같은 설치 파일로 두 판 모두 재시험을 통과했습니다.</p>
<h3>오류 코드별 조치</h3>
<p>응답의 <code>code</code>와 작업 단계 <code>stage</code>를 찾아 상태에 맞는 <code>next_action</code>을 확인하세요.
원인을 알 수 없으면 지원을 요청하세요.</p>
<dl>{rows}</dl>
</article>
</details>"""


def render(platform: str, pin: str) -> str:
    """Use the existing command blocks and confirmations with the new tool only."""
    _require(isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin) and pin != kit.PIN,
             "오류 코드를 제공하는 새 갱신 도구의 지문을 확인하세요.")
    if platform == "mac":
        page = kit.connection_guide.render(kit.PIN, kit.connection_release)
        expected = kit.GUIDE
        sibling = '<a class="platform" href="START.html">Ubuntu 24.04 안내서 열기</a>'
    elif platform == "ubuntu":
        page = ubuntu_connection_guide.render()
        expected = _UBUNTU
        sibling = '<a class="platform" href="Mac.html">Mac 안내서 열기</a>'
    else:
        raise ValueError("Mac 또는 Ubuntu용 안내서를 선택하세요.")
    _require(sha256(page.encode()).hexdigest() == expected, "기존 안내서의 지문을 확인하세요.")
    _require(page.count(_OLD) == page.count(kit.PIN) == 2 and page.count("<body>") == page.count("</aside>") == 1,
             "기존 안내서의 도구 경로와 안내 위치를 확인하세요.")
    page = page.replace(_OLD, _NEW).replace(kit.PIN, pin)
    return page.replace("<body>", _STYLE + "<body>").replace("</aside>", f" {sibling}</aside>\n{_support()}")
