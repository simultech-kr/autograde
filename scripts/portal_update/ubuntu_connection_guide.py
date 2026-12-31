"""Create or verify the offline Ubuntu guide without rebuilding the issued update kit."""
from argparse import ArgumentParser
from hashlib import sha256
from html import escape
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_connection_update as kit
from scripts.institution_receiving.receive import _write
from scripts.portal_update.login_guide import _block
from scripts.portal_update.seat_guide import _SETUP
from scripts.qa_files import _cli_path, _read, _require

DEFAULT = ROOT / "docs/guide/ubuntu-update-6927bcf50145.html"

_CHECKS = r'''sha256sum "$tool" "$zip" &&
  test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test -d "$cache/wheels" && test -d "$cache/npm/_cacache" &&
  printf '%s\n' '설치 기록과 캐시 경로 확인 완료'
dpkg --print-architecture
python3.12 -ISB -c 'import ensurepip, sqlite3, venv, sys
print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version && npm --version && git --version
docker version && docker image ls --digests
df -h "$root" "$HOME" "${TMPDIR:-/tmp}"'''

_EXPORTS = """export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_FIND_LINKS="$(python3.12 -ISB -c 'from pathlib import Path
import sys
print(Path(sys.argv[1]).as_uri())' "$cache/wheels")"
export PIP_NO_CACHE_DIR=1
export npm_config_cache="$cache/npm" npm_config_offline=true
export npm_config_userconfig=/dev/null NEXT_TELEMETRY_DISABLED=1
"""

_CACHE = """<code>media</code>에는 새 검토판과 갱신 도구가 있는 상위 폴더를 지정합니다.
<code>cache</code>는 설치 폴더 밖에 둔 설치 계정 전용 작업 사본입니다.
장비의 CPU와 Python 3.12에 맞는 승인된 wheel 파일은 <code>wheels/</code>에,
웹 의존성 잠금 파일에 맞는 npm 캐시는 <code>npm/_cacache/</code>에 준비하세요."""

_CPU = """<h3>오프라인 빌드 준비</h3>
<p><code>설치 기록과 캐시 경로 확인 완료</code>가 표시되는지 확인하세요.
폴더가 있어도 필요한 패키지가 빠져 있을 수 있습니다. 명령이 실패하거나 패키지가 누락되면 작업을 멈추세요.</p>
<div class="meter"><div><b>ARM64</b><span>Ubuntu 24.04 가상 서버 시험 환경</span></div>
<div>Node.js 26.15.1</div></div>
<div class="meter"><div><b>AMD64</b><span>x86-64 에뮬레이션 시험 환경</span></div>
<div>Node.js 24.18.0</div></div>"""

_STOP = """<p><b>systemd 관리 서버</b> · 전산 담당자가 자동 재시작을 보류하고 해당 인스턴스를 중지합니다.
아래 수동 중지 명령은 건너뛰고 <code>classroom_server status</code>만 실행하세요.</p>
<p><b>수동 실행 서버만</b> · 다음 명령으로 중지하고 상태를 확인하세요.</p>"""

_START = """<p><b>systemd 관리 서버</b> · 전산 담당자가 기존 인스턴스만 기동합니다.
아래 수동 기동 명령은 건너뛰고 <code>classroom_server status &amp;&amp; classroom_server check</code>를 실행하세요.</p>
<p><b>수동 실행 서버만</b> · 다음 명령으로 기동하고 점검하세요. 두 방식으로 중복 기동하지 마세요.</p>"""


