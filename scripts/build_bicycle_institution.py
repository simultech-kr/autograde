"""Offline evaluation builds for new institutional installations only."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "R10.49.42"
# 420 inputs before transfer support, 422 from .40. Excludes the lab,
# generated requirements and wheel. Each label has exactly one snapshot.
ISSUED_INPUTS = {
    "R10.49.38": "d5b4042c41543777853f3ecc3e53d5195a4a976b581649c4ce96870839906874",
    "R10.49.39": "94dc239b1673883868eb823891c0fb3f737380ad8bbf4e95048d3dd597329071",
    "R10.49.40": "26a5a3e7a4939e017eceb4f43f328ce5af4036438c1e18437fb366f010d066ec",
    "R10.49.41": "254011fec52a02b3e7c4a40d37358e934ab7e60de878518886887d85871a45fb",
}
CANDIDATE_INPUT = "2d08bba19d3f101d658181052a981e8d4e37550eb82e27eb5ddda7ff5e4c6719"
VERSIONS = (*ISSUED_INPUTS, VERSION)
AUTOSAVE_VERSIONS = {"R10.49.41", VERSION}
TRANSFER_VERSIONS = {"R10.49.40"} | AUTOSAVE_VERSIONS
TARIFF = "src/autograde/python_tariff.py"
BASE_MODULES = frozenset({
    TARIFF,
    "src/autograde/semester_gradebook.py",
    "src/autograde/instructor_semester_gradebook.py",
})
TRANSFER_MODULES = frozenset({
    "src/autograde/assignment_transfer.py",
    "src/autograde/instructor_assignment_transfer.py",
})
TRIAL_MODULES = BASE_MODULES | TRANSFER_MODULES
# Keep the performance release's scheduler and its companion changes together.
PERFORMANCE_BACKEND = {
    "src/autograde/fixed_stdio_grader.py": "c3491ca7f28adfee2759d429da4bc43eed4735dff340dce46c5c2d25c64a4924",
    "src/autograde/platform_bundle.py": "73b08f6c6487fbce65abb2ae0643b565c1a5b1bbe050cb77c1314bce1212d4b7",
    "src/autograde/platform_grader.py": "73bbfa4cbbf068feb9c30e6dfde4f059023b8b7be46a8cd99e003baa243ac399",
    "src/autograde/platform_state.py": "b7d344515d35b33e9f5b5b90ebb21ccd5cf81f96d26de66541b72f4e43d0bfd7",
    "src/autograde/python_web_submission.py": "77902829c6353036eb2ee7b0f744809bfc3a3981913e1c3f4b6a9b70113dec75",
}
# Both prior editions have these exact files. Dropping new modules into the
# previous portal would leave no working instructor route or new case check.
PRE_TRANSFER_FILES = {
    "src/autograde/instructor_web.py": "2e0c19bdd75882c46cc2db83ee89cf5ce659e65978325ab8e5f1bc5d721a6690",
    "src/autograde/platform_http.py": "eddf05b2d4ab943b3394b3a626952c84091fba0a827f061edd4d4c40acfbc778",
    "src/autograde/assignment_case_review.py": "b5b971e902491872a0b2acac00793a2d5c68521f7a36520e7ff36aaf528245f1",
}
# The reviewed 417 server, installer and web paths plus the explicit modules above.
SOURCE_NAMES = "cb99a66c2118702dd6b09b99a58c1bd8042de14540720e04cbdcf5a69a1a6aa0"
LOCKS = {
    "uv.lock": "97c916449cb3af8b2a2fc52040917196273a63122f385d24d4d3336d75482e53",
    "web/package-lock.json": "599c40078d5f7640daece09de146cc47852475b19b74f1cf66a7d0adead85bf6",
}
REQUIREMENTS = {
    "standard": "3f9e5e63df35cf0a22732bf6e1c943e58ca073f444f2ef11efded90bd5f257e4",
    "google": "5db644b26eca1e20d7c85158b5b92027014a8973365c640d75e1ab662eb06f27",
}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
TRANSFER_GUIDE = """이미 같은 서버의 다른 분반에서 만든 과제라면 **새 분반**의 **과제 관리 → 이전 과제 가져오기 → 다른 수업에서 가져오기**를 엽니다.
원본 수업을 고르고 **과제 보기 → 내용 확인**에서 두 분반과 채점 기준을 확인하세요.
새 마감을 정하고 **비공개 초안으로 가져오기**를 누릅니다. 기존 수강생·제출물·점수·일정은 복사되지 않습니다.
새 분반에서 다시 검증한 다음 공개하세요. 다른 서버에서 옮길 때는 **ZIP 파일로 가져오기**를 사용합니다.

