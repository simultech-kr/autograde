"""Build a version-matched Mac server handoff from pinned, synthetic evidence."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import zipfile

if __package__:
    from . import build_portal_handoff as base
    from .installation_review import kit as reference
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_portal_handoff as base
    from installation_review import kit as reference


RELEASE = "R10.35"
NAME = f"Autograde-Portal-{RELEASE}-macos-arm64"
PRIOR = "2a56676a238df96505762f6fdf919475efd95ea2321e2c144932b2dc000ca2b1"
STATION = "Autograde-Station.pyz"
STUDENT_SAMPLE = "87acc332015485c058c44e7fa26310ff2551fcace6f25d2947973454598f6f6c"
PINS = {
    base.KIT: base.review.FACULTY_EDITOR_KIT,
    base.GRADER: base.PINS[base.GRADER],
    base.RUNNER: "b4a4fd3abb7bbd82738c691c45cf35426a900f6ed631658bb828f431260f6d64",
    base.INSPECTOR: "73950c2ec21b0ad14c05ae4bf691204797cb12115ccf5c94de0812a93c2a833e",
    STATION: "b3698596b25b93ecb77ea3e9e49da70f2ed1f9b423d23229296a0dec47a4198d",
}
INSTALLED = "639c490d60207e49d75e838151e4a036970bf9b6c1ab4fe4839196bdf441225f"
CHANGED = "856a7e3e8534e458add6d0c4cdb2553437263f8ff3b67ce22c880fbbd670884c"
DRAFT_RELEASE = "R10.36"
DRAFT_NAME = f"Autograde-Portal-{DRAFT_RELEASE}-macos-arm64"
DRAFT_PINS = {
    **PINS,
    base.KIT: base.review.DRAFT_EDITOR_KIT,
    base.RUNNER: "c094cc80abf22c4041778d3c11d3a4e3060c2ca94dd8bbbb4dfae99b9aae6c81",
    base.INSPECTOR: "60c3fa68b529301b9cec80a418a6660ba6f1d0149c41dad841fba1b87af5b7b6",
}
DRAFT_INSTALLED = "ed8ebe4484b334cdbc3a5bccd585d2d9f6d92f7dcc0a07c1669c91a8a0c3c352"
DRAFT_CHANGED = "b4126053ba67035521a288084107506de31b936a3153268de9be3a1e4314524b"
STOP_RELEASE = "R10.37"
STOP_NAME = f"Autograde-Portal-{STOP_RELEASE}-macos-arm64"
STOP_PINS = {
    **PINS,
    base.KIT: base.review.VERIFIED_STOP_KIT,
    base.RUNNER: "9efce4dce12dd4e6af1814d6f0c5af64d3bfe9a4649a0b7cf16793778e61acaf",
    base.INSPECTOR: "eb183fc87e1e7d5ff5412f9b615e9b160467b865e629bc1ff48f1b538a381bc8",
}
STOP_INSTALLED = "dfb61293e747ff78680a1fdb23c1f531d1e80ca2bc3f5300f3ebcfc5116d28e0"
STOP_CHANGED = "f84a29b2a75c106b3c101a895a25be7f4dad4fad300f2b5b5a4b86d4988abfdb"
STUDIO_RELEASE = "R10.38"
STUDIO_NAME = f"Autograde-Portal-{STUDIO_RELEASE}-macos-arm64"
STUDIO_PINS = {
    **PINS,
    base.KIT: base.review.STUDIO_KIT,
    base.RUNNER: "7ca800c110a46ea562e3a7d26f1937f2378ce5a7e1c021c7c01e6d3edf227512",
    base.INSPECTOR: "ec63265bbdddeeb6c44a741920bdc11af7ea91966fc3c73bb37c118b2071231c",
}
STUDIO_INSTALLED = "f2a00478cd2e6f99b235e35a41bcc390de016fc5fa1b11a858c679061e96c3df"
STUDIO_CHANGED = "37500f2816171a06747889a8971d1382a30c40a439f01c8163ef6357087bdcbc"
CHECK_RELEASE = "R10.39"
CHECK_NAME = f"Autograde-Portal-{CHECK_RELEASE}-macos-arm64"
CHECK_PINS = {
    **PINS,
    base.KIT: base.review.SEMESTER_CHECK_KIT,
    base.RUNNER: "68bb2b72fd2f83041657a2ba9706e5141deadd0113de7be39e8111a4cd053280",
    base.INSPECTOR: "599763e339849da83f14c989170c22ae1c996460aa89fddc33ecdd2994613642",
}
CHECK_INSTALLED = "828fdf9994fda7df52c161eec67dd770482b4965130e3127352b1caf971b0e5a"
CHECK_CHANGED = "afa67d918320fc60ff9364325226e0b00407dc4441987d95e44c961557acc947"
RECOVERY_RELEASE = "R10.40"
RECOVERY_NAME = f"Autograde-Portal-{RECOVERY_RELEASE}-macos-arm64"
RECOVERY_PINS = {
    **PINS,
    base.KIT: base.review.RECEIPT_RECOVERY_KIT,
    base.RUNNER: "71cfcb6e01d85ebbb501965d05302776b3c7d7eaed4ab2fb8893b535aae0aba8",
    base.INSPECTOR: "ec0a3f7c229f7e5766ad69c1b0a230a5093feca04d6ce43137622a4ff01d2404",
}
RECOVERY_INSTALLED = "bc68ceebb1980196d9727263e22be4f73f98f72c3459237c70a7a7dc72e2fafc"
RECOVERY_CHANGED = "db7a13e5ce906d161816188475339d3a8e1703a253909aaf5dc5c773abfe6892"
RESUME_RELEASE = "R10.41"
RESUME_NAME = f"Autograde-Portal-{RESUME_RELEASE}-macos-arm64"
RESUME_PINS = {
    **PINS,
    base.KIT: "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844",
    base.RUNNER: "d6128afaea2e39fd27e3e312fa7871576e8a27e83483f221fac832139a6b3d96",
    base.INSPECTOR: "96b7d4a219f348d84af4b232c44ec7553a88965db1ae73778d4781f6b5513a92",
}
RESUME_INSTALLED = "80f4fd41a7a1c7b53321ec710a117e315866ec38040a8b27940033b34e48064d"
RESUME_CHANGED = "adc062be1b56a0334d292a4f50e72cd3c747fce0393c2573604423824c378a50"
CAFE_RELEASE = "R10.42"
CAFE_NAME = f"Autograde-Portal-{CAFE_RELEASE}-macos-arm64"
CAFE_PINS = {
    **PINS,
    base.KIT: "1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5",
    base.RUNNER: "355900840508c1e595c6e9578390aaf3c2a83589b08670bc29c4e0194acb002b",
    base.INSPECTOR: "6e07fb042fe98d928fbfcfde069c5dacf00647777e7c4dbebd141804a3e8194b",
}
CAFE_INSTALLED = "b6a4c414be970331ee837d13a375ce4ea075cba057afc475da31d06270c79e74"
CAFE_CHANGED = "fea19b20e30bd328347be89d5cc9d9e8c4b87d80275aafdcbbd57ee36f745569"
CAFE_GUIDE = """# R10.42 설치 안내 보충 · 캠퍼스 카페와 제출 비교