def render() -> str:
    """Apply Ubuntu-only changes to the approved page, keeping its pins and actions intact."""
    page = kit.connection_guide.render(kit.PIN, kit.connection_release)
    _require(sha256(page.encode()).hexdigest() == kit.GUIDE, "승인된 기본 안내서의 지문을 확인하세요.")

    def change(old, new, count=1):
        nonlocal page
        _require(page.count(old) == count, "기본 안내서에서 Ubuntu용 변경 위치를 확인하세요.")
        page = page.replace(old, new)

    change("<title>Autograde · ", "<title>Autograde · Ubuntu 24.04 · ")
    change("Mac 검토판", "Ubuntu 24.04 검토판")
    change("승인 전 검토판입니다.</b> 별도 Mac 시험 장비에서 모의 수업으로 진행하세요.",
           "학교 운영 배포는 승인되지 않았습니다.</b> 별도 Ubuntu 24.04 시험 서버에서 모의 수업으로만 진행하세요.")
    change("파일럿 서버, 판 변경", "Git 파일럿 서버, 설치 경로 변경, 판 변경")
    change("<code>media</code>에는 새 검토판과 갱신 도구가 있는 상위 폴더를 지정합니다.", _CACHE)
    change('media="$HOME/Autograde"', 'media="$HOME/Autograde"\ncache="$HOME/autograde-cache"', 2)
    change('shasum -a 256 "$tool" "$zip"', escape(_CHECKS, quote=False), 2)
    change("계획과 백업도 다시 확인하세요.</p>", "계획과 백업도 다시 확인하세요.</p>\n" + _CPU)
    change("Docker와 채점 이미지를 준비하세요.", "Docker와 CPU에 맞는 승인된 채점 이미지를 준비하세요.")
    change("아래 명령은 같은 Bash 창에서 순서대로 실행합니다.",
           "같은 Bash 창에서 오프라인 캐시를 지정하고 계획만 조회합니다. 이 창을 유지하세요.")
    change(_block(_SETUP), _block(_EXPORTS + _SETUP))

    # Both directions use the same service owner. Never guess a unit name or change a service file.
    stop = _block("classroom_server stop && classroom_server status")
    start = _block("classroom_server start && classroom_server status && classroom_server check")
    change(stop, _STOP + "\n" + stop, 2)
    change(start, _START + "\n" + start)
    change("학생별 응답의 캐시와 인증 정보 기록을 끄고 오류 응답이 로그인 HTML로 바뀌지 않게 하세요.",
           "학생별 응답이 캐시되지 않고 인증 정보가 기록되지 않으며 오류 응답이 로그인 HTML로 바뀌지 않는지 확인하세요.")
    change("갱신 후 재제출한 점수와 이전 최고점을 각각 확인합니다.",
           "100점에서 60점으로 재제출한 학생의 최신 60점과 이전 최고 100점을 확인하세요. 반대 순서로 제출한 학생도 확인합니다.")
    change("해당 수업의 모든 IDE에서 재인증을 요청하고", "해당 수업의 모든 IDE에서 결과 조회와 토큰 갱신이 거부되고")
    change("직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다.",
           "직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다. 대책을 마련할 때까지 공용 좌석을 열지 마세요.")
    change("중단 기록이 남은 경우에만 사용합니다.",
           "중단 기록이 남은 경우에만 사용합니다. 자동 재시작을 막고 <code>source</code>가 사라져도 직접 만들지 마세요.")
    change("서버를 중지한 채 같은 도구와 새 ZIP으로 실행합니다.",
           "서버를 중지한 채 같은 도구와 새 ZIP으로 실행합니다. 새 Bash 창이라면 1단계와 2단계의 함수 정의까지만 다시 실행하세요.")
    change("설치 버전을 확인한 뒤", "설치 버전, 설정, 제출 접수 건수와 점수를 대조한 뒤")
    return page


def build(output=DEFAULT, *, check=False):
    _require(output.is_absolute() and ".." not in output.parts and output.parent.resolve(strict=True) == output.parent,
             "안내서를 둘 실제 폴더를 지정하세요.")
    data = render().encode()
    if not check:
        _write(output, data)
    _require(_read(output, len(data)) == data, "Ubuntu 안내서가 생성 결과와 다릅니다.")
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, default=DEFAULT, help="새 안내서 또는 대조할 HTML 파일")
    parser.add_argument("--check", action="store_true", help="기존 안내서를 변경 없이 대조합니다.")
    args = parser.parse_args()
    try:
        print(build(args.output, check=args.check), args.output, sep="  ")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
