"""Rebuild the room-specific lab check from the reviewed institutional archive."""
from __future__ import annotations

import argparse
from functools import partial
import runpy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import tempfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import build_portal_field as field, build_portal_station as station
    from .build_installation_review import _publish
    from .installation_review import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_portal_field as field
        import build_portal_station as station
        from build_installation_review import _publish
        from installation_review import kit
    finally:
        sys.path.pop(0)


RELEASE = "R10.46"
ARCHIVE = "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f"
RUNNER = station.LEGACY_RUNNER
LAB = ("Autograde-Python-Lab.zip", 6851871, kit.LAB_SHA256)
OUTPUT = f"Autograde-Field-{RELEASE}.zip"
CURRENT = "R10.49.7"
INSTITUTION = "bc054b4faa02172619280ddf296106ae6ab883b4c4547841d79edd629e885424"
KITS = {
    "standard": "4f80330480e14568c632050441ebae36ef069cfb6f53728d9bafa2a5c56469aa",
    "google": "f7e198657825df7956c55feaab1cadc4b076f1a384a73a0f911eea24b177a931",
}
STATION = "201d4c25ede1d7e96698d57a73f852ddc618dbe8a91450456b80f59a04fb520a"
CLASSROOM = "R10.49.10"
DECIMAL = "R10.49.9"
RECOVERY = "R10.49.11"
DASHBOARD = "R10.49.13"
SEAT = "R10.49.14"
BATCH = "R10.49.15"
FOLLOWUP = "R10.49.16"
GUIDED = "R10.49.17"
MAINTENANCE = "R10.49.18"
LEARNER = "R10.49.20"
INPUT_CHECKS = (GUIDED, MAINTENANCE, LEARNER)
SEAT_CHECKS = (SEAT, BATCH, FOLLOWUP, *INPUT_CHECKS)
GUIDANCE = (DASHBOARD, *SEAT_CHECKS)
CLASSROOM_NOTICES = (CLASSROOM, RECOVERY, *GUIDANCE)
ISOLATED = (DECIMAL, *CLASSROOM_NOTICES)
DECIMAL_INSTITUTION = "93d243954398bb6efc8c25dc903555f86953d76b84287d9dd5d97ea926acc367"
DECIMAL_KITS = {
    "standard": "b62b75c505bc175d980b4c1b250509a3c4961d5783de27715375234590f2a324",
    "google": "1136520f97df06bc7a4fb74220ab295e7fcb0af87407872c11ef8fda6f7cb0a7",
}
DECIMAL_RUNNER = station.DECIMAL_RUNNER
DECIMAL_STATION = "47948f39dc2b679ba9244940f3025f7b03330754352f3235b07722e050029ecb"
OLD_FRAME = station.OLD_FRAME
DECIMAL_FRAME = station.DECIMAL_FRAME


def _lab(data, release):
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as package:
        entry = package.getmember("Autograde-Institution-Python/source/release/" + LAB[0])
        if not entry.isfile() or entry.size != LAB[1]:
            raise ValueError("학생용 실습 파일 구성을 확인하세요.")
        with package.extractfile(entry) as f:
            raw = f.read(LAB[1] + 1)
    field.delivery._pinned_entry("student", raw, release, LAB)
    return raw


def _profiles():
    # Reuse the same reviewed kit identities as the Ubuntu installer.
    if __package__:
        from . import build_ubuntu_classroom as ubuntu, prepare_offline_classroom as offline
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import build_ubuntu_classroom as ubuntu
            import prepare_offline_classroom as offline
        finally:
            sys.path.pop(0)
    yield CURRENT, INSTITUTION, KITS
    yield DECIMAL, DECIMAL_INSTITUTION, DECIMAL_KITS
    for release in CLASSROOM_NOTICES:
        if release in ubuntu.RELEASES or release in SEAT_CHECKS:
            # A reviewed installation tarball can be rehearsed before the
            # enclosing two-edition ZIP is approved. Never guess a ZIP pin.
            yield release, ubuntu.RELEASES.get(release), {
                edition: offline.WEB_RELEASES[f"{release}-{edition}"].kit for edition in ("standard", "google")
            }


