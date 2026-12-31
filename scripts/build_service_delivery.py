"""Issue signed first-install evaluation media for the attachment-aware classroom service."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_attachment_update as kit
from scripts.assisted_delivery.profile import bind
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _require

CATALOG = "0d46e1a9778b0f4ffad02fcc4efcc5d5dff8251f282f154f0eaf22d6ba1f5b8a"
SUMS = "6f2e450fa208cf7e7d602903f085a39b80b33a43e52f3a9e4555a2ba7bd30e9a"
FILES = {
    kit.NAME: kit.PIN,
    "START.html": "f95407753e9a2b7618d19c2d0bf0dc2b9e414c097bca2cef4799a75d7117b500",
    "Mac.html": "04ac6b1d919d1408d38d197b69c287ac0daed1099f9a5459ae194605fc9dacf2",
    "SHA256SUMS": "1d57e58edca68c92b02bfeb191c729dccea11f745bac34ca89b055009712de2e",
}


def _first_install(page):
    """Retain the reviewed verification steps and only the two fresh-install choices."""
    def remove(start, end):
        nonlocal page
        left, right = page.index(start), page.index(end, page.index(start))
        page = replace_once(page, page[left:right], "")

    remove('#choices:has(#upgrade:checked)', 'aside,.prompt')
    remove('<fieldset><legend>작업 선택', '<fieldset><legend>설치판 선택')
    remove('<article class="upgrade standard">', '</section>')
    page = page.replace('설치·갱신 자료 인수', '신규 설치 자료 받기')
    page = page.replace('서버 설치나 갱신은 실행하지 않습니다.', '수령 도구는 서버를 설치하거나 실행하지 않습니다.')
    page = page.replace('#choices:has(#new:checked):has', '#choices:has')
    page = replace_once(page, '.new.google,', """.new.google{display:block}
#choices:has([name=edition]:checked) .prompt{display:none}""")
    page = replace_once(page, "Ubuntu 24.04 / Apple Silicon Mac", "Apple Silicon Mac · Ubuntu 24.04는 설치 입력만 확인")
    page = replace_once(page, '어떤 자료를 준비하시나요?', '신청한 설치판을 확인하세요')
    page = replace_once(page, '처음 설치할 때는 신청한 판을 선택하세요. 갱신할 때는 현재 로그인 설정과 관계없이 처음 설치한 판을 선택하세요.',
                        '이전 버전은 필요 없습니다. 학교에서 신청한 판과 전달받은 서버 ZIP의 이름이 일치해야 합니다.')
    page = replace_once(page, '>표준판</label>', '>표준판<small>Autograde-Portal-standard.zip</small></label>')
    page = replace_once(page, '>Google 연동판</label>', '>Google 연동판<small>Autograde-Portal-google.zip</small></label>')
    page = replace_once(page, '작업과 설치판을 모두 선택하면', '설치판을 선택하면')
    page = replace_once(page, '<main>', f"""<main>
<aside><b>인터넷 없이 설치할 때</b> · 아래 절차를 건너뛰고 별도로 받은
<code>Autograde-Offline-Intake-{kit.LABEL}</code>의 지문을 확인한 뒤
<code>Offline-Intake.pyz</code>로 두 목록의 서명을 함께 확인하세요.
두 방식의 전달 폴더를 합치지 마세요.</aside>""")
    page = replace_once(page, '<section><h2>준비 도중 오류가 발생했나요?', """<section>
<h2>설치를 시작하기 전에</h2>
<p>채점 이미지와 인증서를 별도로 준비하고 설치 안내서의 모의 학생 두 명으로 수업을 확인하세요.
수업 시작 준비 점검에서 외부 주소와 두 포털을 확인합니다. 모의 학생의 ZIP을 받아 열어 보고
재제출 후 최신 점수와 이전 최고점을 구분해 확인하세요.</p></section>
<section><h2>준비 도중 오류가 발생했나요?""")
    _require(page.count('prepare-new --expect ') == 2 and page.count('check --expect ') == 2
             and not any(term in page for term in ('갱신', 'upgrade', kit.release.COMMITS[1][:12], 'prepare --expect')),
             '첫 설치에 맞는 수령 안내를 확인하세요.')
    return page


_profile = bind(kit, counts={"standard": 505, "google": 506}, catalog_pin=CATALOG,
                sums_pin=SUMS, files=FILES, notes=_first_install)
_engine = _profile._engine
intake, maintenance = _profile.intake, _profile.maintenance
FOLDER, TOOL, INSTALLERS, ERROR = _profile.FOLDER, _profile.TOOL, _profile.INSTALLERS, _profile.ERROR
_guide, _base_receiver = _profile._guide, _profile._receiver


def _receiver():
    # Keep the institution's CLI as narrow as its guide. The existing school update kit
    # and its own receipt process remain independent of this standalone receiver.
    source = replace_once(_base_receiver().decode(), '("check", "prepare", "prepare-new")',
                          '("check", "prepare-new")')
    return replace_once(source, '기관용 수업 서버 설치·갱신 매체 확인', '기관용 수업 서버 신규 설치 자료 확인').encode()


_profile._receiver = _receiver
catalog, handout = _profile.catalog, _profile.handout
compare, publish, bundle, issue = _engine.compare, _engine.publish, _engine.bundle, _engine.issue


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--check"]:
        args[0] = "verify"
    return _engine.main(args)


if __name__ == "__main__":
    raise SystemExit(main())
