"""Build or recheck offline classroom verifiers. Stage a single, separately signed audience.

The three ZIPs are pinned independently, including the separate installer release.
Never obtain a trust root, manifest, program or filename from a received archive.
"""
from __future__ import annotations

from argparse import ArgumentParser
from functools import partial
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_cohort_receiving as kit

RELEASE = "R10.49.28.1"
VERSIONS = {"instructor": RELEASE, "student": RELEASE, "institution": "R10.49.28"}
TOOL = f"Autograde-Classroom-Verify-{RELEASE}.zip"
INSTRUCTOR = f"Autograde-Python-Professor-{RELEASE}.zip"
STUDENT = "Autograde-Python-Lab.zip"
OPERATIONS = "Autograde-Python-Operations-R10.49.28.zip"
PACKAGES = {
    INSTRUCTOR: ("instructor", "", 49208152, "fd0458b8dd8034259ece624fd256b1e527eaf008d8393a92f09b709deb26bc5d"),
    STUDENT: ("student", "student", 6822657, "bab5aecab2407b69e552af556c0fb6ecf9a633a6735911196aa5b8c736709248"),
    OPERATIONS: ("institution", "", 21584756, "0445f349977e2d9ada6d34d28011320964a439b6e1a6da7ea533a0ff16060768"),
}


AUTHOR_RELEASE = "R10.49.28.2"
AUTHOR_PIN = (49267996, "b20e9076e03e0ee5a868505a979b8548352be77122c386389b74f3786c70a837")
PORTAL_RELEASE = "R10.49.29"
DELIVERY_RELEASE = "R10.49.29.1"
FEEDBACK_RELEASE = "R10.49.30"
PRACTICE_RELEASE = "R10.49.31"
COACHING_RELEASE = "R10.49.32"
COACHING_PROFESSOR = (44345654, "09545a978a9bb962ebba77901342f5a437ed362105bf952af9cb01b839ddfffe")
COACHING_SERVER = "Autograde-Python-Update-R10.49.32.zip"
COACHING_PIN = (20021715, "68c14dd6eb7600a9269922c3b268c359da1bb585ed5505e3a643c338c2474c00")
VISITS = {
    DELIVERY_RELEASE: (56470901, "9d453fe64cc12976516fbdd955d663fc371568694ccf49c4dc6d4446e652b732"),
    FEEDBACK_RELEASE: (44166037, "c544ca87d2abbc710ae798dbe74ac42f39e8b8d04c97ebfa70e8c0dce9681956"),
    PRACTICE_RELEASE: (44348187, "e12e101c7f43156b381bdceb2b570f47f23dd7d873c911b24153f8f123de8105"),
}
STRING_LESSON = (FEEDBACK_RELEASE, PRACTICE_RELEASE, COACHING_RELEASE)
PRESENTATIONS = (*VISITS, COACHING_RELEASE)
PRACTICE_SERVER = "Autograde-Python-Update-R10.49.31.zip"
PRACTICE_PIN = (20005974, "a6252c414005b04492c4abf380396f57d84d4f7e490e73c8aae488730827b085")
FEEDBACK_STUDENT = (6822587, "3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc")
FEEDBACK_SERVER = "Autograde-Python-Update-R10.49.30.zip"
FEEDBACK_PIN = (19997622, "79554b51e1d9f0cb1f7e22f9d59034db96ff747c0657161289bad4061c3c32c2")
PORTAL_PROFESSOR_PIN = (49272316, "1bd03571c3ba36970d86c3e63494e3d57e5fead029ee4b02291960184b23589d")
UPDATE = f"Autograde-Python-Update-{PORTAL_RELEASE}.zip"
UPDATE_PIN = (19973302, "e40b92d8dd89c91e811e4be90dc8352b1b380b0a09bd6a78a86f4c71e34eb5fd")
UPDATE_HELP = ("전산 담당자용 ZIP은 기관 검토용입니다. 압축을 푼 뒤 README.md부터 읽으세요. "
               "이전 버전 비교 도구와 점검표는 포함되지 않습니다.")