def _classroom_runtime(lab):
    # The unmodified stock ZIP is also used by the station's HTTPS probe.
    # Apply the teaching supplement to both pages displayed in the room.
    notices = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                                 "examples/python-workshop/semester/browser_notices.py"))
    notices["verify_runtime"](lab)
    updated = dict(lab, notices=lab["notices"][:9] + notices["extra_notices"]())
    notices["verify_runtime"](updated)
    if len(updated["notices"]) != 14:
        raise ValueError("실습실 화면의 실행 환경 고지 14건을 확인하세요.")
    return updated


def _source(archive):
    # Authenticate the entire input before opening *any* of its members.
    # The common classroom handout is the only file read from either tarball.
    data = kit._read(archive.absolute(), 112 << 20)
    digest = sha256(data).hexdigest()
    if digest == ARCHIVE:
        return RELEASE, _lab(data, RELEASE)
    for release, outer, pins in _profiles():
        if digest in pins.values():
            return release, _lab(data, release)
        if digest == outer:
            break
    else:
        versions = ", ".join([RELEASE, CURRENT, *ISOLATED])
        raise ValueError(f"검토한 기관 설치 원본을 지정하세요. 지원 버전은 {versions}입니다.")
    labs = []
    with ZipFile(BytesIO(data)) as bundle:
        for edition, pin in pins.items():
            path = edition + "/Autograde-Institution-Python.tar.gz"
            if bundle.namelist().count(path) != 1 or not 0 < bundle.getinfo(path).file_size <= 16 << 20:
                raise ValueError("표준판과 Google 선택판이 들어 있는 기관 ZIP을 확인하세요.")
            payload = bundle.read(path)
            if sha256(payload).hexdigest() != pin:
                raise ValueError("기관 ZIP의 설치본이 해당 판의 검토 원본과 다릅니다.")
            labs.append(_lab(payload, release))
    if labs[0] != labs[1]:
        raise ValueError("두 판의 학생용 실습 파일이 다릅니다.")
    return release, labs[0]


def _legacy_station(raw):
    # The TypeScript comment changed, but the transpiled program did not.
    # Require the exact original ZIP after restoring the old source annotation.
    result = BytesIO()
    with ZipFile(BytesIO(raw)) as old, ZipFile(result, "w") as new:
        for info in old.infolist():
            data = old.read(info)
            if info.filename == "station_runner.py":
                data = _once(data, DECIMAL_RUNNER.encode(), RUNNER.encode())
            new.writestr(info, data)
    legacy = result.getvalue()
    if sha256(legacy).hexdigest() != STATION:
        raise ValueError("이전 실습실 도구의 실행 코드가 일치하지 않습니다.")
    return legacy


def _station(raw, release):
    if release in (RELEASE, CURRENT) and sha256(raw).hexdigest() == DECIMAL_STATION:
        raw = _legacy_station(raw)
    if release == RELEASE:
        return raw
    expected = DECIMAL_STATION if release in ISOLATED else STATION
    if release not in (CURRENT, *ISOLATED) or sha256(raw).hexdigest() != expected:
        raise ValueError("실습실 연결 도구의 검토 버전을 확인하세요.")
    result = BytesIO()
    with ZipFile(BytesIO(raw)) as old, ZipFile(result, "w") as new:
        for info in old.infolist():
            data = old.read(info)
            if info.filename == "__main__.py":
                data = data.replace(RELEASE.encode(), release.encode())
            if release in ISOLATED and info.filename == "portal_station_http.py":
                # The HTTPS probe checks the response bytes and the CSP against
                # this one release-specific bridge, even for a route-only test.
                data = _once(data, OLD_FRAME.encode(), DECIMAL_FRAME.encode())
            if release in ISOLATED and info.filename == "portal_station_browser.py":
                # A pre-isolation portal would pass all three arithmetic examples.
                # Also require a fresh interpreter on every input in the HTTPS frame.
                data = _once(data, b'const code = "n = int(input())',
                             br'const code = "from decimal import getcontext\nassert getcontext().prec == 28\ngetcontext().prec = 2\nn = int(input())')
            new.writestr(info, data)
    return result.getvalue()


def _once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("실습실 점검 화면 버전과 서식을 확인하세요.")
    return source.replace(old, new)


