"""Rebuild or verify the offline recovery-progress maintenance tool."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_progress_update as builder
from scripts.institution_receiving.receive import _write
from scripts.portal_update import login_guide, retry_release
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Update-" + retry_release.COMMITS[2][:12] + ".pyz"
PIN = "434552bb95a44cec317c8ef990213848c718244600629846e338c7c0bb4a5f67"


def package():
    raw = builder.package(retry_release)
    _require(sha256(raw).hexdigest() == PIN, "갱신 프로그램이 검증된 버전과 다릅니다.")
    return raw


def guide():
    return login_guide.render_update(
        PIN, retry_release,
        title="채점 복구 진행 상황 · 기관 서버 갱신",
        heading="중단된 채점 복구와 진행 상황 확인",
        summary="교수자가 여러 답안의 채점 복구를 한 번에 요청하고, 각 접수의 처리 상태와 결과 공개 여부를 확인할 수 있습니다.",
        apply_title="채점 복구 개선판 적용",
        verification='갱신 후 중단된 접수가 있다면 <a href="#grading">교수자 안내</a>에 따라 원래 접수를 확인합니다.',
        note="중단된 채점과 복구 이력이 모두 없는 수업에서는 수업 개요에 복구 링크가 나타나지 않습니다. 점검을 위해 운영 서버에 장애를 일으키지 마세요.",
        handoff="""

<section id="grading"><h2>교수자 안내 · 원래 접수로 채점 복구</h2>
<p class="gate"><b>접수번호가 있는 학생에게는 재제출을 요청하지 마세요.</b> 원래 접수 시각과 제출 횟수는 유지됩니다. 담당 교수자 또는 관리자가 복구를 요청할 수 있습니다.</p>
<ol>
<li><b>수업 개요 → 중단된 채점 확인</b>에서 원인을 확인합니다. 운영 담당자에게 이전 실행의 종료와 격리 채점 환경의 정상 작동을 확인하세요. 대기 중이거나 채점 중인 답안은 기다립니다.</li>
<li><b>답안·복구 확인</b>에서 학생과 과제, 접수 시각을 대조합니다. 먼저 한 건만 <b>이 접수로 채점 복구</b>를 눌러 결과를 확인합니다.</li>
<li><b>이 페이지 모두 선택</b>으로 이번 페이지의 학생별·과제별 최신 접수 중 복구 가능한 건을 최대 50건 선택합니다. <b>더 최근 제출 있음</b>으로 표시된 이전 답안은 개별 검토하세요.</li>
<li>선택 수와 확인란을 점검하고 <b>선택한 접수로 채점 복구</b>를 누릅니다. 한 건이라도 상태가 바뀌면 전체 요청이 취소됩니다. 목록을 다시 열어 남은 건을 확인하세요.</li>
<li><b>채점 복구 진행 상황</b>에서 결과를 확인하세요. 채점 완료에는 공개 대기도 포함됩니다. 공개 대기인 경우 과제의 공개 설정과 시각을 대조하세요.</li>
</ol>
<h3>연결이 끊기거나 같은 오류가 반복되면</h3>
<p>요청을 반복하기 전에 수업 개요의 <b>중단된 채점 확인</b> 또는 <b>최근 채점 복구 내역</b>에서 최근 세 요청의 시각과 건수를 확인하세요. 오래된 건은 제출·채점 현황에서 해당 답안을 엽니다.</p>
<p>진행 중인 건이 있으면 화면을 보는 동안 5초 간격으로 최대 3분간 확인합니다. 이후에도 채점은 계속됩니다. <b>상태 새로고침</b>으로 다시 확인하세요. <b>확인 필요만 보기</b>에서 같은 오류가 반복되면 추가 요청을 멈추고 운영 담당자에게 알리세요.</p>
</section>""",
        rollback_note=" 직전 프로그램에서는 새 복구 진행 화면을 사용할 수 없습니다.",
    )


def files():
    data = {NAME: package(), "START.html": guide().encode()}
    data["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                 for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
             and ".." not in output.parts, "실제 경로 아래에 갱신 도구 폴더를 지정하세요.")
    contents = files()
    if not check:
        output.mkdir(mode=0o700)
        for name, data in contents.items():
            _write(output / name, data)
    _require(output.resolve(strict=True) == output and {p.name for p in output.iterdir()} == contents.keys()
             and all(_read(output / name, 1 << 20) == data for name, data in contents.items()),
             "갱신 프로그램과 지문 목록을 다시 확인하세요.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path, help="갱신 프로그램과 지문을 담을 새 폴더")
    parser.add_argument("--check", action="store_true", help="기존 갱신 프로그램을 변경하지 않고 대조합니다.")
    args = parser.parse_args()
    try:
        build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(PIN, NAME, sep="  ")