CUSTOM_HELP = ("학생용 파일은 120점 자전거 과제 원본만 확인할 수 있습니다. "
               "직접 만든 과제는 해당 과제 편집기에서 ‘배포 전 파일 확인’을 사용하세요. "
               "이름을 바꾸거나 다른 과제를 대신 보내지 마세요.")


def _custom_help(edition):
    if edition in STRING_LESSON:
        return ("문자열 과제의 학생용 원본만 확인할 수 있습니다. 직접 만든 과제는 출제에 사용한 "
                "편집기에서 교수자용 ZIP과 학생용 ZIP을 대조하세요. 이름을 바꿔 전달하지 마세요.")
    return CUSTOM_HELP


class Catalog(NamedTuple):
    versions: dict
    packages: dict
    instructor: str
    tool: str


def catalog(edition=RELEASE):
    """Bind every handoff to the chosen manifest. Never infer a version from local ZIPs."""
    if edition == RELEASE:
        return Catalog(VERSIONS, PACKAGES, INSTRUCTOR, TOOL)
    if edition == COACHING_RELEASE:
        instructor = f"Autograde-Python-Professor-{edition}.zip"
        packages = {instructor: ("instructor", "", *COACHING_PROFESSOR),
                    STUDENT: ("student", "student", *FEEDBACK_STUDENT),
                    COACHING_SERVER: ("institution", "", *COACHING_PIN)}
        return Catalog(dict.fromkeys(VERSIONS, edition), packages, instructor,
                       f"Autograde-Classroom-Verify-{edition}.zip")
    if edition in VISITS:
        instructor = f"Autograde-Python-Visit-{edition}.zip"
        current = edition in STRING_LESSON
        update, pin = ((PRACTICE_SERVER, PRACTICE_PIN) if edition == PRACTICE_RELEASE
                       else (FEEDBACK_SERVER, FEEDBACK_PIN))
        versions = dict(instructor=edition, student=edition if current else PORTAL_RELEASE,
                        institution=edition if current else FEEDBACK_RELEASE)
        packages = {instructor: ("instructor", "", *VISITS[edition]),
                    STUDENT: ("student", "student", *FEEDBACK_STUDENT) if current else PACKAGES[STUDENT],
                    update: ("institution", "", *pin)}
        return Catalog(versions, packages, instructor, f"Autograde-Classroom-Verify-{edition}.zip")
    if edition == AUTHOR_RELEASE:
        professor, server, server_spec = AUTHOR_PIN, OPERATIONS, PACKAGES[OPERATIONS]
        versions = dict(VERSIONS, instructor=edition, student=edition)
    elif edition == PORTAL_RELEASE:
        professor, server, server_spec = PORTAL_PROFESSOR_PIN, UPDATE, ("institution", "", *UPDATE_PIN)
        versions = dict.fromkeys(VERSIONS, edition)
    else:
        raise ValueError("검수된 수업 배포판을 선택하세요.")
    instructor = f"Autograde-Python-Professor-{edition}.zip"
    packages = {instructor: ("instructor", "", *professor), STUDENT: PACKAGES[STUDENT], server: server_spec}
    return Catalog(versions, packages, instructor, f"Autograde-Classroom-Verify-{edition}.zip")


def manifest(edition=RELEASE):
    selection = catalog(edition)
    return kit.delivery_manifest(selection.versions, selection.packages)