"""
ACTIVATION_GUIDE = """수업 개요의 **학생 본인 확인**에서 **발급 대기** 또는 **입력 대기**를 누르면 해당 학생만 표시됩니다.
수강 신청이나 유효한 코드가 없는 학생은 두 목록에 나타나지 않을 수 있습니다.
**수강 상태 새로고침**으로 확인하고 학생이 기한을 넘기면 본인 확인 후 다시 발급하세요.

"""
AUTOSAVE_GUIDE = """   연습 중 **서버 임시본 → 자동 저장 켜기**를 선택할 수 있습니다. 지금 작성한 main.py를 저장하고
   이후 입력을 멈추면 약 2초 뒤 다시 저장합니다. 실행 결과와 직접 입력한 테스트 값은 제외됩니다.
   저장 시각을 확인하세요. 다른 창으로 이동하거나 실습을 닫으면 자동 저장이 꺼집니다.
   다른 자리에서는 같은 계정으로 **서버 임시본 → 임시본 불러오기**를 먼저 선택합니다.
   다른 창에서 저장했거나 응답을 받지 못하면 자동 저장이 중단됩니다. 지금 코드를 개인 저장소에
   보관하고 임시본 시각을 확인하세요. 임시 저장은 공식 제출에 포함되지 않습니다.
"""
RATE_LIMIT_GUIDE = """   요청이 몰려 저장을 기다릴 때는 입력한 코드를 그대로 두고 창을 유지하세요.
   같은 과제를 여러 창에서 반복 저장하지 마세요. 저장 시각이 갱신된 뒤 자리를 옮기세요.
   대기가 계속되면 현재 코드를 따로 보관한 뒤 교수자에게 알려 주세요.
"""
README = f"""# Python 실습 서버 {VERSION} · 기관 평가용

모의 분반에서 교수자가 Python 과제를 만들고 학생이 브라우저로 제출해 **60점 → 100점**을 확인합니다.
이 시연에는 학생 IDE 설치나 과제 수령 코드가 필요 없습니다.

**이 폴더는 전산 담당자와 교수자 전용입니다.** 정답과 비공개 테스트가 들어 있습니다.
학생에게는 수강 안내 링크만 전달하세요. 운영 중인 서버나 실제 수강생 명단에는 사용하지 마세요.

## 전산 담당자 · 새 시험 서버 준비

1. 첫 수업에는 `server/standard.tar.gz`를 사용하세요. Google 연동을 시험할 때만
   `server/google.tar.gz`를 선택합니다. Google 인증 정보는 별도로 준비해야 합니다.
2. 별도로 전달받은 SHA-256과 배포 출처를 대조하세요. 이 폴더에서 Ubuntu는
   `sha256sum -c SHA256SUMS`, macOS는 `shasum -a 256 -c SHA256SUMS`로 전부 확인하세요.
   두 판의 압축 해제 폴더명이 같으므로 선택한 파일 하나만 빈 폴더에 풉니다.
3. `Autograde-Institution-Python/START-HERE.md`의 **1~4단계**에 따라 도메인, 인증서,
   채점 이미지와 의존성을 준비하고 설치합니다. 내부 `source`의 README는 개발용으로,
   일부 링크는 개발 저장소에서만 열립니다. 설치와 수업 절차는 `START-HERE.md`를 사용하세요.
   학생 가입 직후에도 교수자가 과제를 가져올 수 있도록 동봉 Nginx 설정은
   교수자 업로드 요청을 `portal_faculty`로 분리합니다. 기존 운영 설정은 자동으로 바뀌지 않습니다.
4. **5단계**에서 관리자 인증 앱을 등록하고 시험 분반과 교수자 계정을 연결합니다.
   학번 `990003` 한 명의 모의 명단을 등록한 후 **수업 운영 시작**을 누릅니다.