def _bicycle_tasks(common):
    """Observe the current teaching kit, including the decline after a correct answer."""
    reuse = {row[0]: row for row in common}
    return [
        reuse["installation"],
        ("publish", "자전거 과제 공개",
         "교수자 체험 ZIP을 풀고 수업 개요 → 이전 과제 가져오기에서 Instructor.zip을 엽니다. "
         "캠퍼스 자전거 대여료 계산하기의 정답 100점과 검증용 오답 0점을 확인합니다. 브라우저 실습과 웹 제출을 "
         "허용합니다. 학생 미리보기에서 공개 예제 3개만 확인하고 시험 분반에 공개하세요."),
        reuse["login"],
        ("copycheck", "실습 파일 저장과 다시 열기",
         "학생 포털에서 새 연습 ZIP을 내려받아 풀고 Chrome에서 HTML을 여세요. 30분 이하는 0원, 이후 10분당 "
         "500원, 최대 3,000원입니다. 첫 답안에서는 초과 시간을 10으로 나눈 나머지를 버리세요. "
         "Ctrl+S 또는 ⌘S로 저장을 시작하고 한 번 취소하세요. "
         "코드를 잃지 않았는지 확인하고 다시 저장합니다. main.py를 받은 뒤에만 ‘파일 확인했어요’를 누릅니다. "
         "파일을 다시 열어 코드가 같은지, 공식 제출은 아직 0건인지 확인하세요."),
        ("submit", "첫 동시 제출",
         "각 좌석에서 같은 첫 답안 main.py를 학생 포털에 제출합니다. 접수번호를 확인하고 채점 완료를 기다리세요. "
         "세 모의 학생 모두 60점이어야 합니다. 틀린 항목을 확인하고 피드백 전까지 재제출하지 않습니다."),
        ("batch", "공통 피드백 미리보기와 선택 공개",
         "제출·채점 현황에서 테스트별 학습 현황 → 테스트 3 → 실패 인원 → 공통 피드백 작성을 엽니다. "
         "A·B만 선택하고 ‘40분과 41분의 차이를 확인하세요.’를 입력하세요. 미리보기에서는 세 학생 모두에게 "
         "안내가 보이지 않아야 합니다. ‘2명에게 공개’ 후 A·B에게만 보이고 C에게는 보이지 않는지 확인하세요."),
        ("compare", "편집기에서 두 입력 비교",
         "A가 로그아웃 후 다시 로그인해 ‘서버 제출본으로 이어서 실습’으로 버전 1을 엽니다. ‘교수자 피드백 보기’를 "
         "누르고 ‘입력 비교’에서 40분과 41분을 각각 40, 41로 입력해 비교 실행합니다. 두 출력은 모두 500입니다. "
         "점수는 여전히 60점이고 공식 제출은 1건이어야 합니다."),
        ("feedback", "확인 응답과 첫 재제출",
         "A만 ‘확인했어요’를 누릅니다. ‘피드백 확인 대기’에 B만 남는지 확인합니다. 나머지 시간이 있으면 한 구간을 "
         "더하도록 수정해 다시 비교합니다. 출력이 500과 1000이고 점수는 그대로인지 확인한 뒤 ‘제출 전 확인하기’를 "
         "거쳐 제출합니다. ‘피드백 이후 변화’에서 A는 60 → 100점, B는 재제출 대기이고 C는 없어야 합니다. "
         "‘코드 비교’에서 나머지 처리 부분을 확인하세요."),
        ("version", "최신 제출과 이전 피드백 구분",
         "A가 ‘복습하러 가기’로 버전 2를 엽니다. 버전 1의 피드백이 보이면 실패입니다. 새로 제출하지 않고 "
         "‘내 점수 → 공식 제출 이력 → 버전 1’에서 피드백과 확인 시각을 대조합니다. "
         "최신 점수 100점, 이전 최고 60점, 공식 제출 2건이어야 합니다."),
        ("followup", "피드백을 받은 답안과 최신 답안 비교",
         "B와 C도 수정해 100점을 받습니다. ‘새로고침’ 후 ‘확인 응답 없음’에 B만 남는지 확인합니다. "
         "세 사람이 처음 코드로 재제출해 60 → 100 → 60점과 이전 최고 100점을 확인합니다. "
         "‘점검 필요’에서 A·B의 #1과 #3을 비교해 점수 유지로 표시되고 A만 확인 시각이 있는지 대조하세요."),
        reuse["tabs"], reuse["turnover"],
        ("reconcile", "점수와 제출 파일 대조",
         "학기 과제 정산에서 최신 제출과 공개 최고점 두 기준으로 점수 CSV와 제출물을 받습니다. "
         "최신 60점과 최고 100점의 코드가 다른지 확인합니다. 다른 기준의 점수표를 넣어 경고를 확인하세요."),
        reuse["restore"],
    ]