## 기존 R10.41 서버에서 갱신할 때

기관 설치본 전용입니다. 개인용 Mac 시연 앱과 파일럿 서버에는 적용하지 마세요.
R10.40을 사용한다면 먼저 R10.41로 갱신하세요. 서버와 학생 포털을 함께 교체합니다.
데이터베이스 형식과 프록시 설정은 그대로 유지합니다.

1. 설치 경로 밖에 푼 R10.42의 도구로 아래 9장의 `upgrade-plan`을 실행합니다.
   `compatibility.reviewed_transition`이 `cafe-review-r10.41-r10.42`인지 확인합니다.
2. 채점이 끝난 뒤 자동 재시작을 멈추고 포털을 중지합니다. `portal_shutdown`이 `clean`인지 확인하세요.
   오류가 있으면 갱신을 멈추고 `logs/portal.log`와 마지막 제출 상태를 확인합니다.
3. 운영 폴더 밖에 새 백업을 만들고 SHA-256을 기록합니다. 갱신 후 교수자 MFA 로그인과 분반,
   실습 일정, 최신 점수와 최고점, 각 점수의 제출 원본을 이전 버전의 기록과 대조합니다.
4. R10.41로 복귀할 때도 정상 종료 후 R10.42 도구로 `rollback-plan`을 확인합니다.
   복귀 직전 새 백업을 만드세요. 기존 카페 초안과 검증 자료는 과제 관리에 남습니다.
   카페 신규 출제와 평가 항목 비교는 사라지고 코드 비교에서 `main.py`를 직접 선택해야 합니다.