5. **6단계**의 **Python 3.12 예제 채점 포함 → 준비 상태 점검**에서 기본 문제의 정답 100점,
   오답 0점을 확인합니다. 아래 맞춤 과제의 검증용 오답은 60점입니다.

## 교수자와 모의 학생 · 첫 수강 연결

`START-HERE.md` **6단계의 모의 학생 초대와 수강 확인**까지 진행하세요.
교수자와 학생은 서로 다른 브라우저 프로필을 사용합니다. 인증 과정은 화면에 공유하지 마세요.

{ACTIVATION_GUIDE}1. 교수자가 **학생 초대 링크와 수강 안내 → 링크만 복사**로 시험 분반 주소를 전달합니다.
2. 학생이 링크에서 학번 `990003`과 개인 비밀번호로 회원가입하고 **이 수업 수강 신청**을 누릅니다.
3. 교수자가 **학생 명단 관리 → 발급 대기 1명 → 본인 확인 코드 발급**에서 학번과 발급 목적을 확인하고
   본인 확인 사유를 입력합니다. 확인란을 선택하고 **일회용 코드 발급**을 누릅니다.
   화면 공유를 멈추고 **개인 코드 보기**를 열어 학생에게만 전달한 뒤 코드 화면을 닫습니다.
4. 학생이 15분 안에 활성화 코드를 입력하고 **계정 활성화**를 누릅니다.
   교수자는 **입력 대기**에서 진행 상황을 확인합니다. **코드 재발급** 시 이전 코드는 만료됩니다.
   분반 홈을 새로고침해 **이용 가능 1명**을 확인합니다.

## 교수자 · 자전거 대여료 문제 만들기

{TRANSFER_GUIDE}이미 만든 교수자용 `instructor.zip`이 있으면 **수업 개요 → 이전 과제 가져오기**를 선택합니다.
문제명과 조건을 대조하고 마감 시각을 정한 뒤 **비공개 초안으로 가져오기**를 누릅니다.
가져온 과제도 정답과 오답을 검토하고 검증을 통과한 다음 공개해야 합니다.

6단계의 기본 예제 대신 아래 조건으로 한 문제만 만드세요. 원래 예제의 파일은 30분 무료 기준입니다.

1. **수업 열기 → 과제 준비·공개 → 새 과제 등록 → Python 실습 선택 → 자전거 요금 조건 바꾸기**를 엽니다.
2. 무료 시간 `25`, 추가 단위 `15`, 단위 요금 `700`, 최대 요금 `4200`을 입력합니다.
   25분은 0원, 55분은 1,400원, 26분은 700원인지 확인하고 **이 조건으로 초안 만들기**를 누릅니다.
3. 시연 시간이 수령 기간에 포함되는지 확인합니다. **채점 완료 즉시 점수와 피드백 공개**를
   선택하고 **문제·일정 저장**을 누릅니다.
4. **화면 공유를 멈추세요.** **3. 교수자 채점 자료 → 정답·오답 코드 직접 편집**에서
   생성된 두 답안을 검토하고 오답만 모의 실습용으로 준비합니다.
   ZIP을 쓴다면 **등록한 채점 ZIP 다운로드**의 `negative/main.py`가 오답, `solution/main.py`가 정답입니다.
   **현재 설정의 채점 템플릿 ZIP 다운로드**에는 다른 예시가 들어 있습니다.
5. 코드 검토와 서버 실행 승인란에 표시하고 **현재 저장 버전 검증 시작**을 누릅니다.
   정답 100점과 오답 60점을 확인하고 **학생 화면 미리보기**에서 문제와 시작 코드를 확인합니다.
6. **학생 공개 → 브라우저 + IDE**를 선택합니다. 연습 ZIP 제공과 웹 공식 제출 성적 반영을
   각각 확인하고 시험 분반 공개 확인란을 선택한 뒤 **과제와 브라우저 실습 함께 공개**를 누릅니다.
   이미 IDE 전용으로 공개했다면 **브라우저 실습 설정**에서 두 항목을 확인하고 **브라우저 실습 허용**을 누릅니다.

## 모의 학생 · 첫 풀이와 재제출 비교