def screen(template, *, edition=RELEASE):
    """Reuse the teaching reader, preserving the previous reader's reproducible bytes."""
    button = '<button type="button" id="institution" aria-pressed="false">전산 담당자</button>'
    page = kit.studio._adapt(
        template,
        ("통합 실습 · R10.49.25", "수업 자료 · " + edition, 1),
        ('id="student" aria-pressed="false">학생</button>',
         'id="student" aria-pressed="false">학생</button>\n' + button, 1),
        ("</style>", """
.tabs button{flex:1 1 auto;min-width:0;padding-inline:5px}
@media(max-width:430px){.tabs button{font-size:14px}header .tag{font-size:12px}}
</style>""", 1),
        ("const student = role === 'student';",
         "const student = role === 'student', admin = role === 'institution';", 1),
        ("get('pick').textContent = student", "get('pick').textContent = admin ? '전산 담당자용 운영 ZIP' : student", 1),
        ("get('hint').textContent = student",
         "get('hint').textContent = admin ? '서버 설치와 갱신 전용입니다. 학생에게 전달하지 마세요.' : student", 1),
        ("['b', student ?", "['b', admin ? '전산 담당자 · 설치 및 대조' : student ?", 1),
        ("['small', row.name", "['small', row.release + ' · ' + row.name", 1),
        ("'교수자 전용입니다. 학생에게 전달하지 마세요.'",
         "expected.audience === 'institution' ? '전산 담당자 전용입니다. 설치 전 운영 안내를 읽으세요.'"
         " : '교수자 전용입니다. 학생에게 전달하지 마세요.'", 1),
        ("통합 실습용 delivery.json.sig", "이번 수업 배포 목록의 delivery.json.sig", 1),
        ("설치본과 통합 실습의 서명이 다릅니다. 통합 실습용 서명을 다시 받으세요.",
         "수업 배포 목록의 서명과 별도로 받은 공개키 지문을 다시 확인하세요.", 1),
        ("location.hash === '#student' ? 'student' : 'instructor'",
         "rows.find(item => '#' + item.audience === location.hash)?.audience ?? 'instructor'", 1),
        ("Autograde-Teaching-Receipt-", "Autograde-Classroom-Receipt-", 1),
    )
    if edition == RELEASE:
        return page
    if edition in (PORTAL_RELEASE, *PRESENTATIONS):
        page = kit.studio._adapt(
            page,
            ("전산 담당자용 운영 ZIP", "전산 담당자용 기관 검토 ZIP", 1),
            ("서버 설치와 갱신 전용입니다. 학생에게 전달하지 마세요.", UPDATE_HELP, 1),
            ("전산 담당자 · 설치 및 대조", "전산 담당자 · 신규 설치와 갱신", 1),
            ("전산 담당자 전용입니다. 설치 전 운영 안내를 읽으세요.",
             "전산 담당자 전용입니다. README.md에서 설치와 갱신 절차를 확인하세요.", 1),
        )
    # In the student flow a custom ZIP is expected to differ, even if renamed.
    # Stop the transfer without asking the teacher to send a different exercise.
    page = kit.studio._adapt(
        page,
        ("'학생에게 보낼 연습 ZIP'", "'자전거 과제 학생용 ZIP'", 1),
        ("학생 연습용 · 공개 예제 3개", "자전거 과제 · 공개 예제 3개", 1),
        ("확인한 학생용 ZIP 저장", "자전거 과제 학생용 ZIP 저장", 1),
        ("확인한 연습 ZIP만 별도 폴더에 저장할 수 있습니다.",
         "자전거 과제 학생용 ZIP입니다. 직접 만든 과제와 구분해 보관하세요.", 1),
        ("해당 버전의 원본을 다시 받고 전체 파일을 다시 선택하세요.",
         "배포판과 수령 대상을 확인하세요. " + _custom_help(edition), 1),
        ("const fail = (title, detail) => {",
         "const mismatch = " + json.dumps(_custom_help(edition), ensure_ascii=False) + ";\n"
         "    const fail = (title, detail) => {", 1),
        ("if (file.name !== expected.name)",
         "if (file.name !== expected.name && expected.audience === 'student')\n"
         "      return fail('자전거 과제의 학생용 파일명과 다릅니다', mismatch);\n"
         "    if (file.name !== expected.name)", 1),
        ("if (!matches)", "if (!matches && expected.audience === 'student')\n"
         "        return fail('자전거 과제 원본과 다릅니다 · 공유 중지', mismatch);\n"
         "      if (!matches)", 1),
    )
    if edition in PRESENTATIONS:
        page = kit.studio._adapt(page, ("교수자용 통합 실습 ZIP", "교수자용 시연 ZIP", 1))
    if edition in STRING_LESSON:
        page = kit.studio._adapt(page, ("자전거 120점 예제", "문자열 100점 예제", 1),
                                 ("공개 예제 3개", "공개 예제 1개", 1))
        page = page.replace("자전거 과제", "문자열 과제")
    return page