## 교수자와 모의 학생으로 확인하기

- **교수자**는 과제 관리 → 새 과제 등록 → 캠퍼스 카페 실습 3회 → 02 초안 만들기를 선택합니다.
  파일 업로드 없이 주문 수량 검증 문제가 만들어집니다. 화면 공유를 멈추고 정답·오답과 테스트를 확인합니다.
  검증 후 학생 미리보기에서 공개 예제를 확인하고 시험 분반에만 공개합니다.
- 학생 안내 옆 실습 설정 열기에서 연습 ZIP 배포와 웹 공식 제출을 모두 허용합니다.
  읽기 전용 화면에서는 실습 상태 확인을 누릅니다. BOM 제거와 줄바꿈 LF 통일 후 UTF-8 기준 32 KiB가 한도입니다.
- **모의 학생**은 과제 목록에서 웹에서 공식 제출을 누릅니다. 준비한 `main.py`를 선택하고
  선택한 파일로 실습을 누릅니다. 기존 작업이 있으면 취소로 보존하거나 작성한 코드를 파일 내용으로 바꾸기를 누릅니다.
  제출 전 확인하기에서 답안을 다시 확인하고 이 코드로 공식 제출을 누릅니다.
  접수 후 같은 접수번호를 자동으로 조회합니다. 조회 요청(GET)만 재시도하며 제출(POST)은 반복하지 않습니다.
  응답이 늦으면 접수번호만 조회를 먼저 사용합니다.
- **웹에서 다시 제출**로 검증용 오답의 `1 <= value < 9`를 `1 <= value <= 9`로 바꾸어 제출합니다.
  점수와 이전 최고점 보기에서 최신 100점과 이전 최고 60점을 확인합니다.
  교수자는 직전 제출과 코드 비교에서 새로 통과 2개와 +40점, 변경된 줄을 대조합니다.
  공용 PC에서는 로그아웃하고 내려받은 파일을 삭제합니다.
- 학생용 과제 ZIP의 고지 문서는 R10.40의 9개에서 R10.41의 14개로 늘었습니다. R10.42에서도 14개를 제공합니다.

## 학기 과제 정산

R10.41의 Nginx 설정을 유지합니다. `source/config/nginx-autograde-portal.conf.example`의
`semester-results` 규칙은 `grades.csv`, `submissions.zip`, `check.html`의 조회 조건과 인증을 유지합니다.
예제 응답 대기 시간은 120초입니다. 같은 점수 기준의 CSV와 ZIP을 내려받아 대조 도구로 확인합니다.
과제당 500건, 학기 전체 2,000건까지 받을 수 있습니다. 실제 학생 자료는 시연에 쓰지 않습니다.

---

"""
RESUME_GUIDE = """# R10.41 설치 안내 보충 · 저장한 파일로 Python 실습 이어가기

## 기존 서버를 갱신할 때

R10.40에서만 직접 갱신할 수 있습니다. R10.39에서는 먼저 R10.40으로 갱신하세요.
R10.41의 `source` 폴더에서 기존 `deployment.json`으로 아래 9장의 `upgrade-plan`을 실행합니다.
명령 결과의 `compatibility.reviewed_transition`이 `resume-practice-r10.40-r10.41`인지 확인합니다.
데이터베이스 형식과 프록시 설정은 그대로 유지합니다. 새 설치나 관리자 생성을 반복하지 마세요.

1. 학생이 답안을 개인 저장소에 저장하고 로그아웃한 뒤 마지막 접수번호와 채점 결과를 확인합니다.
2. 실행 중인 포털을 중지하고 `portal_shutdown`이 `clean`인지 확인합니다.
   오류가 나면 갱신을 멈추고 `logs/portal.log`와 마지막 제출·채점 상태를 확인합니다.
