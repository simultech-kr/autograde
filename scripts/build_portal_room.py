"""Build the Ubuntu classroom rehearsal from both operator ZIPs of one selected release."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_fast_classroom_room as previous
from scripts import build_performance_room as trials, build_publication_room as issued, build_quiz_room as quiz
from scripts.classroom_maintenance import checked
from scripts.portal_update import next_release as portal, lab_release as lab, ux_release as ux
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "d3fab2adf13d67ba6f066e79640870dd1a7089fcc304e04bc6b0c43df8d8e009",
    "amd64": "d34b677c993c3d23bfcaa3c6186e0407ffb5fd298451b53dc13c335d4e4399ca",
}
PRIOR = "63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4"
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("57f74e5a16af1fc31cdf33473c15178bc7d84e43137a77b47197d785aa573068",
     "4a5d762ec8101c94e8d6a61521fff9d50bf19348f05231b6846592ecd39cd3b1"): 4,
    ("f5bc570c93a7ecf63f30aa76ae94281b761e35f9f238916e2f8e1d35a0f365ae",
     "8320646f79d486454b806dc0514307cd3437f0f1ce4f9bced58cf2121eaa13f4"): 8,
}


class PortalRelease(previous.ClassroomRelease):
    def operator_source(self, source):
        page = super().operator_source(source)
        return page.replace("기관 설치판 README.md", "기관 설치판 START-HERE.md").replace(
            "교수자 포털의 ‘예제에서 만들기’에서 실습을 선택하세요.",
            "기관 포털에서 분반을 선택한 후 과제 관리의 예제에서 실습을 선택하세요.")

    def guide(self, part):
        text = super().guide(part).decode()
        if part == "room":
            text = text.replace("기관 평가판의 README.md", "기관 설치판의 START-HERE.md")
            text = text.replace(f"{self.version}와 시험 분반", f"{self.version}과 시험 분반")
            text += (
                "\n## 8. 실제 수업을 열기 전\n\n"
                "이 도구는 전산 담당자의 모의 시험 전용입니다. 시험 분반은 따로 설치한 "
                f"{self.version} 포털에서 준비하세요. 관리자 화면에서 서버·실습실 운영 → 준비 상태 점검을 실행합니다. "
                "실습실 PC에서는 기관 설치 자료의 Autograde-Portal-Check.zip을 별도 폴더에 풀고 START.html을 엽니다. "
                "교수자·학생 포털에 접속한 뒤 모의 학생으로 실제 제출과 재제출을 확인하세요. "
                "Google 연동판도 자동 시험에서는 외부 계정을 사용하지 않습니다.\n"
            )
        return text.encode()


class LabRelease(PortalRelease):
    """Tie a measured classroom run to an independent, manual visit."""

    def guide(self, part):
        text = super().guide(part)
        if part != "room":
            return text
        if self.target == 49:
            text = text.replace(f"{self.version}과 시험 분반".encode(), f"{self.version}와 시험 분반".encode())
        return text + (
            "\n## 9. 현장 검토 자료 만들기\n\n"
            "START.html 상단에서 1~4단계로 바로 이동할 수 있습니다. **결과 대조**에서는 방금 시험한 장비의 "
            "report.json을 열고, 판·작업자 수와 시각을 대조한 뒤 장비를 확인합니다. "
            "참고용 가상 머신 기록은 학교 장비의 결과로 인정하지 않습니다. 장비 일치는 담당자가 직접 확인합니다.\n\n"
            "첫 제출과 재제출 중 한 번이라도 최장 점수 조회가 30초를 넘으면 부하와 작업자 수를 조정해 다시 측정합니다. "
            "채점 상태는 접수 후 첫 1분 동안 대기 중이면 3초, 실행 중이면 1초, 이후에는 15초마다 확인합니다. "
            "추가로 연 비교 기록은 선택한 장비의 판정을 바꾸지 않습니다.\n\n"
            "두 좌석 점검표를 불러왔다면 현재 시험 분반과 결과가 일치하는지 다시 확인합니다. "
            "점검표 JSON과 모의 수업의 report.json은 서로 다른 파일입니다. 두 파일을 함께 보관하세요. "
            "수업 재개 여부는 교수자와 전산 담당자가 별도로 결정합니다.\n"
        ).encode()

    def operator_source(self, source):
        page = super().operator_source(source)
        def asset(suffix):
            return Path(__file__).with_name("portal_lab_desk." + suffix).read_text(encoding="utf-8")

        # Use only the primary report accepted by the existing strict parser.
        # A second file is for comparison and must never change the verdict.
        controller = asset("js").replace("@@EXAMPLE_TIMES@@", json.dumps(LAB_SAMPLE_TIMES))
        edits = {
            '<a href="#field">두 좌석 점검 ↓</a>': '',
            '<p class="before">': asset("html") + '<p class="before">',
            '</style>': asset("css") + '</style>',
            '<p id="trial-instructions"></p>': (
                '<p id="trial-instructions" tabindex="-1"></p>'
                '<p id="room-example" hidden>개발팀 예시입니다. 현장 장비에서 만든 report.json을 선택하세요.</p>'
                '<label class="certify"><input type="checkbox" autocomplete="off" id="room-local">'
                '이 결과의 시험 시각과 설정을 확인했고, 이번 수업에 사용할 장비에서 측정했습니다.</label>'),
            '<div id="field-list"></div>': (
                '<label class="certify" hidden><input type="checkbox" autocomplete="off" id="room-imported">'
                '불러온 점검표의 모든 항목을 현재 시험 분반과 두 좌석에서 다시 확인했습니다.</label>'
                '<div id="field-list"></div>'),
            '<p id="field-notice">': (
                '<a id="room-return" href="#readiness">수업 준비 현황으로 이동 ↑</a>'
                '<p id="field-notice">'),
            "let request = 0;": "let request = 0;\n" + controller,
            "results.querySelectorAll('[id]')": "results.querySelectorAll('[id^=trial-]')",
            "    reference = null;": "    reference = null;\n    roomReadiness.time(null);",
            "    reference = data;": "    reference = data;\n    roomReadiness.time(delay, data.started_utc);",
        }
        for marker, value in edits.items():
            if page.count(marker) != 1:
                raise ValueError("수업 준비 현황 구성 요소를 확인하세요. " + marker)
            page = page.replace(marker, value)
        return page


RELEASE = PortalRelease(48, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version
LAB_KITS = {
    "arm64": "1159dc2969fcaed54710a7d1bfd2a1d41d979c384f561c0f243e56a8a2f206b0",
    "amd64": "0727a1111867b4344c7b683caaf5ab691d14d2f88141ae5d247cb7a05a929563",
}
LAB_MEASUREMENTS = {
    ("b0ea5efeae7ecad7277d43a44d4f5c5108b23fa8a1b88895ff044f551fc48e45",
     "17250d9e1d19c7e3a3b9ae9c584bb7e945d1354558a237cadbc49d6bf0465a8b"): 4,
    ("528ee026bb1f24ba278c3965d14daae0ca33c212ed0dac39182c6e1e666ee7e7",
     "b8c5153ee14a64e8fe7b4ee00754a093d514570724b55d8c8188b872feb4eb6e"): 8,
}
LAB_SAMPLE_TIMES = (
    "2026-12-26T19:43:22.782464+00:00", "2026-12-26T19:46:27.747168+00:00",
    "2026-12-26T19:49:37.003187+00:00", "2026-12-26T19:52:31.068884+00:00",
)
LAB = LabRelease(49, LAB_KITS, "5988d3fe5d9dc5c806d492e454d898d63a1e3babe240ff05055fb915b04c253e", NAME, KITS)


class UXRelease(LabRelease):
    def guide(self, part):
        text = super().guide(part)
        if part != "room":
            return text
        return text + (
            "\n## 10. 과제와 제출 이력으로 돌아가기\n\n"
            "모의 수업에서 첫 제출과 재제출의 코드 및 목록 복귀 링크를 자동으로 검사합니다. "
            "실제 시험 분반에서는 교수자가 실습 교실과 제출·채점 현황에서 같은 과제가 유지되는지, "
            "학생은 점수를 보고 뒤로 갔을 때 같은 과제 카드가 보이는지 확인하세요. "
            "분반 전환 뒤 이전 학생이나 과제가 보이면 접수를 열지 마세요.\n"
        ).encode()

    def operator_source(self, source):
        from scripts.portal_ux_desk import render
        return render(super().operator_source(source), UX_SAMPLE_TIMES)


UX_KITS = {
    "arm64": "7a29dc8600c97135c2bf54dab752ddbe7d3600b21a481b9a06740fbdd6b43673",
    "amd64": "36df9479140871e95e3d1ed69040dc019572891184b5a507186bfb0638b8b53d",
}
UX_MEASUREMENTS = {
    ("74fd3fab20f53a5b27a72624536b2824a145d41cb6b85cb0cd2d834c66eb4ec9",
     "533c8b2d472a211617acff5287c57077619ef3fdd1da9d10fa77758cc9a8db23"): 4,
    ("bdf6ca2144310cf25aeb175b1cde5f05290b139e2600ec66ba9ea97864188938",
     "3b394d378c541cc9fda3733bbd7e859e68441530f882dec041f2d89d6cb780ab"): 8,
}
UX_SAMPLE_TIMES = (
    "2026-12-26T21:07:34.556311+00:00", "2026-12-26T21:10:46.875020+00:00",
    "2026-12-26T21:14:01.822465+00:00", "2026-12-26T21:17:00.046471+00:00",
)
UX = UXRelease(50, UX_KITS, "9b163b14c93fe27461584386c8e7e2c49b37438ece88fd5acc02569b1f467f4a", LAB.name, LAB_KITS)
TARGETS = {48: (RELEASE, portal), 49: (LAB, lab), 50: (UX, ux)}


def load_measurements(folders, *, target=48):
    approved = {48: MEASUREMENTS, 49: LAB_MEASUREMENTS, 50: UX_MEASUREMENTS}[target]
    return trials._validated_pairs(folders, target=target, approved=approved)


def measurement_page(folders, *, target=48):
    def checked_records(paths):
        data = load_measurements(paths, target=target)
        times = {49: LAB_SAMPLE_TIMES, 50: UX_SAMPLE_TIMES}.get(target)
        if times is not None and sorted(r["started_utc"] for r in data) != sorted(times):
            raise ValueError("배포할 시험 기록과 시작 화면의 예시 시각이 일치하지 않습니다.")
        return data

    return quiz.render_quiz(folders, target=target, loader=checked_records)


def handoff(source, portal_dir, output, *, records=(), bootstrap=False, target=48):
    if bootstrap == bool(records):
        raise ValueError("검토한 --records 또는 측정 전용 --bootstrap 중 하나를 선택하세요.")
    release, package = TARGETS[target]
    if (release.version != package.VERSION or set(release.kits) != {"amd64", "arm64"}
            or set(package.OPERATORS) != {"standard", "google"}):
        raise ValueError("시험 도구와 포털 버전을 확인하세요.")
    report = measurement_page(records, target=target)
    with TemporaryDirectory() as tmp:
        server = Path(tmp).resolve()
        for edition, pin in package.OPERATORS.items():
            raw = checked(portal_dir / f"Autograde-Portal-{edition}.zip", pin, 16 << 20)
            name = edition + ".tar.gz"
            with ZipFile(BytesIO(raw)) as archive:
                data = archive.read(name)
            if sha256(data).hexdigest() != package.ARCHIVES[edition]:
                raise ValueError("설치 파일 안의 서버가 승인한 파일과 다릅니다.")
            (server / name).write_bytes(data)
        return issued.handoff(source, server, output, release=release, report=report)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target", type=int, action="append", choices=tuple(TARGETS))
    parser.add_argument("--source", required=True, type=Path, action="append", help="Prior field ZIP (.46 for .48, .48 for .49, .49 for .50)")
    parser.add_argument("--portal", dest="portal_dir", type=Path, action="append", required=True, help="Matching portal operator directory")
    parser.add_argument("--output", type=Path, action="append", required=True, help="New physical directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--records", type=Path, action="append", default=[], help="Repeat for worker pools 4 and 8")
    mode.add_argument("--bootstrap", action="store_true", help="First measurements, no example results")
    try:
        args = vars(parser.parse_args())
        args["target"] = args["target"] or [48]
        for option in ("target", "source", "portal_dir", "output"):
            if len(args[option]) != 1:
                parser.error("측정 기록 외의 각 항목은 한 번만 입력하세요.")
            args[option], = args[option]
        print(handoff(**args), TARGETS[args["target"]][0].name + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"기관 포털 시험 도구 제작 중단 · {exc}\n")