1. **내 수업**에서 방금 만든 과제의 **브라우저에서 실습**을 열고 준비한 오답을 입력합니다.
   **예제 실행** 결과는 2/3입니다. 26분에 700원 대신 0원이 나옵니다. 아직 공식 제출 전입니다.
{AUTOSAVE_GUIDE}{RATE_LIMIT_GUIDE}2. **제출 전 확인하기**에서 분반과 답안을 확인하고 제출 확인란을 선택합니다.
   **이 코드로 공식 제출**을 한 번 누르고 접수번호를 확인합니다.
   접수 확인이 지연되면 탭을 열어 둡니다. 대기 시간이 끝나면 기존 요청의 접수 여부부터
   조회합니다. 조회로 접수를 확인한 경우 수정 힌트는 아래 버튼으로 직접 엽니다.
   채점 후 **내 점수**에서 60점과 **평가 항목·수정 힌트 보기**를 확인합니다.
3. **과제로 돌아가기 → 작성한 코드 이어서 실습**에서 `extra_minutes // 15`를
   `(extra_minutes + 14) // 15`로 고칩니다. 예제 3/3을 확인하고 같은 순서로 재제출합니다.
4. **이번 점수 100점 · 이전 최고 60점**을 확인합니다. 교수자는 **제출·점수 확인**에서
   **코드·제출 이력 확인 → 직전 제출과 코드 비교**로 두 답안을 비교합니다.

## 교수자 · 엑셀 없이 실습 점수 공개

1. **학생별 결과·학기 정산 → 분반 전체 정산**에서 **공개 최고점** 기준으로
   학번 `990003`의 100점을 확인합니다. **공개 전 점수**나 **이전 제출 미확정**이
   있으면 해당 학생의 접수와 채점 상태를 확인한 뒤 새로 조회합니다.
2. **추가할 항목 → 과제별 점수와 합계**를 선택하고 **성적표에 반영**을 누릅니다.
   검색과 관계없이 수강생 전체의 비공개 초안이 만들어지며 현재 공개본이 유지됩니다.
   **실습 점수 반영 내역**에서 추가·갱신된 항목과 기존 시험·출석 점수를 확인하세요.
   미제출·미확정 점수가 있으면 실습 합계는 빈칸입니다. 직접 입력한 총점은 바뀌지 않습니다.
3. 공개할 항목을 확인하고 **선택 항목으로 학생 화면 미리보기**를 누릅니다.
   **현재 공개본과 비교**에서 변경되거나 빠지는 학생과 항목을 확인합니다.
   명단이나 점수가 바뀌었다면 정산 화면부터 다시 검토합니다.
4. 공개 대상과 항목이 맞을 때만 확인란을 선택하고 **선택 항목 학생 공개**를 누릅니다.
   공개하면 기존 성적표 전체를 교체합니다. 학생이 **내 점수 → 시험·출석 성적**에서
   자신의 실습 점수 100점을 확인합니다.

검토 중 재제출이 들어오면 초안의 **최신 정산에서 다시 반영**을 누릅니다. 이미 공개했다면
**분반 전체 정산**으로 돌아갑니다. 기존과 같은 과제 조합으로 갱신하세요. 기존 실습 합계와
일부 과제만 겹치면 반영이 보류됩니다. **합계만**을 선택해도 이전에 추가한 과제별 점수는
함께 갱신됩니다. 새 초안도 검토 후 공개하세요.

파일이 필요할 때만 **수강생 엑셀 저장 (.xlsx)**을 사용합니다. 총점은 고정값입니다.
최신 제출 기준의 점수 CSV에는 공개 전 점수도 들어갑니다. 다운로드만으로는 학생에게
점수가 공개되지 않습니다.

## 수업 종료 전 확인

채점 직후 SQLite가 일시적으로 잠긴 경우에는 결과 저장만 최대 두 번 더 시도합니다.
학생 코드를 자동으로 다시 실행하지 않습니다. 지연이 계속되면 접수번호를 확인하고
교수자 화면에서 해당 제출의 처리 상태를 확인합니다.