3. 설치 폴더 밖에 새 백업을 만들고 SHA-256과 함께 보관합니다. 서버와 학생 포털을 함께 갱신합니다.
4. R10.40으로 복귀할 때도 R10.41 도구로 `rollback-plan`을 확인합니다. 정상 종료 후 최신 백업을 만듭니다.
   복귀하면 파일을 직접 제출할 수 있지만 선택한 파일로 실습을 시작하는 기능은 제공되지 않습니다.

## 모의 분반에서 확인할 일

- **교수자**는 학생 안내 옆 **실습 설정 열기**에서 **연습 ZIP 배포**와 **웹 공식 제출**을 모두 허용합니다.
  읽기 전용 화면에서는 **실습 상태 확인**을 누릅니다. 시작 코드에서 맨 앞의 BOM을 제거하고 줄바꿈을
  LF로 통일한 뒤 UTF-8 기준 32 KiB를 초과하면 먼저 시작 코드를 줄입니다.
- **모의 학생**은 과제 목록에서 **웹에서 공식 제출** 또는 **웹에서 다시 제출**을 누르고 저장한
  `main.py`를 선택합니다. 미리보기에서 **선택한 파일로 실습**을 누릅니다.
  이 탭에 다른 코드가 있으면 **취소**로 보존하거나 **작성한 코드를 파일 내용으로 바꾸기**로 교체합니다.
  코드를 수정한 뒤 **제출 전 확인하기**를 누르고 과제와 수정한 답안을 다시 확인합니다.
  **이 코드로 공식 제출**을 눌러야 전송됩니다. 공용 PC에서는 로그아웃하고 내려받은 파일을 지웁니다.
- 접수 후 연결이 잠시 끊기면 결과 화면을 열어 두세요. 같은 접수번호의 처리 상태를 자동으로 조회합니다.
  조회 요청(GET)만 재시도하며 답안 제출(POST)은 반복하지 않습니다. **점수와 이전 최고점 보기**로
  결과를 확인합니다. 접수번호가 보이지 않으면 **접수번호만 조회**를 먼저 누릅니다.
- **학생용 과제 ZIP**은 서버에서 새로 내려받습니다. 실행 환경의 고지 문서는 R10.40의 9개에서
  R10.41의 14개로 늘었습니다. 이미 내려받은 파일은 자동으로 바뀌지 않습니다.

## 학기 과제 정산

R10.40의 Nginx 설정을 유지합니다. `source/config/nginx-autograde-portal.conf.example`의
`semester-results` 규칙은 `grades.csv`, `submissions.zip`, `check.html`의 조회 조건과 인증을 유지합니다.
예제의 응답 대기 시간은 120초입니다. 시험 분반에서 같은 줄의 점수 CSV, 제출물 ZIP, 대조 도구를 받아
Chrome에서 두 원본을 대조합니다. 과제당 500건, 학기 전체 2,000건까지 받을 수 있습니다.
실제 학생 자료는 시연에 쓰지 않습니다.

---

"""
RECOVERY_GUIDE = """# R10.40 설치 안내 보충 · Python 실습 설정과 제출 결과 확인

## 기존 서버를 갱신할 때

R10.39에서만 직접 갱신할 수 있습니다. R10.38에서는 먼저 R10.39로 갱신하세요.
R10.40의 `source` 폴더에서 기존 `deployment.json`으로 아래 9장의 `upgrade-plan`을 실행합니다.
명령 결과의 `compatibility.reviewed_transition`이 `receipt-recovery-r10.39-r10.40`인지 확인합니다.
데이터베이스 형식과 프록시 설정은 그대로 유지합니다. 새 설치나 관리자 생성을 반복하지 마세요.

1. 학생이 답안을 저장하고 로그아웃한 뒤 마지막 접수번호와 채점 결과를 확인합니다.
2. 실행 중인 포털을 중지하고 `portal_shutdown`이 `clean`인지 확인합니다.
   오류가 나면 갱신을 멈추고 `logs/portal.log`와 마지막 제출·채점 상태를 확인합니다.