def _dashboard_tasks(room, model, release):
    """Bind observation keys to their prompts without rewriting older kits."""
    installation = (
        f"전산 담당자와 실제 접속 주소와 설치판을 대조하세요. 설치 기록에서 서버 버전이 {release}인지 확인하고 "
        "채점 작업자 수를 확인하세요. 설치 예시는 작업자 4개입니다. 연결 점검에 표시된 버전은 점검 도구의 버전입니다."
        if release in SEAT_CHECKS else
        "전산 담당자와 실제 접속 주소, 설치 기록의 R10.49.13과 설치판, 채점 작업자 수를 대조하세요. "
        "설치 예시는 작업자 4개입니다. 연결 점검의 버전은 점검 도구를 가리킵니다. 서버 버전은 별도로 확인하세요.")
    if release == MAINTENANCE:
        installation += (
            " 오프라인 설치라면 의존성 검사 결과에서 표준판은 R10.49.18-standard, Google 선택판은 "
            "R10.49.18-google인지 확인하세요. 이전 판의 ZIP을 그대로 활성화하지 마세요.")
    tasks = [
        ("installation", "시험 서버와 작업자 수 대조", installation),
        ("publish", "교수자 과제 공개",
         "교수자용 시연 ZIP의 instructor-only 폴더에서 Autograde-Instructor-Python.zip을 찾습니다. "
         "과제 관리 → 이전 과제 가져오기에서 Decimal 문제의 정답 100점과 예시 오답 30점을 검증합니다. "
         "학생 미리보기에서 비공개 입력 노출 여부를 확인하고 시험 분반에 공개합니다. 브라우저 실습과 웹 제출을 모두 허용하세요."),
        ("login", "학교망 접속과 과제 수령",
         "각 PC에서 서로 다른 모의 계정으로 학생 포털에 로그인합니다. 분반과 과제를 확인하고 실습 파일을 받아 실행하세요."),
        ("submit", "첫 동시 제출",
         "점검한 좌석에서 함께 Decimal 정밀도를 항상 2로 설정한 답안을 제출합니다. "
         "각 계정의 접수번호와 30점을 확인하세요. 다음 단계에서 피드백을 확인한 뒤 재제출합니다."),
        ("feedback", "피드백 확인과 재제출",
         "교수자가 첫 답안에 의견을 남기고 ‘피드백 확인 대기’에서 확인합니다. 다른 계정에는 의견이 보이지 않아야 합니다. "
         "학생이 ‘확인했어요’를 누른 뒤 목록에서 빠지는지 확인하세요. 정밀도를 입력이 1일 때만 2로 바꿔 제출하고 "
         "처음 코드로 다시 제출합니다. 30 → 100 → 30점과 이전 최고 100점, 첫 답안에만 남은 의견과 확인 시각을 대조하세요."),
        ("turnover", "로그아웃과 좌석 교대",
         "각 좌석에서 모의 학생 A의 작성 중인 코드와 입력을 확인하고 포털에서 로그아웃하세요. 탭만 닫으면 로그인이 남을 수 있습니다. "
         "열린 탭, 뒤로 가기, 다운로드와 휴지통을 점검하고 같은 브라우저에서 B로 로그인하세요. "
         "A의 코드·입력·점수·피드백이 보이면 해당 좌석 사용을 중지하고 실패로 기록하세요. B도 로그아웃합니다."),
        ("reconcile", "점수와 제출 파일 대조",
         "학기 과제 정산에서 최신 제출과 공개 최고점 기준별로 점수 CSV·제출물 ZIP·대조 도구를 받습니다. "
         "최신 30점과 최고 100점의 코드를 대조하고 서로 다른 기준의 점수표를 넣어 경고를 확인합니다."),
        ("restore", "백업 복원 확인",
         "운영 서버와 분리한 시험 환경에 모의 수업 백업을 복원합니다. 과제, 점수, 제출 파일과 피드백 확인 시각을 대조하세요."),
    ]
    if release in (BATCH, FOLLOWUP, *INPUT_CHECKS):
        index = next(i for i, row in enumerate(tasks) if row[0] == "feedback")
        tasks[index:index + 1] = [
            ("batch", "공통 피드백 미리보기와 선택 공개",
             "모의 학생 A·B·C가 같은 항목에서 실패했는지 확인합니다. 제출·채점 현황에서 과제를 고르고 "
             "테스트별 학습 현황 → 실패 인원 → 공통 피드백 작성을 여세요. A·B만 선택하고 "
             "‘정밀도를 바꾸는 조건을 확인하세요.’를 입력합니다. 미리보기에서는 세 학생 모두에게 보이지 않아야 합니다. "
             "‘2명에게 공개’ 후 A·B의 첫 제출에만 안내가 보이고 C에게는 보이지 않는지 확인하세요. 점수는 모두 30점입니다."),
            ("feedback", "확인 응답과 재제출 이력",
             "A만 ‘확인했어요’를 누릅니다. 교수자의 ‘피드백 확인 대기’에서 B만 남는지 확인하세요. "
             "세 학생이 정밀도를 입력이 1일 때만 2로 바꿔 제출한 뒤 처음 코드로 다시 제출합니다. "
             "30 → 100 → 30점과 이전 최고 100점을 대조하세요. 공식 제출 이력에서 A·B의 첫 답안에만 안내가 남고 "
             "A만 확인 시각이 있는지 확인하세요."),
        ]
        index = next(i for i, row in enumerate(tasks) if row[0] == "login")
        tasks[index] = ("login", "학교망 접속과 과제 수령",
                        "모의 계정 A·B·C를 포함해 각 PC에서 서로 다른 학생으로 포털에 로그인합니다. "
                        "분반과 과제를 확인하고 실습 파일을 받아 실행하세요. 좌석이 부족하면 로그아웃 후 차례로 진행합니다.")
    if release in (FOLLOWUP, *INPUT_CHECKS):
        index = next(i for i, row in enumerate(tasks) if row[0] == "feedback")
        tasks[index:index + 1] = [
            ("feedback", "확인 응답과 첫 재제출",
             "A만 ‘확인했어요’를 누릅니다. ‘피드백 확인 대기’에 B만 남는지 확인하세요. "
             "A가 입력이 1일 때만 정밀도를 2로 바꿔 다시 제출합니다. ‘피드백 이후 변화’에서 "
             "A는 30 → 100점, B는 재제출 대기이며 C는 목록에 없는지 확인하세요. "
             "A의 ‘코드 비교’에서 조건문이 추가된 줄을 확인합니다."),
            ("followup", "피드백을 받은 답안과 최신 답안 비교",
             "B와 C도 같은 수정으로 100점을 받습니다. ‘새로고침’ 후 ‘확인 응답 없음’에 B만 남아야 합니다. "
             "세 사람 모두 처음 코드로 재제출해 30 → 100 → 30점과 이전 최고 100점을 대조하세요. "
             "‘점검 필요’에서 A·B가 모두 #1과 #3을 비교해 점수 유지로 표시되고 A만 확인 시각이 있는지 확인하세요."),
        ]
    if release in INPUT_CHECKS:
        index = next(i for i, row in enumerate(tasks) if row[0] == "feedback")
        tasks[index:index + 1] = [
            ("compare", "편집기에서 두 입력 비교",
             "A는 학생 포털에서 로그아웃 후 다시 로그인합니다. 과제에서 ‘서버 제출본으로 이어서 실습’을 눌러 "
             "버전 1을 열고 ‘교수자 피드백 보기’를 누르세요. ‘입력 비교’에서 공개 예제 1과 2를 선택해 ‘비교 실행’을 누릅니다. "
             "입력 1은 0.33, 입력 2는 0.67입니다. 두 번째 출력만 예제와 달라야 합니다. "
             "여기까지 A의 점수는 30점, 공식 제출은 1건이며 확인 응답은 없어야 합니다."),
            ("feedback", "확인 응답과 첫 재제출",
             "A만 편집기에서 ‘확인했어요’를 누릅니다. 코드와 두 출력이 유지되고 교수자의 ‘피드백 확인 대기’에 B만 남는지 확인하세요. "
             "A가 입력이 1일 때만 정밀도를 2로 바꾸고 다시 비교합니다. 입력 2의 출력은 0.6666666666666666666666666667입니다. "
             "두 예제와 일치하면 ‘제출 전 확인하기’를 거쳐 공식 제출합니다. ‘피드백 이후 변화’에서 "
             "A는 30 → 100점, B는 재제출 대기이며 C는 목록에 없는지 확인하세요. A의 ‘코드 비교’에서 조건문을 확인합니다."),
            ("version", "최신 제출과 이전 피드백 구분",
             "A의 100점 결과에서 ‘복습하러 가기’를 눌러 수정한 코드를 엽니다. 편집기에 버전 1의 피드백이 보이면 실패입니다. "
             "새로 제출하지 말고 편집기를 닫습니다. ‘내 점수 → 공식 제출 이력 → 버전 1’에서 첫 피드백과 확인 시각을 대조하세요. "
             "최신 점수 100점, 이전 최고 30점, 공식 제출 2건이어야 합니다."),
        ]
    if release in SEAT_CHECKS:
        index = next(i for i, row in enumerate(tasks) if row[0] == "turnover")
        tasks[index:index + 1] = [
            ("tabs", "두 탭에서 로그아웃 취소와 확정",
             "모의 학생 A가 Chrome의 첫 번째 학생 포털 탭에서 브라우저 실습 코드를 고치고 제출하지 않습니다. "
             "같은 창의 두 번째 탭에서 학생 포털을 열고 ‘로그아웃’을 누르세요. 다른 탭의 미제출 답안 경고가 보이면 "
             "‘계속 작업하기’로 취소하고 첫 번째 탭의 코드가 유지되는지 확인합니다. 두 번째 탭에서 다시 ‘로그아웃’과 "
             "‘다른 탭의 작업도 지우고 로그아웃’을 누릅니다. 첫 번째 탭에는 로그아웃 안내, 두 번째 탭에는 로그인 화면이 "
             "보이고 자동 제출은 없어야 합니다. 경고가 없거나 코드가 남으면 좌석 사용을 중지하세요."),
            ("turnover", "다음 학생에게 좌석 넘기기",
             "탭만 닫으면 로그인이 남을 수 있습니다. 로그아웃 후 뒤로 가기, 다운로드한 파일, 휴지통과 IDE 종료를 확인하세요. "
             "좌석 시작 도구를 썼다면 실습용 Chrome을 완전히 종료하고 ‘정리 완료’를 확인한 뒤 새로 시작하세요. "
             "같은 PC에서 모의 학생 B가 빈 로그인 화면으로 시작하는지 확인합니다. 로그인 후 A의 코드·입력·점수·피드백이 "
             "보이면 해당 좌석 사용을 중지하고 실패로 기록하세요. B도 로그아웃합니다."),
        ]
    if release == LEARNER:
        tasks = _bicycle_tasks(tasks)
    keys = [task[0] for task in tasks]
    model = _once(model, "const observations = ['publish', 'login', 'submit', 'turnover', 'reconcile', 'restore'];",
                  "const observations = " + field._json(keys) + ";")
    before, start, rest = room.partition("const tests = [")
    _, end, after = rest.partition("];\nconst observations = ")
    if not start or not end:
        raise ValueError("모의 수업 점검 항목을 확인하세요.")
    return before + "const tests = " + field._json(tasks) + ";\nconst observations = " + after, model