기관 관리자는 **서버·실습실 운영 → 채점 작업 사본 점검**에서 작업 폴더 개수와
파일 크기 합계를 확인할 수 있습니다. 진행 중이거나 실패한 작업, 예전 사본도 포함합니다.
점검 버튼은 파일을 삭제하지 않습니다. 새 격리 채점은 결과를 저장한 뒤 이번 작업에서
만든 사본만 정리합니다. 접수 원본, 정답·테스트 원본, 점수와 피드백은 유지합니다.

양쪽 모두 로그아웃하고 전산 담당자가 `START-HERE.md` **7단계**에 따라 시험 서버를
중지하고 백업합니다. 보존한 데이터와 비교할 때 학생에게 공개된 성적표가 다르면
복원이 중단됩니다. 마지막 공개·수정·숨김 이후의 백업을 사용하세요.
"""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def builder():
    """Extend only this build instance. Historical release scripts stay immutable."""
    spec = importlib.util.spec_from_file_location("_institution34", ROOT / "scripts/build_python_institution.py")
    kit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit)
    # Always collect both transfer files if present, even for an older label.
    # Otherwise an untracked .40 module would be silently omitted from review.
    kit.TRIAL_FILES = kit.TRIAL_FILES | TRIAL_MODULES
    return kit


def check_inventory(snapshot, *, version=VERSION):
    if version not in VERSIONS:
        raise ValueError("Unsupported institutional evaluation version")
    modules = TRIAL_MODULES if version in TRANSFER_VERSIONS else BASE_MODULES
    names = ("\n".join(sorted(set(snapshot) - modules)) + "\n").encode()
    if digest(names) != SOURCE_NAMES or not modules.issubset(snapshot):
        raise ValueError("Unreviewed source inventory or missing trial module")
    if any(snapshot.get(name) != sha for name, sha in LOCKS.items()):
        raise ValueError("Review dependency lock changes before building this edition")
    identity = digest(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode())
    if version in ISSUED_INPUTS:
        if identity != ISSUED_INPUTS[version]:
            raise ValueError("Source inputs differ from the issued institutional release " + version)
    else:
        if any(snapshot.get(name) != sha for name, sha in PERFORMANCE_BACKEND.items()):
            raise ValueError("Grading backend does not match the selected institutional release")
        if any(snapshot.get(name) in (None, sha) for name, sha in PRE_TRANSFER_FILES.items()):
            raise ValueError("Assignment transfer requires the updated instructor portal and case review")
        if identity != CANDIDATE_INPUT:
            raise ValueError("Source inputs differ from the reviewed candidate " + version)


def check_wheel(data, sources):
    package = {name.removeprefix("src/"): sha for name, sha in sources.items()
               if name.startswith("src/autograde/")}
    info = {f"school_autograde-0.1.0.dist-info/{n}"
            for n in ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")}
    with zipfile.ZipFile(io.BytesIO(data)) as zipped:
        names = zipped.namelist()
        if len(names) != len(set(names)) or set(names) != package.keys() | info:
            raise ValueError("Wheel file list differs from reviewed source")
        for name, expected in package.items():
            if digest(zipped.read(name)) != expected:
                raise ValueError("Wheel content differs from source " + name)


def verify_archive(kit, archive, edition, inputs):
    deploy = kit.deploy
    manifest = {**inputs, deploy.PYTHON_LAB: deploy.PYTHON_LAB_SHA256,
                deploy.SERVER_REQUIREMENTS: REQUIREMENTS[edition]}
    allowed = {"source/" + name for name in (*manifest, WHEEL, deploy.EXPORT_MANIFEST)}
    allowed.update({"RELEASE.json", "SHA256SUMS", "START-HERE.md"})
    allowed.update(f"source/config/deployment/institution-{os_name}.example.json"
                   for os_name in kit.PROFILE_HASHES)
    allowed.update(f"source/docs/operations/{name}.md" for name in kit.GUIDES
                   if name != "google-classroom" or edition == "google")
    files = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            prefix, _, name = member.name.partition("/")
            if prefix != kit.NAME or not member.isfile() or name not in allowed or name in files:
                raise ValueError("Unexpected archive member")
            files[name] = tar.extractfile(member).read()
    if files.keys() != allowed:
        raise ValueError("Incomplete server edition")
    wheel = files["source/" + WHEEL]
    check_wheel(wheel, inputs)
    manifest[WHEEL] = digest(wheel)
    for name, sha in manifest.items():
        if digest(files["source/" + name]) != sha:
            raise ValueError("Unexpected packaged content " + name)
    if json.loads(files["source/" + deploy.EXPORT_MANIFEST]) != manifest:
        raise ValueError("Unverified installation manifest")
    if any(re.search(rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----", data) for data in files.values()):
        raise ValueError("Private key in release material")
    receipt = json.loads(files["RELEASE.json"])
    if (receipt["trial"] is not True or receipt["production_approved"] is not False
            or receipt.get("google_client_available", False) != (edition == "google")
            or receipt["wheel_sha256"] != manifest[WHEEL]):
        raise ValueError("Unexpected release scope")
    return dict(receipt, sha256=kit.sha(archive))


SMOKE = """
import io, sqlite3, sys, zipfile
from contextlib import closing
from pathlib import Path
site, edition = sys.argv[1:]
sys.path.insert(0, site)
import uvicorn, python_multipart, autograde.instructor_account_web
from autograde import instructor_semester_gradebook, python_tariff, python_workshop, restore_students, semester_gradebook
from autograde.assignment_case_review import case_review
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_gradebook import SCHEMA
from autograde.instructor_web import InstructorWeb
if edition == "google":
    import google.auth, requests