3. 설치 폴더 밖에 새 백업을 만들고 SHA-256과 함께 보관합니다. 서버와 학생 포털을 함께 갱신합니다.
4. R10.39로 복귀할 때도 R10.40 도구로 `rollback-plan`을 확인합니다. 제출과 채점이 끝나면
   정상 종료를 확인하고 최신 백업을 다시 만듭니다. 복귀 후에는 **상태 새로고침**으로 접수 결과를 확인합니다.

## 모의 분반에서 확인할 일

- **교수자**는 학생 안내를 복사하기 전에 **실습 설정 열기**를 누릅니다. 읽기 전용 화면에서는
  **실습 상태 확인**을 누릅니다. 브라우저에서 실습하려면 **연습 ZIP 배포**와 **웹 공식 제출**을 모두 허용합니다.
  시작 코드에서 맨 앞의 BOM을 제거하고 줄바꿈을 LF로 통일한 뒤 UTF-8 기준 32 KiB를 초과하면 경고가 나옵니다.
  이때는 브라우저 실행과 웹 제출 전에 `main.py`를 32 KiB 이하로 줄입니다.
- **모의 학생**은 과제 목록에서 웹 공식 제출을 한 번만 하고 접수번호를 확인합니다. 접수 직후 조회가 잠시
  끊겨도 결과 화면을 열어 두면 해당 과제에서 같은 접수번호의 처리 상태를 자동으로 조회합니다.
  조회 요청(GET)만 재시도하며 답안 제출(POST)은 반복하지 않습니다. 접수 영역에서 이번 제출의 버전과 상태,
  공개된 점수를 확인한 뒤 **점수와 이전 최고점 보기**를 누릅니다. 접수번호를 받지 못했다면
  **접수번호만 조회**로 먼저 확인합니다.

## 학기 과제 정산

R10.39의 Nginx 설정을 유지합니다. `source/config/nginx-autograde-portal.conf.example`의
`semester-results` 규칙은 `grades.csv`, `submissions.zip`, `check.html`의 조회 조건과 인증을 유지합니다.
예제의 응답 대기 시간은 120초입니다. 시험 분반에서 같은 줄의 점수 CSV, 제출물 ZIP, 대조 도구를 받아
Chrome에서 두 원본을 대조합니다. 과제당 500건, 학기 전체 2,000건까지 받을 수 있습니다.
실제 학생 자료는 시연에 쓰지 않습니다.

---

"""
CHECK_GUIDE = """# R10.39 설치 안내 보충 · 학기 과제 정산

기존 R10.38을 갱신할 때는 아래 설치 안내서 9장의 `upgrade-plan`을 실행합니다.
명령 결과의 `compatibility.reviewed_transition`이 `semester-check-r10.38-r10.39`인지 확인합니다.
갱신 전에는 마지막 접수와 채점이 끝났는지 확인하고, 중지 결과의 `portal_shutdown`이 `clean`인 상태에서
새 백업을 만듭니다. 계정과 수업은 그대로 유지합니다.

기존 Nginx 설정은 자동으로 바뀌지 않습니다. 새 설치본의 `source/config/nginx-autograde-portal.conf.example`에서
`semester-results` 다운로드 규칙을 찾아 기존 설정과 비교합니다. 같은 교수자 경로의 `grades.csv`, `submissions.zip`,
`check.html` 요청은 모두 조회 조건과 인증을 유지해 Python 포털로 전달합니다. 예제의 응답 대기 시간은 120초입니다.
기관 도메인, 포트와 인증서 경로를 유지하고 변경한 경우 설정 검사 후 반영합니다.

시험 분반의 과제·평가 → 학기 과제 정산에서 같은 범위의 점수 CSV, 제출물 ZIP, 대조 도구를 받습니다.
Chrome에서 HTML 파일을 열어 두 원본을 대조합니다. 실제 학생 자료는 시연에 쓰지 않습니다.
R10.38로 복귀하면 정산은 한 번에 500건까지이며 대조 도구와 파일별 검증값이 제공되지 않습니다.

---