def _configure(page, controller, *, release=RELEASE):
    # Keep R10.39 byte-reproducible. Only specialize the envelope, not the
    # shared timing, exact field, failure, retry or conflict rules.
    network = controller["network"]
    network = _once(network, "const keys = ['schema',", "const keys = ['room', 'schema',")
    network = _once(network, "report.schema === 'autograde.station.v1'",
                    "report.schema === 'autograde.station.v2'")
    controller["network"] = _once(
        network, "report.portal_release === 'R10.34'", f"report.portal_release === '{release}'")
    controller["network"] = _once(
        controller["network"], "const checks = report.checks;",
        "if (report.room !== room.id) throw new Error('wrong_room');\n      const checks = report.checks;")
    model = controller["model"]
    model = _once(model, "const legacy = state?.schema === 'autograde.field.v1';",
                  "const legacy = false;")
    schema = {RELEASE: "autograde.field.v3", CURRENT: "autograde.field.v4", DECIMAL: "autograde.field.v5",
              CLASSROOM: "autograde.field.v6", RECOVERY: "autograde.field.v7",
              DASHBOARD: "autograde.field.v8", SEAT: "autograde.field.v9", BATCH: "autograde.field.v10",
              FOLLOWUP: "autograde.field.v11", GUIDED: "autograde.field.v12",
              MAINTENANCE: "autograde.field.v13", LEARNER: "autograde.field.v14"}[release]
    controller["model"] = model.replace("autograde.field.v2", schema)

    room = _once(controller["room"], "const r = state.room;", "const r = state.room;\n  prepareRequest(r);")
    room = _once(room, '"forget","import-network"', '"forget","import-network","request"')
    room = _once(room, '$("instructions").open = !report;',
                 '$("import-network").classList.toggle("primary", !!report);\n'
                 '  $("request").classList.toggle("primary", !report);')
    if release == LEARNER:
        page = _once(page, "학생용과 같은 예제 3개와 한글 출력을 확인합니다. 좌석 점검 기록에는 남기지 않습니다.",
                     "자전거 요금 예제 3개로 입력별 Python 초기화와 한글 출력을 확인합니다. "
                     "여기서 실행한 결과는 좌석 통계와 과제 성적에 반영되지 않습니다.")
    elif release in ISOLATED:
        page = _once(page, "학생용과 같은 예제 3개와 한글 출력을 확인합니다. 좌석 점검 기록에는 남기지 않습니다.",
                     "자전거 요금 예제 3개로 입력별 Python 초기화와 한글 출력을 확인합니다. "
                     "좌석 통계와 Decimal 과제 성적에는 반영되지 않습니다.")
    if release in GUIDANCE:
        room, controller["model"] = _dashboard_tasks(room, controller["model"], release)
        controller["readiness"] = _once(
            controller["readiness"], "전체 좌석 실행, 연결과 브라우저 실습, 모의 수업 독립 수행을 확인했습니다. 기관 승인은 별도입니다.",
            "좌석별 오프라인 실행과 실습실 연결 1건을 확인했습니다. 모의 수업은 담당자의 관찰 기록입니다. 기관 승인은 별도입니다.")
        if release in SEAT_CHECKS:
            failure = 'if (link === "failed" || link === "conflict")'
            controller["readiness"] = _once(
                controller["readiness"], failure,
                'if (observations.tabs === "blocked")\n'
                '      return task("tabs", "두 탭의 로그아웃을 다시 점검하세요", '
                '"해당 좌석을 넘기지 말고 전산 담당자와 미제출 답안 경고와 두 탭의 종료를 확인하세요.");\n    ' + failure)
    elif release in ISOLATED:
        room = _once(room,
                     "담당 교수가 직접 예제를 수정하고 정답·오답을 검증합니다. 학생 미리보기에서 비공개 입력이 없는지 보고 시험 분반에 공개합니다.",
                     "교수자 전용 ZIP을 풀고 과제 관리 → 이전 과제 가져오기에서 안쪽 Autograde-Instructor-Python.zip을 선택합니다. "
                     "Decimal 문제의 정답 100점과 예시 오답 30점을 검증하고 학생 미리보기에서 공개 범위를 확인합니다. "
                     "시험 분반에 공개하고 브라우저 실습과 웹 제출을 모두 허용하세요.")
        room = _once(room,
                     "모의 계정으로 60 → 100 → 60점을 만들고 최신 60점과 이전 최고 100점을 구별합니다.",
                     "모의 계정으로 Decimal 정밀도를 항상 2로 둔 답안, 입력이 1일 때만 2로 둔 답안, "
                     "다시 항상 2로 둔 답안을 제출합니다. 30 → 100 → 30점과 이전 최고 100점을 확인하세요.")
        room = _once(room, "대조 도구로 3차 60점과 2차 100점의 원본을 확인한 뒤 서로 다른 기준의 점수표를 넣어 경고를 확인합니다.",
                     "최신 30점과 최고 100점의 코드를 대조하고 서로 다른 기준의 점수표를 넣어 경고를 확인합니다.")
    elif release == CURRENT:
        page = _once(page, "학생용과 같은 예제 3개와 한글 출력을 확인합니다. 좌석 점검 기록에는 남기지 않습니다.",
                     "자전거 요금 예제 3개와 한글 출력으로 이 PC의 실행 환경을 확인합니다. "
                     "이 점검은 좌석 통계와 덧셈 과제 성적에 반영되지 않습니다.")
        room = _once(room,
                     "담당 교수가 직접 예제를 수정하고 정답·오답을 검증합니다. 학생 미리보기에서 비공개 입력이 없는지 보고 시험 분반에 공개합니다.",
                     "교수자 시연 자료의 정수 덧셈 문제를 가져와 검증합니다. 학생 미리보기에서 비공개 입력이 없는지 확인하고 시험 분반에 공개합니다. "
                     "브라우저 실습과 웹 제출을 모두 허용하세요.")
        room = _once(room,
                     "모의 계정으로 60 → 100 → 60점을 만들고 최신 60점과 이전 최고 100점을 구별합니다.",
                     "시연용 덧셈 문제의 예시 오답을 제출하고 힌트를 보고 고칩니다. 최신 100점과 이전 최고 70점을 확인합니다. "
                     "정산 기준을 비교하려면 모의 계정으로 예시 오답을 한 번 더 제출하세요.")
        room = _once(room, "대조 도구로 3차 60점과 2차 100점의 원본을 확인한 뒤 서로 다른 기준의 점수표를 넣어 경고를 확인합니다.",
                     "세 번째로 오답을 제출했다면 최신 70점과 최고 100점의 코드를 대조합니다. "
                     "서로 다른 기준의 점수표를 넣어 경고를 확인합니다.")
    controller["room"] = _once(
        room, 'const problem = error.message === "clock"',
        'const problem = error.message === "wrong_room" ? "다른 회차의 결과입니다. 이 회차의 요청서로 다시 점검하세요." :\n'
        '      error.message === "clock"')
    controller["request"] = _once(field._text(field.STATIC / "request.js"), RELEASE, release)

    head, start, tail = page.partition('    <section id="network"')
    _, end, rest = tail.partition('    <section id="tasks"')
    if not start or not end:
        raise ValueError("전산 담당자 안내 영역을 확인하세요.")
    page = head + _once(field._text(field.STATIC / "request.html"), RELEASE, release) + end + rest
    if release in GUIDANCE:
        page = _once(page, "실습실에서 받은 JSON 한 개를 여세요. 경고가 있으면 해결 방법을 안내합니다.",
                     "실습실을 대표하는 PC 한 대의 결과를 여세요. 이 점검으로 모든 좌석의 접속이나 서버 버전을 확인할 수 없습니다.")
    return _once(page, "Autograde · R10.39", f"Autograde · {release} · 내부 평가용")