else:
    import importlib.util
    assert importlib.util.find_spec("google") is None
for module in (python_tariff, python_workshop, semester_gradebook, instructor_semester_gradebook, restore_students):
    assert Path(module.__file__).resolve().is_relative_to(site)
# The wheel itself must reject backups taken before grades were published.
with closing(sqlite3.connect(":memory:")) as saved, closing(sqlite3.connect(":memory:")) as live:
    saved.row_factory = live.row_factory = sqlite3.Row
    live.executescript(SCHEMA)
    restore_students.check_students(saved, live)
    live.execute('''INSERT INTO course_gradebooks
        (course_key,draft_id,title,filename,sheet_name,status,base_revision,columns_json,selected_json,created_at)
        VALUES ('py101','d','demo','demo.xlsx','demo','published',0,'[]','[]','2026-01-01')''')
    live.execute("INSERT INTO course_gradebook_state(course_key,publication_id) VALUES ('py101','d')")
    try:
        restore_students.check_students(saved, live)
    except SnapshotCheckError as exc:
        assert exc.code == "student_publication_mismatch"
    else:
        raise AssertionError("Installed restore guard would remove the current public gradebook")
view = object.__new__(InstructorWeb)
form = view._tariff_workshop("/courses/py101/instructor", {"csrf": "synthetic"}, lambda: "")
assert 'id="tariff-preview"' in form and 'data-form-kind="tariff"' in form
for field in ("free_minutes", "block_minutes", "block_fee", "fee_limit"):
    assert f'name="{field}"' in form
assert python_workshop.build_workshop()["document"]["tests"]
bundle = python_workshop.build_workshop(tariff=dict(
    free_minutes="25", block_minutes="15", block_fee="700", fee_limit="4200"))
document = bundle["document"]
assert not case_review(document)["blocker"]
assert [int(row["output"]) for row in document["tests"]] == [0, 1400, 700, 2800, 4200]
with zipfile.ZipFile(io.BytesIO(bundle["starter"])) as starter:
    assert sorted(starter.namelist()) == ["README.md", "main.py"]
with zipfile.ZipFile(io.BytesIO(bundle["grading"])) as grading:
    assert sorted(grading.namelist()) == ["negative/main.py", "solution/main.py", "tests.json"]
"""


TRANSFER_SMOKE = """
from autograde import assignment_transfer, instructor_assignment_transfer
for module in (assignment_transfer, instructor_assignment_transfer):
    assert Path(module.__file__).resolve().is_relative_to(site)
