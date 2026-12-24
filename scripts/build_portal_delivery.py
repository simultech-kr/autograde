"""Make a three-audience Python evaluation desk. No signing keys enter this tool."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import build_delivery_signature as verifier
    import instructor_release_handoff as shared
    from installation_review.kit import _read
finally:
    sys.path.pop(0)

RELEASE = "R10.34"
_R1033_PINS = {
    "student": ("Autograde-Python-Lab.zip", 6854085,
                "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f"),
    "instructor": ("Autograde-Python-Demo-R10.33.zip", 16800957,
                   "c02f9d59dcb68a15afba059cf7744bbe533bd3a6bfbe8e46d805e3645519f8f7"),
    "institution": ("Autograde-Portal-R10.33-macos-arm64-review2.zip", 55525494,
                    "f60d1a6161c002c2540d9659d60fe25e6734ff992c447e1a8ef97f2fd661a5c6"),
}
_R1033_PREVIEW = {
    "START-HERE.html", "Autograde-Python-Teaching.html", "web-class.html", "student/" + _R1033_PINS["student"][0],
    *("samples/" + name for name in (
        "editor-100.png", "editor-60.png", "grades-100.csv", "grades-60.csv", "hint.png", "improved.png",
        "instructor.png", "renewal-warning.png", "review.png", "submissions-100.zip", "submissions-60.zip")),
}
PINS = {
    "student": _R1033_PINS["student"],
    "instructor": ("Autograde-Python-Demo-R10.34.zip", 16911553,
                   "08cf6f2331e18160a0e202e2432d21f1fabddec94636feaf82467d7e3855f3ee"),
    "institution": ("Autograde-Portal-R10.34-macos-arm64-review2.zip", 55538629,
                    "2a56676a238df96505762f6fdf919475efd95ea2321e2c144932b2dc000ca2b1"),
}
PREVIEW = _R1033_PREVIEW | {
    "samples/browser-setup.png", "samples/browser-ready.png",
    "samples/score-start.png", "samples/receipt-recovery.png",
}
# Select one complete reviewed release before reading either ZIP. Never
# authorize a combination merely because both files are individually known.
# This faculty-only revision uses the exact same R10.34 installation.
_FACULTY_PINS = {
    "student": ("Autograde-Python-Lab.zip", 6854339,
                "87acc332015485c058c44e7fa26310ff2551fcace6f25d2947973454598f6f6c"),
    "instructor": ("Autograde-Python-Demo-R10.34.1.zip", 16945610,
                   "8accf06f73a36c6d90c73853dac7b468952d27ba4d17e046f0c96b20da07f7b9"),
    "institution": PINS["institution"],
}
_CLASSROOM_PINS = {
    "student": _FACULTY_PINS["student"],
    "instructor": ("Autograde-Python-Demo-R10.35.zip", 17404991,
                   "451bb09ac1a1c9f5d6659ef15d9ae24de70651f473ecc2a56c27cba2f86979c6"),
    "institution": ("Autograde-Portal-R10.35-macos-arm64.zip", 55605006,
                    "d5e3c6c3349a628a2d0da3c7b8c94bf3b9fdb946d3ed1fce5bcdf675bd5a2724"),
}
RELEASES = {"R10.33": _R1033_PINS, RELEASE: PINS, "R10.34.1": _FACULTY_PINS, "R10.35": _CLASSROOM_PINS}
RELEASES["R10.35.1"] = {
    **_CLASSROOM_PINS,
    "instructor": ("Autograde-Python-Demo-R10.35.1.zip", 24245952,
                   "23d8ac080f9b92a7eba993a3bcf659dd83011de5b1c320d84f68fa8bf134e0f4"),
}
# Bind the recipient manifest to one server architecture. Never infer it from
# the machine preparing the desk (which may be a Mac for all deliveries).
UBUNTU = "R10.35.1-ubuntu-arm64"
UBUNTU_AMD64 = "R10.35.1-ubuntu-amd64"
RELEASES[UBUNTU] = {
    **RELEASES["R10.35.1"],
    "institution": ("Autograde-Portal-R10.35-ubuntu-arm64.zip", 55472962,
                    "88d58e755c3f3a151bd7efa63723806e74e2a624b2d5c263bf7f7aa5250cee97"),
}
RELEASES[UBUNTU_AMD64] = {
    **RELEASES["R10.35.1"],
    "institution": ("Autograde-Portal-R10.35-ubuntu-amd64.zip", 55947300,
                    "3f067c5bf608667d64594e30abdd111eaa0c4ce4f67f5f304c7ed34aa01baeb4"),
}
PREVIEWS = {"R10.33": _R1033_PREVIEW, RELEASE: PREVIEW, "R10.34.1": PREVIEW | {"MAKE-LESSON.html"},
            "R10.35": PREVIEW | {"MAKE-LESSON.html", "PORTAL-TOUR.html"}}
PREVIEWS["R10.35.1"] = PREVIEWS["R10.35"].copy()
PREVIEWS[UBUNTU] = PREVIEWS["R10.35.1"].copy()
PREVIEWS[UBUNTU_AMD64] = PREVIEWS["R10.35.1"].copy()

# Values reported by uname -m on the target server, independent of the
# browser or machine preparing the handoff.
_UBUNTU_HOSTS = {
    UBUNTU: ("aarch64", "Ubuntu 24.04 LTS ARM64"),
    UBUNTU_AMD64: ("x86_64", "Ubuntu 24.04 LTS x86-64 (amd64)"),
}
_MAC_HOST = ("arm64", "Apple Silicon Mac")
DRAFT_RELEASE = "R10.35.2"


def register_draft_release(size, digest):
    """Bind one reviewed draft editor ZIP to the three unchanged R10.35 servers."""
    if type(size) is not int or size <= 0 or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("검토한 교수자 시연 ZIP의 바이트 수와 SHA-256을 확인하세요.")
    bases = {DRAFT_RELEASE: "R10.35.1", DRAFT_RELEASE + "-ubuntu-arm64": UBUNTU,
             DRAFT_RELEASE + "-ubuntu-amd64": UBUNTU_AMD64}
    if any(name in RELEASES or name in PREVIEWS or name in _UBUNTU_HOSTS for name in bases):
        raise ValueError("이미 등록된 교수자 시연 자료입니다.")
    instructor = (f"Autograde-Python-Demo-{DRAFT_RELEASE}.zip", size, digest)
    for name, base in bases.items():
        RELEASES[name] = {**RELEASES[base], "instructor": instructor}
        PREVIEWS[name] = PREVIEWS[base].copy()
        if base in _UBUNTU_HOSTS:
            _UBUNTU_HOSTS[name] = _UBUNTU_HOSTS[base]


register_draft_release(24250482, "8c0380525cfa903f8c857fa2224e2adf8f938910ada46971b7d7a94d0574c3be")


# Server and faculty releases can advance independently. Add a pairing only
# after the exact server ZIP has passed the installation and export rehearsal.
# Never take pins, alternative names or an architecture from an input ZIP.
STUDIO_RELEASE = "R10.38"
STUDIO_TEACHER = ("Autograde-Python-Demo-R10.38.zip", 24279520,
                  "72394c110ef5e713f8e5767e4f61ec6d9d5345df6cc5c7cbc334f2fa877493c3")
CHECK_RELEASE = "R10.39"
CHECK_TEACHER = ("Autograde-Python-Demo-R10.39.zip", 24308688,
                 "cfac0edd9413429810f3d3dfd549b0d0fc2d585ccd3ecc9890c4aa726f70f5a8")
RECOVERY_RELEASE = "R10.40"
RESUME_RELEASE = "R10.41"
CAFE_RELEASE = "R10.42"
_CLASSROOM_SERVERS = (RECOVERY_RELEASE, RESUME_RELEASE, CAFE_RELEASE)
CLASSROOM_TEACHER = ("Autograde-Python-Classroom-R10.39.zip", 31253478,
                     "9c177936e7fc5d64655f83772a120d34f992fb7260aba5877c2ff31eb3a7ac2b")
CHECK_FILES = {"Autograde-Semester-Check.html", *(
    f"samples/semester-{policy}.{ext}" for policy in ("latest", "best") for ext in ("csv", "zip")
)}
_SERVER_SERIES = {"R10.36": DRAFT_RELEASE, "R10.37": DRAFT_RELEASE, STUDIO_RELEASE: STUDIO_RELEASE,
                  CHECK_RELEASE: CHECK_RELEASE, **dict.fromkeys(_CLASSROOM_SERVERS, CHECK_RELEASE)}
_SERVER_TARGETS = {"macos-arm64": _MAC_HOST, "ubuntu-arm64": _UBUNTU_HOSTS[UBUNTU],
                   "ubuntu-amd64": _UBUNTU_HOSTS[UBUNTU_AMD64]}


def register_server_release(version, target, size, digest):
    """Register just the inspected platform, without authorizing another CPU."""
    if (not isinstance(version, str) or version not in _SERVER_SERIES
            or not isinstance(target, str) or target not in _SERVER_TARGETS
            or (version != "R10.36" and target != "macos-arm64")
            or type(size) is not int or not 0 < size <= 64 << 20
            or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("검토한 서버의 버전, 운영체제, 바이트 수와 SHA-256을 확인하세요.")
    release = version if target == "macos-arm64" else f"{version}-{target}"
    if (release in RELEASES or release in PREVIEWS or release in _UBUNTU_HOSTS or
            any(digest == pin for group in RELEASES.values() for _, _, pin in group.values())):
        raise ValueError("이미 등록된 배포 자료입니다.")
    institution = (f"Autograde-Portal-{version}-{target}.zip", size, digest)
    # The student ZIP stays fixed. Classroom servers add the seat check to
    # the R10.39 teaching package; the older Demo ZIP omits that exercise.
    faculty = (CLASSROOM_TEACHER if version in _CLASSROOM_SERVERS else
               {STUDIO_RELEASE: STUDIO_TEACHER, CHECK_RELEASE: CHECK_TEACHER}.get(
                   version, RELEASES[DRAFT_RELEASE]["instructor"]))
    if digest == faculty[2]:
        raise ValueError("이미 등록된 배포 자료입니다.")
    RELEASES[release] = {"student": RELEASES[DRAFT_RELEASE]["student"],
                         "instructor": faculty, "institution": institution}
    PREVIEWS[release] = PREVIEWS[DRAFT_RELEASE].copy()
    if version == CHECK_RELEASE or version in _CLASSROOM_SERVERS:
        PREVIEWS[release].update(CHECK_FILES)
    if version in _CLASSROOM_SERVERS:
        PREVIEWS[release].add("Autograde-Field-R10.39.html")
    if target.startswith("ubuntu-"):
        _UBUNTU_HOSTS[release] = _SERVER_TARGETS[target]


register_server_release("R10.36", "macos-arm64", 55622454,
                        "26ad51f63166033f528e85d9fdd67fd73e034d7c643d180ce613712cd9f09a93")
register_server_release("R10.37", "macos-arm64", 55626099,
                        "a36cb40ecdc00e94e12ddfccded050246967c030ffbe72d4b2ef513befb6d3c6")
register_server_release("R10.38", "macos-arm64", 55668136,
                        "6dd5b2baeeb0869e8f1a08fd92bb9f364eae15aed3a96ac1f463a29944402865")
register_server_release("R10.39", "macos-arm64", 55709145,
                        "493c71f4ae28c233687c18715b4860ad05f700fa406da56e7a4a31482ed79115")
register_server_release("R10.40", "macos-arm64", 55716165,
                        "cc8a24714da62797b63717b81bf4894a5a5e6de8d1b72a2adc7ff4001540e39c")
register_server_release("R10.41", "macos-arm64", 55721930,
                        "4d2a8add9272d49600da90908850fa94e1b7e0d648c6de60b2267d7fe0309186")
register_server_release("R10.42", "macos-arm64", 55747146,
                        "7f7834007511166d65908e2055dd70ae8773f278aae8e4b8035374b07a69ad0c")


def _paired_release(instructor, institution, server_uname=None):
    for release, pins in RELEASES.items():
        if (instructor.name, institution.name) != (pins["instructor"][0], pins["institution"][0]):
            continue
        expected, host = _UBUNTU_HOSTS.get(release, _MAC_HOST)
        if server_uname is not None and server_uname != expected:
            raise ValueError(f"이 설치 ZIP은 {host}용입니다. 설치 서버에서 uname -m 출력이 "
                             f"{expected}인지 확인하고 해당 서버용 자료실을 선택하세요.")
        return release
    for server in _CLASSROOM_SERVERS:
        if server in RELEASES and institution.name == RELEASES[server]["institution"][0]:
            raise ValueError(f"서버 {server}와 함께 사용할 {CLASSROOM_TEACHER[0]}을 선택하세요.")
    raise ValueError("같은 버전의 교수자 시연 ZIP과 기관 설치 ZIP을 원래 이름으로 선택하세요.")


TOUR_SHA256 = "b5cfb3925f3bba1a5d5f2023382afac9655a2b294c79a0789dd621e9e2b26e1a"


def _faculty_zip(prior, tour):
    """Keep the reviewed student sample, lesson editor and offline exercises byte-identical."""
    _entry("instructor", prior, "R10.34.1")
    if sha256(tour).hexdigest() != TOUR_SHA256:
        raise ValueError("검토한 교수자용 수업 안내를 선택하세요.")
    with zipfile.ZipFile(io.BytesIO(prior)) as old:
        files = {name: old.read(name) for name in old.namelist()}
    page = files["START-HERE.html"].decode()
    anchor = '<div class="muted">Chrome에서 오프라인으로 연습하세요.'
    if page.count(anchor) != 1:
        raise ValueError("교수자 시작 화면이 변경되었습니다.")
    link = '<p><a href="PORTAL-TOUR.html">포털 수업 3분 둘러보기</a></p>'
    files["START-HERE.html"] = page.replace(anchor, link + anchor).encode()
    files["PORTAL-TOUR.html"] = tour
    return _pack_preview(files)


def _pack_preview(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as package:
        for name, data in sorted(files.items()):
            item = zipfile.ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            package.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def faculty(prior, tour, output):
    result = _faculty_zip(_read(prior.absolute(), _FACULTY_PINS["instructor"][1]),
                          _read(tour.absolute(), 2 << 20))
    entry = _entry("instructor", result, "R10.35")
    if output.name != entry["name"] or output.parent.resolve(strict=True) != output.absolute().parent:
        raise ValueError("새 교수자 ZIP 경로와 파일명을 확인하세요.")
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(result)
    return entry


def _entry(role, data, release=RELEASE):
    return _pinned_entry(role, data, release, RELEASES[release][role])


def _pinned_entry(role, data, release, expected):
    name, size, pin = expected
    if len(data) != size or sha256(data).hexdigest() != pin:
        raise ValueError(f"검토한 파일의 크기 또는 내용과 다릅니다. {name}")
    item = dict(name=name, size=size, sha256=pin, audience=role, release=release)
    if size > 32 << 20:
        step = verifier.CLI["_CHUNK"]
        item["chunks"] = [sha256(data[i:i+step]).hexdigest() for i in range(0, size, step)]
    return item


_SHUTDOWN_CARD = """<section id="upgrade" aria-labelledby="upgrade-heading">
<h2 id="upgrade-heading">전산 담당자 · R10.36에서 갱신하기 전 확인</h2>
<p>기존 R10.36은 종료 확인 응답이 없습니다. 제출과 채점이 끝나면 서비스를 중지하고
<b>status</b>와 마지막 접수 번호·점수를 확인한 뒤 백업하세요. 설치 ZIP의 <b>START.html</b>에서 갱신 절차를 확인하세요.</p>
<p>갱신 후에는 실행 중인 R10.37을 중지할 때 <b>portal_shutdown</b> 값이 <b>clean</b>이면
포털 프로세스가 정상 종료된 것입니다. 이미 중지된 상태에서는 새 결과가 없습니다.</p>
<details><summary>종료 확인에 실패한 경우</summary>
<p>갱신을 멈추고 <b>status</b>와 <b>logs/portal.log</b>의 마지막 <b>portal_stopped</b> 기록을 확인하세요.
시간 초과나 비정상 종료가 발생했다면 마지막 제출과 채점 결과를 다시 대조하세요.</p>
</details></section>"""


_STUDIO_CARD = """<div class="grid">
<section id="studio" aria-labelledby="studio-heading">
<div class="steps"><h2 id="studio-heading">포털에서 모의 채점 편집기 받기</h2></div>
<p>교수자 포털의 <b>과제 관리 → 새 과제 등록 → 오프라인에서 Python 과제 만들기</b>를 엽니다.
화면 공유를 멈추고 교수자 전용 기기에 저장할 것을 확인하세요.</p>
<ul>
<li><b>모의 채점 편집기 받기</b>로 받은 MAKE-LESSON.html을 Chrome에서 여세요.
<b>모의 채점 열기 → 세 코드 실행</b>으로 정답·오답·시작 코드를 확인합니다.</li>
<li><b>Python 과제 편집기 받기</b>는 코드 실행 없이 문제와 테스트를 편집하는 경량판입니다.</li>
</ul>
<p>두 편집기 모두 정답이 있습니다. 학생에게는 공개 범위를 검토한 뒤 모의 채점 편집기의
<b>학생용 연습 ZIP 받기</b>로 만든 파일만 보내세요.</p>
<details><summary>내 문제를 포털에 등록하려면</summary>
<p>학생용 미리보기를 확인한 뒤 <b>교수자용 ZIP 받기</b>로 저장합니다. 포털의 <b>교수자용 ZIP 가져오기</b>에서
비공개 초안으로 가져오세요. 공개 전 서버에서 정답과 오답을 다시 검증하세요.</p>
</details></section>
<section id="upgrade" aria-labelledby="upgrade-heading">
<div class="steps"><h2 id="upgrade-heading">전산 담당자 · R10.37에서 R10.38로 갱신</h2></div>
<p>마지막 제출과 채점이 끝나면 실행 중인 R10.37을 중지하세요.
<b>portal_shutdown</b> 값이 <b>clean</b>인지 확인하고 백업하세요.
이미 중지된 상태에서는 새 종료 결과가 없습니다.</p>
<p>설치 ZIP의 <b>START.html</b>에서 갱신 절차를 따르세요. 갱신 후 교수자 계정으로 두 편집기를 받고
공개 예제를 실행하세요.</p>
<details><summary>종료 확인에 실패한 경우</summary>
<p>갱신을 멈추고 <b>status</b>와 <b>logs/portal.log</b>의 마지막 <b>portal_stopped</b> 기록을 확인하세요.
마지막 접수 번호와 점수를 대조한 뒤 대기 중인 채점이 있는지 확인하세요.</p>
</details></section>
</div>"""


_CHECK_CARD = (_STUDIO_CARD.replace("R10.38", "R10.39").replace("R10.37", "R10.38")
               .replace('<section id="upgrade" ', """<section id="semester" aria-labelledby="semester-heading">