def build(archive, *, output=None, check=None):
    if (output is None) == (check is None):
        raise ValueError("생성 또는 확인 중 하나를 선택하세요.")
    release, raw = _source(archive)
    name = f"Autograde-Field-{release}.zip"
    if output and output.name != name:
        raise ValueError("새 ZIP 파일명은 " + name + "입니다.")
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch).resolve() / "Autograde-Station.pyz"
        info = station.build(path, room=True)
        if info["runner_sha256"] != DECIMAL_RUNNER and (
                release in ISOLATED or info["runner_sha256"] != RUNNER):
            raise ValueError("학생 포털 실행기의 검토 버전을 확인하세요.")
        command = _station(kit._read(path, 256 << 10), release)
        runtime = field._public_runtime(raw)
        if release in CLASSROOM_NOTICES:
            runtime = _classroom_runtime(runtime)
        files = {
            path.name: command,
            LAB[0]: raw,
            "START.html": field._render(runtime, customize=partial(_configure, release=release),
                                        isolated=release in ISOLATED),
        }
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode("ascii")
    payload = field.delivery._pack_preview(files)
    if check:
        if kit._read(check.absolute(), len(payload)) != payload:
            raise ValueError("다시 만든 실습실 점검 ZIP과 일치하지 않습니다.")
    else:
        _publish(output.absolute(), payload)
    return dict(name=name, release=release, bytes=len(payload), sha256=sha256(payload).hexdigest(),
                station_sha256=sha256(command).hexdigest(), lab_sha256=LAB[2], production_approved=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="실습실 점검 화면과 전산 담당자용 도구를 함께 준비합니다.")
    cli.add_argument("--archive", type=Path, required=True)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(build(args.archive, output=args.output, check=args.check)))
    except (ValueError, OSError, BadZipFile, tarfile.TarError, KeyError) as error:
        cli.error(str(error))