"""
RUNNER_SOURCE = "web/src/features/student/pythonRunner.ts"
FIXED = ("uv.lock", "release/server-requirements.txt", "web/package.json", "web/package-lock.json",
         reference.LAB, "web/src/app/python-lab/frame/route.ts", RUNNER_SOURCE)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _digest(raw):
    return sha256(raw).hexdigest()


def _material(kit, inventory):
    """Bind the installed inventory to the actual kit before comparing versions."""
    _require(inventory["schema"] == "autograde.installation-review.v1" and inventory["passed"] is True
             and inventory["trial"] is False and inventory["production_approved"] is False
             and inventory["kit_sha256"] == _digest(kit) and inventory["changed_sources"] == [],
             "설치 대조 결과가 해당 설치본과 다릅니다.")
    with tarfile.open(fileobj=io.BytesIO(kit), mode="r:gz") as archive:
        def read(path):
            entry = archive.getmember("Autograde-Institution-Python/" + path)
            _require(entry.isreg() and 0 < entry.size <= 16 << 20, "설치본의 구성 파일을 확인하세요.")
            return archive.extractfile(entry).read()

        receipt = reference._json(read("RELEASE.json"))
        raw = read("source/.autograde-source-manifest.json")
        manifest = reference._json(raw)
        _require(receipt["schema"] == "autograde.python-installation.v1"
                 and receipt["manifest_sha256"] == _digest(raw)
                 and receipt["source_files"] == len(manifest) == inventory["source_count"]
                 and receipt["source_commit"] == inventory["source_commit"]
                 and receipt["production_approved"] is receipt["modified"] is receipt["trial"] is False,
                 "시험 설치본의 원본 기록을 확인하세요.")

        def source(name):
            data = read("source/" + name)
            _require(manifest[name] == _digest(data), "설치 원본과 해시가 다릅니다.")
            return data

        hashes = {name: _digest(source(name)) for name in FIXED}
        _require(hashes[reference.LAB] == reference.LAB_SHA256 and inventory["practice_lab"]["matched"] is True
                 and inventory["practice_lab"]["expected_sha256"] == reference.LAB_SHA256
                 and inventory["practice_lab"]["expected_page_sha256"] == reference.PAGE_SHA256,
                 "Python 연습 환경과 템플릿을 확인하세요.")
        wheel, = (name for name in manifest if name.startswith("release/") and name.endswith(".whl"))
        package = source(wheel)
        _require(receipt["wheel_sha256"] == _digest(package)
                 and receipt["requirements_sha256"] == hashes["release/server-requirements.txt"],
                 "서버 패키지와 의존성 목록을 확인하세요.")

    # The server README is the wheel's long description and may differ.
    # Compare distribution metadata, including dependencies and version, and
    # every installed third-party component, including optional absences.
    with zipfile.ZipFile(io.BytesIO(package)) as server:
        meta, = (name for name in server.namelist() if name.endswith(".dist-info/METADATA"))
        metadata = server.read(meta)
        hashes[meta] = _digest(metadata.split(b"\n\n", 1)[0])
        for name in server.namelist():
            if re.search(r"/(?:licenses/|(?:license|notice|copying)(?:\.|$))", name, re.I):
                hashes[name] = _digest(server.read(name))
    rows = [dict(row) for row in inventory["components"]]
    server, = (row for row in rows if row["first_party"])
    _require(server["name"] == "school-autograde" and server["status"] == "present"
             and server.pop("manifest_sha256") == _digest(metadata), "설치한 서버 명세가 wheel과 다릅니다.")
    return hashes, rows


def _reports(folder, version, pins, installed_pin, changed_pin):
    clean = base.review._report(reference._read, folder / "installed", installed_pin)
    changed = base.review._report(reference._read, folder / "differences", changed_pin)
    restored = base.review._report(reference._read, folder / "restored", installed_pin)
    _require(clean == restored and "components.cdx.json" in clean and "components.cdx.json" not in changed,
             "설치·변경·복원 대조 결과를 확인하세요.")
    inventory, drift = (reference._json(files["inventory.json"]) for files in (clean, changed))
    _require(inventory["release"] == drift["release"] == version
             and inventory["kit_sha256"] == drift["kit_sha256"] == pins[base.KIT]
             and inventory["source_commit"] == drift["source_commit"]
             and inventory["source_count"] == drift["source_count"]
             and drift["production_approved"] is drift["trial"] is drift["passed"] is False
             and drift["changed_sources"], "변경 시험과 설치 버전이 다릅니다.")
    return inventory, {f"{label}/{path}": data for label, group in (("installed", clean), ("differences", changed))
                       for path, data in group.items()}


def _reuse(prior, kit, inventory):
    # Pin before opening the ZIP. Do not carry forward an installer, a clean
    # deployment report, a generated page or unreferenced material.
    with zipfile.ZipFile(io.BytesIO(base._pinned(prior, PRIOR))) as archive:
        def read(name):
            return archive.read(base.NAME + "-review2/" + name)

        report = reference._json(read("review.json"))
        old = reference._json(read("installed/inventory.json"))
        _require(report["release"] == old["release"] == base.RELEASE
                 and report["host"] == "macOS-arm64" and report["image_platform"] == "linux/arm64"
                 and report["public_python"] == "3.12.7" and report["grader_python"] == "3.12.14"
                 and report["kit_sha256"] == old["kit_sha256"] == base.PINS[base.KIT]
                 and report["production_approved"] is report["license_review_complete"] is False
                 and report["origins_review"]["publisher_signed"] is False,
                 "기존 검토본의 대상과 버전을 확인하세요.")
        hashes, rows = _material(kit, inventory)
        _require((hashes, rows) == _material(read(base.KIT), old)
                 and old["practice_lab"] == inventory["practice_lab"], "의존성 또는 실습 환경의 검토를 갱신하세요.")
        grader = read(base.GRADER)
        _require(_digest(grader) == PINS[base.GRADER] == report["grader_sha256"], "검토한 채점기와 다릅니다.")
        notices = {path: read(path) for path in report["files"]}
        # review2 adds upstream comparison records to the original categories.
        references = [*report["components"], *({"supplements": row["upstream"]} for row in report["components"]
                                               if row.get("upstream"))]
        _require(base._notice_index(references, notices) == report["files"], "고지 원문과 대조 기록이 다릅니다.")
        return report, hashes, {base.GRADER: grader, **notices}


def _profile(draft_editor, verified_stop, faculty_studio=False, semester_check=False, receipt_recovery=False,
             resume_practice=False, cafe_review=False):
    variants = (draft_editor, verified_stop, faculty_studio, semester_check, receipt_recovery, resume_practice, cafe_review)
    _require(sum(map(bool, variants)) <= 1, "설치 버전은 하나만 선택하세요.")
    if cafe_review:
        return CAFE_NAME, CAFE_RELEASE, CAFE_PINS, CAFE_INSTALLED, CAFE_CHANGED
    if resume_practice:
        return RESUME_NAME, RESUME_RELEASE, RESUME_PINS, RESUME_INSTALLED, RESUME_CHANGED
    if receipt_recovery:
        return RECOVERY_NAME, RECOVERY_RELEASE, RECOVERY_PINS, RECOVERY_INSTALLED, RECOVERY_CHANGED
    if semester_check:
        return CHECK_NAME, CHECK_RELEASE, CHECK_PINS, CHECK_INSTALLED, CHECK_CHANGED
    if faculty_studio:
        return STUDIO_NAME, STUDIO_RELEASE, STUDIO_PINS, STUDIO_INSTALLED, STUDIO_CHANGED
    if verified_stop:
        return STOP_NAME, STOP_RELEASE, STOP_PINS, STOP_INSTALLED, STOP_CHANGED
    if draft_editor:
        return DRAFT_NAME, DRAFT_RELEASE, DRAFT_PINS, DRAFT_INSTALLED, DRAFT_CHANGED
    return NAME, RELEASE, PINS, INSTALLED, CHANGED


def assemble(*, release: Path, reports: Path, prior: Path, station: Path, draft_editor=False, verified_stop=False,
             faculty_studio=False, semester_check=False, receipt_recovery=False, resume_practice=False, cafe_review=False):
    _, version, pins, installed, changed = _profile(
        draft_editor, verified_stop, faculty_studio, semester_check, receipt_recovery, resume_practice, cafe_review)
    files = {name: base._pinned(station if name == STATION else release / name, pins[name], 16 << 20)
             for name in (base.KIT, base.INSPECTOR, base.RUNNER, STATION)}
    inventory, evidence = _reports(reports, version, pins, installed, changed)
    report, hashes, materials = _reuse(prior, files[base.KIT], inventory)
    with zipfile.ZipFile(io.BytesIO(files[STATION])) as tool:
        source = tool.read("station_runner.py").splitlines()[0]
        _require(source == f"SOURCE_SHA256 = '{hashes[RUNNER_SOURCE]}'".encode()
                 and STUDENT_SAMPLE.encode() in tool.read("portal_station_browser.py"),
                 "학생 PC 점검기의 실행 코드와 학생용 연습 파일을 확인하세요.")
    files.update(materials)
    files.update(evidence)
    docs, _ = base._documents(files)
    if cafe_review:
        docs["INSTALL.md"] = CAFE_GUIDE.encode() + docs["INSTALL.md"]
    elif resume_practice:
        docs["INSTALL.md"] = RESUME_GUIDE.encode() + docs["INSTALL.md"]
    elif receipt_recovery:
        docs["INSTALL.md"] = RECOVERY_GUIDE.encode() + docs["INSTALL.md"]
    elif semester_check:
        docs["INSTALL.md"] = CHECK_GUIDE.encode() + docs["INSTALL.md"]
    files.update(docs)
    report.update(release=version, source_count=inventory["source_count"], source_commit=inventory["source_commit"],
                  kit_sha256=pins[base.KIT], runner_sha256=pins[base.RUNNER], inspector_sha256=pins[base.INSPECTOR],
                  station_sha256=pins[STATION], station_compatibility=base.RELEASE,
                  student_sample_sha256=STUDENT_SAMPLE,
                  evaluation_only=True, publisher_signed=False, production_approved=False,
                  license_review_complete=False, installed_report_sha256=installed, drift_report_sha256=changed,
                  reused_material=dict(source_release=base.RELEASE, review2_sha256=PRIOR, matched_sha256=hashes))
    report["limits"].append("R10.34 검토본과 같은 의존성·학생 실행 환경·격리 채점기의 고지 자료를 사용했습니다. "
                            "학생 PC 점검기는 별도 도구이며 선택 설치하는 Chrome과 Playwright는 제공하지 않습니다.")
    files["review.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files["START.html"] = base.portal_handoff_page.render(report)
    files["SHA256SUMS"] = "".join(f"{_digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    return files


def build(output: Path, *, draft_editor=False, verified_stop=False, faculty_studio=False, semester_check=False,
          receipt_recovery=False, resume_practice=False, cafe_review=False, **inputs):
    name, *_ = _profile(draft_editor, verified_stop, faculty_studio, semester_check, receipt_recovery, resume_practice, cafe_review)
    _require(output.name == name + ".zip" and not os.path.lexists(output), "새 기관용 ZIP 경로를 지정하세요.")
    files = assemble(draft_editor=draft_editor, verified_stop=verified_stop, faculty_studio=faculty_studio,
                     semester_check=semester_check, receipt_recovery=receipt_recovery, resume_practice=resume_practice,
                     cafe_review=cafe_review, **inputs)
    content = base.review._archive(dict(sorted(files.items())), name + "/")
    base.review._publish(output.absolute(), content)
    return dict(sha256=_digest(content), bytes=len(content), files=len(files), evaluation_only=True,
                license_review_complete=False, production_approved=False, publisher_signed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="버전별 기관 설치·검토용 ZIP을 만듭니다.", allow_abbrev=False)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--draft-editor", action="store_true", help="작업본 저장과 복원을 지원하는 R10.36 설치본")
    variants.add_argument("--verified-stop", action="store_true", help="포털 종료 결과를 확인하는 R10.37 설치본")
    variants.add_argument("--faculty-studio", action="store_true", help="교수자 모의 채점 편집기를 제공하는 R10.38 설치본")
    variants.add_argument("--semester-check", action="store_true", help="정산 원본 대조를 지원하는 R10.39 설치본")
    variants.add_argument("--receipt-recovery", action="store_true", help="웹 제출 결과를 자동으로 조회하는 R10.40 설치본")
    variants.add_argument("--cafe-review", action="store_true", help="카페 과제 출제와 제출별 항목 비교를 지원하는 R10.42 설치본")
    variants.add_argument("--resume-practice", action="store_true", help="저장한 답안으로 실습을 이어가는 R10.41 설치본")
    for key in ("release", "reports", "prior", "station", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError) as exc:
        parser.error(str(exc))