assert callable(assignment_transfer.preview) and callable(assignment_transfer.copy_draft)
assert callable(instructor_assignment_transfer.handle)
tabs = instructor_assignment_transfer.source_tabs("/courses/py101/instructor", {}, active="course")
assert "/courses/py101/instructor/assignments/from-course" in tabs
assert "/courses/py101/instructor/assignments/import" in tabs
"""


@contextmanager
def installed_site(kit, archive, wheelhouse):
    """Install an already verified kit in a temporary offline site for inspection."""
    with tempfile.TemporaryDirectory(dir=archive.parent) as folder:
        scratch = Path(folder)
        env = kit.build_environment(scratch)
        site = scratch / "site"
        with tarfile.open(archive, "r:gz") as tar:
            for name in (WHEEL, kit.deploy.SERVER_REQUIREMENTS):
                member = tar.getmember(f"{kit.NAME}/source/{name}")
                (scratch / Path(name).name).write_bytes(tar.extractfile(member).read())
        install = [shutil.which("uv"), "pip", "install", "--target", str(site), "--python", sys.executable,
                   "--offline", "--no-config", "--no-index", "--no-cache", "--no-python-downloads",
                   "--no-build", "--link-mode", "copy"]
        subprocess.run([*install, "--require-hashes", "--find-links", str(wheelhouse.resolve(strict=True)),
                        "-r", Path(kit.deploy.SERVER_REQUIREMENTS).name], cwd=scratch, env=env, check=True)
        subprocess.run([*install, "--no-deps", Path(WHEEL).name], cwd=scratch, env=env, check=True)
        yield site, env


def smoke_install(kit, archive, edition, wheelhouse, *, version=VERSION):
    """Run from the distributed wheel without access to checkout or user site imports."""
    with installed_site(kit, archive, wheelhouse) as (site, env):
        smoke = SMOKE + TRANSFER_SMOKE if version in TRANSFER_VERSIONS else SMOKE
        subprocess.run([sys.executable, "-ISB", "-c", smoke, str(site), edition],
                       cwd=site.parent, env=env, check=True)
    print("Verified offline installation of " + edition, file=sys.stderr)


def build(lab: Path, output: Path, wheelhouse: Path | None = None, *, version: str = VERSION):
    if version not in VERSIONS:
        raise ValueError("Unsupported institutional evaluation version")
    output = output.absolute()
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("Select a new directory in an existing, non-aliased parent")
    kit = builder()
    inputs, commit, dirty = kit.snapshot(ROOT, True)
    check_inventory(inputs, version=version)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "candidate"
        stage.mkdir(mode=0o700)
        editions = {}
        for edition in REQUIREMENTS:
            archive = stage / "server" / f"{edition}.tar.gz"
            kit.build(archive, trial=True, python_lab=lab, with_google=edition == "google")
            editions[edition] = verify_archive(kit, archive, edition, inputs)
            if wheelhouse:
                smoke_install(kit, archive, edition, wheelhouse, version=version)
        if kit.snapshot(ROOT, True) != (inputs, commit, dirty):
            raise ValueError("Inputs changed between editions")
        if editions["standard"]["wheel_sha256"] != editions["google"]["wheel_sha256"]:
            raise ValueError("Server wheel differs between editions")
        report = dict(candidate=version, new_install_only=True, editions=editions)
        (stage / "CHECK.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        guide = README.replace(VERSION, version)
        if version != VERSION:
            guide = guide.replace(RATE_LIMIT_GUIDE, "")
        if version not in AUTOSAVE_VERSIONS:
            guide = guide.replace(ACTIVATION_GUIDE, "").replace(AUTOSAVE_GUIDE, "")
        if version not in TRANSFER_VERSIONS:
            guide = guide.replace(TRANSFER_GUIDE, "")
        (stage / "README.md").write_text(guide, encoding="utf-8")
        checksums = "".join(f"{kit.sha(p)}  {p.relative_to(stage).as_posix()}\n"
                            for p in sorted(stage.rglob("*")) if p.is_file())
        (stage / "SHA256SUMS").write_text(checksums, encoding="utf-8")
        if os.path.lexists(output):
            raise ValueError("Output appeared during build")
        stage.rename(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, required=True, help="Reviewed Autograde-Python-Lab.zip")
    parser.add_argument("--output", type=Path, required=True, help="New directory for both server editions")
    parser.add_argument("--wheelhouse", type=Path, help="Optional local dependency wheels for offline clean installs")
    parser.add_argument("--version", choices=VERSIONS, default=VERSION, help="Institutional evaluation label")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.lab, args.output, args.wheelhouse, version=args.version), sort_keys=True))
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