<div class="steps"><h2 id="semester-heading">성적표와 제출물 대조하기</h2></div>
<p>교수자 시연 ZIP의 <b>START-HERE.html</b>에서 정산 파일 대조하기를 선택하세요.
같은 학생의 최신 제출 60점과 공개 최고점 100점이 각각 어떤 답안과 연결되는지 확인합니다.</p>
<p>실제 분반에서는 <b>과제·평가 → 학기 과제 정산</b>을 엽니다.
같은 줄의 점수 CSV, 제출물 ZIP, 대조 도구를 내려받고 개인 PC에서 원본을 대조하세요.</p>
</section>
<section id="upgrade" """)
               .replace("공개 예제를 실행하세요.", "공개 예제를 실행하세요. 기존 Nginx의 check.html 다운로드 규칙과 응답 제한 시간을 검토하세요."))


_RECOVERY_CARD = _CHECK_CARD.partition('<section id="upgrade"')[0] + """<section id="receipt-recovery" aria-labelledby="receipt-heading">
<div class="steps"><h2 id="receipt-heading">수업을 시작하기 전에</h2></div>
<p>교수자 실습 ZIP의 <b>이 PC에서 Python 점검</b>으로 시작하세요. 포함된 60명 동시 제출 기록은
R10.39 모의 시험 결과입니다. R10.40의 동작은 시험 분반에서 확인하세요.</p>
<p>학생 수령 안내 옆 <b>실습 설정 열기</b>에서 연습 ZIP 배포와 웹 공식 제출을 확인하세요.
브라우저 실행과 웹 제출은 UTF-8 기준 32 KiB 이하의 코드를 지원합니다.</p>
<p>답안 전송 후 접수번호가 보이면 조회가 지연돼도 다시 제출하지 마세요. 결과가 공개되면
<b>점수와 이전 최고점 보기</b>로 두 점수를 비교하세요.</p>
</section>
<section id="upgrade" aria-labelledby="upgrade-heading">
<div class="steps"><h2 id="upgrade-heading">전산 담당자 · R10.39에서 R10.40으로 갱신</h2></div>
<p>접수와 채점이 끝난 후 중지하세요. <b>portal_shutdown</b> 값이 <b>clean</b>이면 백업한 뒤
설치 ZIP의 START.html을 따르세요. 종료 확인에 실패하면 갱신을 멈추고 logs/portal.log를 확인하세요.</p>
<p>현재 설치본과 Nginx 설정을 유지한 채 시험 분반에서 점수 CSV, 제출물 ZIP, check.html을 대조하세요.</p>
</section></div>"""


_RESUME_CARD = _RECOVERY_CARD.replace("R10.40의 동작", "R10.41의 동작").replace(
    "R10.39에서 R10.40으로 갱신", "R10.40에서 R10.41로 갱신"
).replace('<section id="upgrade"', """<section id="resume-practice" aria-labelledby="resume-heading">
<div class="steps"><h2 id="resume-heading">저장한 Python 코드로 실습 이어가기</h2></div>
<p>연습과 웹 제출을 허용한 과제에서 <b>웹에서 공식 제출</b> 또는 <b>웹에서 다시 제출</b>을 누르세요.
학생이 저장한 main.py를 선택한 뒤 미리보기에서 <b>선택한 파일로 실습</b>을 누르세요.
기존 작성본이 다르면 교체 전에 필요한 코드를 먼저 저장하세요.</p>
<p>예제를 실행하고 <b>제출 전 확인하기</b>로 코드를 확인하세요. 본인 작성 확인과 공식 제출이 필요합니다.
이 서버에서 새로 받은 과제 연습 ZIP에는 실행 환경 고지 14건이 포함됩니다.</p>
</section>
<section id="upgrade" """.rstrip())


# Keep the original offline exercises and their capacity evidence labelled
# R10.39. The cafe lessons and the comparison view live on the new server.
_CAFE_CARD = """<div class="grid">
<section id="campus-cafe" aria-labelledby="cafe-heading">
<div class="steps"><h2 id="cafe-heading">캠퍼스 카페 실습 3회</h2></div>
<p>R10.42 교수자 포털의 <b>과제 관리 → 새 과제 등록 → 캠퍼스 카페 실습 3회</b>에서
주문별 결제 금액, 주문 수량 검증, 영수증과 적립금 중 하나를 고르세요. ZIP 업로드 없이 시작할 수 있습니다.</p>
<p><b>02 초안 만들기</b>를 누르면 주문 수량 검증 문제가 비공개 초안으로 열립니다.
일정과 배점을 확인하고 <b>현재 저장 버전 검증 시작</b>을 누르세요.
검증 후 미리보기를 확인하고 시험 분반에만 <b>학생에게 과제 공개</b>를 누르세요.</p>
<details><summary>재제출 전후 점수와 코드 비교</summary>
<p>모의 학생이 같은 과제에 두 번 제출한 뒤 교수자 화면에서 해당 학생의
<b>제출 이력·코드 비교 → 직전 제출과 코드 비교</b>를 여세요.
점수 증감과 코드 변경을 확인하세요. 두 제출의 공개 평가 항목이 일치하면 <b>평가 항목 변화</b>도 볼 수 있습니다.</p>
</details></section>
<section id="upgrade" aria-labelledby="upgrade-heading">
<div class="steps"><h2 id="upgrade-heading">전산 담당자 · R10.41에서 R10.42로 갱신</h2></div>
<p>Apple Silicon Mac용 기관 설치본에서 진행하세요. 제출과 채점이 모두 끝나면 서비스를 중지하고
<b>portal_shutdown</b> 값이 <b>clean</b>인지 확인하세요. 종료 확인에 실패하면 갱신을 멈추고
logs/portal.log와 마지막 접수번호를 확인하세요.</p>
<p>백업을 만든 뒤 SHA-256을 별도로 기록하세요. 새 설치 ZIP의 <b>START.html</b>에서
갱신 절차를 따르세요. 기존 Nginx 설정을 유지하고 시험 분반의 점수 CSV와 제출물 ZIP을
학기 과제 정산에서 받은 대조 도구(check.html)로 확인하세요.</p>
<details><summary>R10.41로 돌아가야 할 때</summary>
<p>현재 수업을 다시 백업하고 복귀 절차를 따르세요.
기존 카페 초안과 제출 기록은 유지됩니다. R10.41에서는 카페 예제 버튼과 평가 항목 변화가 표시되지 않습니다.</p>
</details></section>
</div>
""" + _RESUME_CARD.partition('<section id="upgrade"')[0].replace(
    "R10.41의 동작", "R10.42의 동작"
).replace("교수자 시연 ZIP", "교수자 실습 ZIP").replace(
    "화면 공유를 멈추고", "두 편집기에서 작업본을 암호화해 저장하고 다시 열 수 있습니다. 화면 공유를 멈추고"
) + "</div>"


def _screen(manifest, release=RELEASE):
    template = Path(__file__).with_name("portal_delivery.html").read_text(encoding="utf-8")
    version = release.partition("-ubuntu-")[0]
    if version in _SERVER_SERIES:
        faculty = _SERVER_SERIES[version]
        # The signed manifest's release identifies the entire handoff. Show
        # recipients their actual artifact version next to the download.
        label = 'get("release").textContent = selected.release;'
        if template.count(label) != 1 or template.count("</h1>") != 1:
            raise ValueError("자료실의 버전 표시 위치를 확인하세요.")
        intro = ('<a href="#campus-cafe">서버에서 카페 실습 출제하기</a> · <a href="#upgrade">갱신 안내</a>'
                 if version == CAFE_RELEASE else
                 '서버에서 받은 편집기와 시연용 편집기 모두 작업본을 암호화해 저장하고 다시 열 수 있습니다.')
        template = template.replace("</h1>", (
            f'</h1>\n<p class="lead" id="editions"><b>서버 {version} · 교수자 시연 {faculty}</b><br>'
            f'{intro}</p>'
        )).replace(label, (
            f'get("release").textContent = audience === "instructor" ? "교수자 {faculty}" : '
            f'audience === "institution" ? "서버 {version}" : "공개 연습용";'
        ))
    if version in _CLASSROOM_SERVERS:
        template = template.replace("교수자 시연", "교수자 실습")
    card = {"R10.37": _SHUTDOWN_CARD, STUDIO_RELEASE: _STUDIO_CARD, CHECK_RELEASE: _CHECK_CARD,
            RECOVERY_RELEASE: _RECOVERY_CARD, RESUME_RELEASE: _RESUME_CARD, CAFE_RELEASE: _CAFE_CARD}.get(version)
    if card:
        if template.count("</main>") != 1:
            raise ValueError("자료실의 갱신 안내 위치를 확인하세요.")
        template = template.replace("</main>", card + "\n</main>")
    cpu, platform = _UBUNTU_HOSTS.get(release, _MAC_HOST)
    host = f"{platform} 시험 서버용입니다."
    if cpu == "x86_64":
        warning = (f"설치할 서버에서 uname -m을 실행해 {cpu}인지 확인하세요. "
                   "aarch64이면 Ubuntu ARM64용 자료실을 이용하세요. 이 파일은 전산 담당자에게만 전달하세요.")
        grader = "amd64"
    else:
        if cpu == "aarch64":
            host += " x86-64 서버에서는 사용할 수 없습니다."
        warning = "기관의 전산 담당자에게만 전달하세요. 실제 수업에 사용하기 전에 별도 시험 환경에서 검증이 필요합니다."
        grader = "ARM64"
    page = (template.replace("{{HOST}}", host).replace("{{GRADER}}", grader)
            .replace("{{IT_WARNING}}", warning).replace("{{MANIFEST}}", manifest.decode("ascii").strip()))
    for tag, token in (("style", "{{CSS_HASH}}"), ("script", "{{JS_HASH}}")):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        if page.count(token) != 1:
            raise ValueError("배포 화면 정책을 확인하세요.")
        page = page.replace(token, "sha256-" + b64encode(sha256(body.encode()).digest()).decode())
    if "{{" in page:
        raise ValueError("배포 화면 구성을 확인하세요.")
    return page.encode()


def _receiving(raw, release):
    if release in _UBUNTU_HOSTS:
        cpu, platform = _UBUNTU_HOSTS[release]
        advice = f"{platform}용 {RELEASES[release]['institution'][0]}을 선택하세요."
        if cpu == "x86_64":
            advice += (f" 설치할 서버에서 uname -m 출력이 {cpu}인지 확인하세요. "
                       "aarch64이면 Ubuntu ARM64용 ZIP을 요청하세요. "
                       "출처와 서명을 확인한 뒤 압축을 풀고 설치 서버에서 python3 -ISB check-ubuntu.py를 실행하세요.")
        else:
            advice += " x86-64용은 지원하지 않습니다."
    elif release in ("R10.35", "R10.35.1", DRAFT_RELEASE) or release in _SERVER_SERIES:
        advice = f"Apple Silicon Mac용 {RELEASES[release]['institution'][0]}을 선택하세요."
    else:
        advice = "Apple Silicon Mac의 포털 설치 검토본 review2.zip을 선택하세요."
    teacher = "교수자 시연 ZIP에는 정답과 비공개 채점 자료가 있습니다. 학생과 공유하지 마세요."
    version = release.partition("-ubuntu-")[0]
    if version in _SERVER_SERIES:
        teacher = f"서버 {version} 자료실에서 {RELEASES[release]['instructor'][0]}을 선택하세요. " + teacher
    page = shared._page(raw, release=release, portal=True,
                        student="공개 예제만 담긴 Autograde-Python-Lab.zip을 선택하세요.",
                        instructor=teacher,
                        institution=advice)
    return {"verification/delivery.json": raw,
            "verification/VERIFY.html": page,
            "verification/Autograde-Verify.pyz": verifier._terminal(raw, False)}


def _files(instructor, institution, server_uname=None):
    release = _paired_release(instructor, institution, server_uname)
    pins, preview = RELEASES[release], PREVIEWS[release]
    rows, files = {}, {}
    for role, path in (("instructor", instructor), ("institution", institution)):
        name, size, _ = pins[role]
        data = _read(path.absolute(), size)
        rows[role] = _entry(role, data, release)
        files[role + "/" + name] = data
    # Read only this authenticated demo, never a user-provided nested path.
    with zipfile.ZipFile(io.BytesIO(files["instructor/" + pins["instructor"][0]])) as archive:
        if len(archive.namelist()) != len(preview) or set(archive.namelist()) != preview:
            raise ValueError("교수자 시연 ZIP의 파일 구성을 확인하세요.")
        for path in preview:
            files["preview/" + path] = archive.read(path)
    lab = "student/" + pins["student"][0]
    files[lab] = files["preview/" + lab]
    rows["student"] = _entry("student", files[lab], release)
    with zipfile.ZipFile(io.BytesIO(files[lab])) as archive:
        if archive.namelist() != ["Autograde-Python-Lab.html"] or archive.testzip():
            raise ValueError("학생용 실습 ZIP을 확인하세요.")
    manifest = shared._encode_manifest([rows[role] for role in pins])
    files.update(_receiving(manifest, release))
    files["START.html"] = _screen(manifest, release)
    files["SHA256SUMS"] = "".join(f"{sha256(content).hexdigest()}  {n}\n"
                                   for n, content in sorted(files.items())).encode()
    return release, files


def _check_tree(root, files):
    # Reject any extra files in the recipient areas, including abandoned
    # exports and aliases. Never follow links into another working directory.
    dirs = {"."} | {p.as_posix() for name in files for p in Path(name).parents}
    def check(directory):
        entries = {p.name for p in directory.iterdir()}
        target = directory.relative_to(root)
        expected = {Path(p).name for p in dirs | files.keys() if p != "." and Path(p).parent == target}
        if entries != expected:
            raise ValueError("전달 폴더에 누락되거나 추가된 항목이 있습니다.")
        for name in entries:
            path = directory / name
            key = path.relative_to(root).as_posix()
            if key in dirs:
                if not stat.S_ISDIR(path.lstat().st_mode):
                    raise ValueError("전달 폴더에는 실제 폴더만 허용됩니다.")
                check(path)
            elif _read(path, len(files[key])) != files[key]:
                raise ValueError("전달 파일이 달라졌습니다.")
    if root.resolve(strict=True) != root:
        raise ValueError("실제 전달 폴더를 선택하세요.")
    check(root)


def _summary(release, files, *, recipients=None):
    return dict(release=release, recipients=list(RELEASES[release] if recipients is None else recipients), files=len(files),
                manifest_sha256=sha256(files["verification/delivery.json"]).hexdigest(),
                publisher_signed=False, production_approved=False)


def _publish_tree(output, files, *, entry="START.html"):
    root = output.absolute()
    if os.path.lexists(root) or root.parent.resolve(strict=True) != root.parent:
        raise ValueError("기존 폴더 안에 새 출력 폴더를 지정하세요.")
    root.mkdir(mode=0o700)
    # Publish the entry page last. Never overlay a previous handoff.
    for name in sorted(files, key=lambda n: (n == entry, n)):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        if path.parent.resolve(strict=True) != path.parent:
            raise ValueError("전달 경로가 바뀌었습니다.")
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(files[name])
    _check_tree(root, files)


def build(instructor: Path, institution: Path, output: Path, *, server_uname=None):
    release, files = _files(instructor, institution, server_uname)
    _publish_tree(output, files)
    return _summary(release, files)


def _verified_files(folder, server_uname=None):
    root = folder.absolute()
    if root.resolve(strict=True) != root:
        raise ValueError("실제 전달 폴더를 선택하세요.")
    # Derive the expected manifest from the two reviewed ZIPs, never from
    # the folder's supplied delivery.json or any filename inside it.
    archives = []
    for role in ("instructor", "institution"):
        directory = root / role
        if not stat.S_ISDIR(directory.lstat().st_mode):
            raise ValueError("전달 폴더에는 실제 폴더만 허용됩니다.")
        paths = list(directory.iterdir())
        if len(paths) != 1:
            raise ValueError("수령 대상별 폴더에는 원본 ZIP을 하나씩만 넣으세요.")
        archives.append(paths[0])
    release, files = _files(*archives, server_uname=server_uname)
    _check_tree(root, files)
    return release, files


def check(folder: Path, *, server_uname=None):
    return _summary(*_verified_files(folder, server_uname))


def check_signed(folder: Path, signature: Path, public_key: Path, fingerprint: str, *, server_uname=None):
    """Require the same independent signing identity for every recipient ZIP."""
    release, files = _verified_files(folder, server_uname)
    return _signed_summary(folder, release, files, RELEASES[release], signature, public_key, fingerprint)


def _signed_summary(folder, release, files, pins, signature, public_key, fingerprint):
    manifest = files["verification/delivery.json"]
    for audience, (name, _, _) in pins.items():
        verifier.CLI["verify"](manifest, signature, public_key, fingerprint,
                               folder / audience / name, audience)
    result = _summary(release, files, recipients=pins)
    # Scope the outcome to the supplied fingerprint. A test key can never
    # grant approval or authenticate a legal publisher identity by itself.
    result.pop("publisher_signed")
    result["evaluation_signature_matches_fingerprint"] = True
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Python 수업 시연 자료를 수령 대상별로 구분합니다.", allow_abbrev=False)
    sub = cli.add_subparsers(required=True)
    lesson = sub.add_parser("faculty", allow_abbrev=False)
    lesson.set_defaults(action=faculty)
    for opt in ("prior", "tour", "output"):
        lesson.add_argument("--" + opt, type=Path, required=True)
    make = sub.add_parser("build")
    make.set_defaults(action=build)
    for opt in ["instructor", "institution", "output"]:
        make.add_argument("--" + opt, type=Path, required=True)
    inspect = sub.add_parser("check")
    inspect.set_defaults(action=check)
    inspect.add_argument("folder", type=Path)
    signed = sub.add_parser("check-signed", allow_abbrev=False)
    signed.set_defaults(action=check_signed)
    signed.add_argument("folder", type=Path)
    for command in (make, inspect, signed):
        command.add_argument("--server-uname", action="append", choices=("x86_64", "aarch64", "arm64"),
                             help="설치할 서버에서 uname -m을 실행한 결과로 ZIP의 CPU 종류를 대조합니다.")
    for opt in ("signature", "public-key", "fingerprint"):
        signed.add_argument("--" + opt, type=str if opt == "fingerprint" else Path,
                            action="append", required=True)
    opts = vars(cli.parse_args())
    try:
        run = opts.pop("action")
        if opts.get("server_uname"):
            if len(opts["server_uname"]) != 1:
                raise ValueError("설치 서버의 uname -m 출력은 한 번만 지정하세요.")
            opts["server_uname"] = opts["server_uname"][0]
        if run is check_signed:
            for field in ("signature", "public_key", "fingerprint"):
                if len(opts[field]) != 1:
                    raise ValueError("각 서명 확인 항목은 한 번씩만 입력하세요.")
                opts[field] = opts[field][0]
        print(json.dumps(run(**opts)))
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        cli.error(str(exc))