def cli(archive, *, edition=RELEASE):
    """Scope the existing pinned CLI to three audiences with explicit per-role versions."""
    source = archive["cohort_receipt.py"].decode()
    selection = catalog(edition)
    roles = {name: spec[0] for name, spec in selection.packages.items()}
    header = f"ROLES = {roles!r}\nVERSIONS = {selection.versions!r}\n"
    source = source[:source.index("ROLES = {")] + header + source[source.index("NAMESPACE ="):]
    allowed = ('choices=("instructor", "institution")', 'choices=tuple(VERSIONS)', 1)
    archive["cohort_receipt.py"] = kit.studio._adapt(
        source, ("R10.49.24", edition, 2), allowed,
        ('row["release"] == RELEASE', 'row["release"] == VERSIONS[role]', 1),
        ("같은 판의 수업 배포 목록", "대상별 버전과 수업 배포 목록", 1),
        ("교수자용 1개와 전산 담당자용 3개", "교수자용, 학생용, 전산 담당자용 각 1개", 1),
        ('"release": RELEASE,', '"release": VERSIONS[audience],', 1),
        ('"교수자" if result["audience"] == "instructor" else "전산 담당자"',
         'verifier._RECIPIENTS[result["audience"]]', 1),
        ('{RELEASE} {role}용', '{result["release"]} {role}용', 1),
    ).encode()
    archive["studio_receipt.py"] = kit.studio._adapt(
        archive["studio_receipt.py"].decode(),
        (allowed[0], "choices=tuple(signed.VERSIONS)", 1),
        ("{signed.RELEASE}", "{signed.VERSIONS[args.audience[0]]}", 1),
    ).encode()
    if edition != RELEASE:
        src = archive["cohort_receipt.py"].decode()
        src = kit.studio._adapt(
            src, ("    before = directory.lstat()",
                  f"    if expected == {{{STUDENT!r}}}:\n        error += ' ' + {_custom_help(edition)!r}\n"
                  "    before = directory.lstat()", 1),
        )
        archive["cohort_receipt.py"] = src.encode()
        message = """f'{row["name"]} 파일의 크기 또는 내용이 다릅니다. 원본을 다시 받으세요.'"""
        for name in ("cohort_receipt.py", "studio_receipt.py"):
            archive[name] = kit.studio._adapt(archive[name].decode(), (
                message, f"{_custom_help(edition)!r} if audience == 'student' else {message}", 1)).encode()


def prepare(folder, output, *, check=False, edition=RELEASE):
    selection = catalog(edition)
    payloads = kit.snapshot(folder, selection.packages)
    # Only inspect the independently pinned professor package and a fixed entry.
    with ZipFile(BytesIO(payloads[selection.instructor])) as archive:
        key = ("student/" if edition in PRESENTATIONS else "lab/bicycle-120/student/") + STUDENT
        if (archive.namelist().count(key) != 1 or archive.getinfo(key).file_size != len(payloads[STUDENT])
                or archive.read(key) != payloads[STUDENT]):
            raise ValueError("교수자가 배포할 학생용 ZIP과 실습의 원본이 다릅니다.")
    raw = manifest(edition)
    notes = kit._read(kit.SOURCE / "classroom_receiving.md", 16 << 10)
    if edition != RELEASE:
        notes = kit.studio._adapt(
            notes.decode(), (INSTRUCTOR, selection.instructor, 1),
            ("직접 만든 과제는 교수자 편집기에서 **배포 전 파일 확인**을 사용하세요.", _custom_help(edition), 1),
        ).encode()
    if edition in (PORTAL_RELEASE, *PRESENTATIONS):
        update = next(name for name, item in selection.packages.items() if item[0] == "institution")
        notes = kit.studio._adapt(
            notes.decode(), (OPERATIONS, update, 1),
            ("`START.html` · 서버 설치, 갱신과 설치 파일 대조", "`README.md` · 신규 설치와 갱신", 1),
            ("## Chrome에서 파일 확인하기", UPDATE_HELP + " 학생에게 전달하지 마세요.\n\n## Chrome에서 파일 확인하기", 1),
            ("서버 운영용 파일", "기관 검토용 파일", 1),
        ).encode()
    if edition in STRING_LESSON:
        notes = kit.studio._adapt(notes.decode(), ("공개 예제 3개", "문자열 과제 공개 예제 1개", 1)).encode()
    if edition == DELIVERY_RELEASE:
        notes += ("\n이 검증 도구는 교수자 시연 R10.49.29.1과 자전거 연습 R10.49.29, 서버 R10.49.30을 "
                  "함께 확인합니다. 시연 폴더 안의 기존 VERIFY.html은 이전 판용입니다.\n").encode()
    files = {
        "VERIFY.html": kit.screen(raw, teaching=True, customize=partial(screen, edition=edition)),
        "Autograde-Verify.pyz": kit.terminal(raw, profile=partial(cli, edition=edition)),
        "delivery.json": raw,
        "README.md": notes,
    }
    return kit.write_bundle(output, files, selection.tool, check=check)


def stage(folder, output, *, audience, signature, public_key, fingerprint, edition=RELEASE):
    """Stage only the verified bytes for one role. The signing key is never an input."""
    selection = catalog(edition)
    return kit.stage_delivery(folder, output, selection.versions, selection.packages,
                              audience=audience, signature=signature,
                              public_key=public_key, fingerprint=fingerprint)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "stage"):
        part = commands.add_parser(name, allow_abbrev=False)
        part.add_argument("--edition", choices=(RELEASE, AUTHOR_RELEASE, PORTAL_RELEASE, *PRESENTATIONS), action="append",
                          help=f"수업 자료의 배포판을 선택합니다. 생략하면 {RELEASE}입니다.")
        for key in ("folder", "output"):
            part.add_argument("--" + key, type=Path, required=True, action="append")
        if name == "prepare":
            part.add_argument("--check", action="store_true")
        else:
            part.add_argument("--audience", choices=tuple(VERSIONS), required=True, action="append")
            for key in ("signature", "public-key", "fingerprint"):
                part.add_argument("--" + key, type=str if key == "fingerprint" else Path, required=True, action="append")
    options = vars(parser.parse_args(argv))
    action, check = options.pop("command"), options.pop("check", False)
    options["edition"] = options["edition"] or [RELEASE]
    if any(len(items) != 1 for items in options.values()):
        parser.error("각 항목을 한 번만 입력하세요.")
    args = {key: items[0] for key, items in options.items()}
    try:
        if action == "prepare":
            result = dict(verifiers=prepare(**args, check=check), versions=catalog(args["edition"]).versions,
                          signed=False, production_approved=False)
        else:
            result = stage(**args)
    except FileExistsError:
        parser.exit(1, "기존 자료를 덮어쓰지 않습니다. 새 폴더 경로를 지정하세요.\n")
    except ValueError as exc:
        parser.exit(1, f"대조 중단 · {exc}\n")
    except (OSError, RuntimeError, BadZipFile):
        parser.exit(1, "대조 중단 · 입력 파일과 폴더의 실제 경로 및 접근 권한을 확인하세요.\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    main()
