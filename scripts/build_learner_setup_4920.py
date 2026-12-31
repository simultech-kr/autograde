"""Release R10.49.20 from reviewed files, without starting any services.

Use --server to produce the internal ZIP first, then --output for the operator ZIP.
Both modes accept --check to compare an existing artifact byte-for-byte.
This staging tool runs offline and never replaces a prior delivery.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_scheduled_classroom as classroom
from scripts import build_ubuntu_classroom as ubuntu
from scripts import build_vendor_setup as old
from scripts import institution_semver_inventory as inventory
from scripts import prepare_offline_classroom as offline
from scripts import prepare_python_feedback_update as update

RELEASE = "R10.49.20"
SERVER = f"Autograde-Python-Institution-{RELEASE}.zip"
SETUP = f"Autograde-Python-Setup-{RELEASE}.zip"
ROOT = Path(__file__).resolve().parents[1]
PRIOR_SETUP = "4deab7cd2d53f471616a2652fea6b0f3c20e7b05889a404cbc3b666270c57763"
SERVER_PIN = "32b1256b8437acbdf025f48c4011188704e25a15daabc138679a70fa48f4a748"
UBUNTU = "3be409acea8605def60d7dff412009c08177cd15a2880c5f873462663c10a03a"
CHECK = "e09d49a1be340be882b8d545511508dbb435dbd553bbbb0d3f275713c90e3ca2"
FEEDBACK = "14b5932407e8c9866dce1a4c5be21a111f1110acd6bbad9f10f1b034fdbbe717"
REPORTS = {
    "standard": "7fe568043938433eb98560c67dc6896b0802f85402eb31371f1d6147c3843e8a",
    "google": "d0aec35d34b08186f296b75664e776f54b01ae9e11893293e8770d2a223ed0dd",
}
SOURCES = {
    "docs/operations/python-r1049-19.md": "be3703066d31b841a9651582899718ceaecd9fd9bad589e72c0b20a61586ae2c",
    "docs/operations/python-offline-r1049-19.md": "c33261c59914b645fb208829f7a305d71094cfdfc86db8a2cb2dfeba12f3bc4e",
    "scripts/prepare_python_feedback_update.py": "a5c6f3e07e5f985085ebed467578a4b238c8d17e7630e20abb3f99d5a48b709f",
    "scripts/prepare_offline_classroom.py": "25df2c36f9527e42fb07b4ed4dd8a74e7ebcbc65c9e2255260ec6d86283fbd09",
    "scripts/build_vendor_setup.py": "1500d0bf680e775e8dcc7d5304505c3d59222b428e767a19b722c3572dd9dd04",
}


def source(name):
    return classroom.read(ROOT / name, SOURCES[name])


def next_text(text):
    return (text.replace("R10.49.19", RELEASE).replace("R10.49.18", old.RELEASE)
            .replace("R10.49.17", "R10.49.18").replace("R10.49.19을", "R10.49.19를")
            .replace("R10.49.19이 ", "R10.49.19가 ").replace("R10.49.20는", "R10.49.20은"))


def guides():
    guide = next_text(source("docs/operations/python-r1049-19.md").decode())
    guide = old.substitute(guide, "web-vendor-r10.49.18-r10.49.19", update.TRANSITIONS[20])
    intro = """### 이 판에서 달라진 점

학생 포털에서 새로 내려받은 연습 ZIP과 교수자 도구에서 내보낸 학생 실습에 저장 확인 기능을 추가했습니다.
기존에 받은 파일은 자동으로 바뀌지 않습니다. 학생이 작성한 코드를 먼저 저장한 뒤 새 연습 ZIP에서 불러오세요.
공식 제출에는 학생 포털이나 수업 IDE를 사용합니다. 파일을 내려받아도 성적은 바뀌지 않습니다.

### 기존 설치 기능과 구성 명세"""
    guide = old.substitute(guide, "### 이 판에서 달라진 점", intro)
    guide = old.substitute(guide, "## 5. 교수자와 학생이 함께 검수할 항목", """## 5. 교수자와 학생이 함께 검수할 항목

새 연습 ZIP의 HTML을 Chrome에서 열고 코드를 한 줄 수정합니다. Mac에서는 ⌘S, 그 밖에는 Ctrl+S를 누릅니다.
한 번 취소하고 수정한 내용이 남는지 확인한 뒤 다시 저장합니다. 다운로드한 main.py를 직접 확인한 다음 **파일 확인했어요**를 누릅니다.
파일 선택으로 다시 열어 내용을 대조합니다. 포털의 웹 제출 화면에서 그 파일을 선택하고 미리보기를 확인한 뒤 제출합니다.
재제출하면 이번 점수와 이전 최고점을 구분해 확인합니다. 공용 PC에서는 실습 종료 후 로그아웃하고 내려받은 본인 파일을 직접 정리합니다.""")
    guide = old.substitute(guide, "장비별 채점 작업자 수를 비교하는 선택 도구입니다.",
                           "설치와 수업을 별도로 검증하는 추가 도구입니다.")
    # The unchanged offline bundles still declare the original R10.49.18 baseline.
    extra = source("docs/operations/python-offline-r1049-19.md").decode()
    extra = next_text(extra).replace("R10.49.19-standard", "R10.49.18-standard").replace(
        "R10.49.19-google", "R10.49.18-google")
    extra = old.substitute(extra, "같은 판·장비의 R10.49.19 원본 의존성 ZIP", "같은 판·장비에서 R10.49.19에도 사용한 R10.49.18 원본 의존성 ZIP")
    update_heading = "# R10.49.19에서 같은 판의 R10.49.20으로 갱신\n\n"
    update_intro = ("먼저 server/INSTALL.md 1단계에서 원본과 판을 대조하세요. 오프라인이면 같은 셸에서 "
                    "OFFLINE.md에 따라 의존성을 준비하세요. 기존 설치에는 신규 설치나 관리자 초기화를 실행하지 마세요.\n\n")
    section = guide.index("## 4. 같은 서버의 R10.49.19")
    return {"README.md": guide.encode(), "OFFLINE.md": extra.encode(),
            "UPDATE.md": (update_heading + update_intro + guide[section:]).encode()}


def graders(previous_operations):
    old_file = previous_operations / old.NAME
    data = classroom.read(old_file, PRIOR_SETUP, 128)
    with ZipFile(BytesIO(data)) as carrier:
        inner = carrier.read(old.SERVER)
    with TemporaryDirectory() as scratch:
        path = Path(scratch).resolve() / old.SERVER
        path.write_bytes(inner)
        return classroom.graders(path, old.CHECKS[old.SERVER])


def server(work, operations):
    data = {**guides(), "prepare.py": source("scripts/prepare_python_feedback_update.py"),
            "prepare_offline_classroom.py": source("scripts/prepare_offline_classroom.py")}
    for edition in ("standard", "google"):
        folder = work / "run" / edition
        pins = offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
        old.require(pins.kit == update.LEARNER[edition] and pins.checker == CHECK, "설치본과 검증 도구를 확인하세요.")
        data.update(classroom.reviewed_class(folder, edition, release=RELEASE, records=REPORTS))
        for target in ("macos-arm64", "ubuntu-amd64"):
            key = f"{edition}/{target}.zip"
            bundle = operations / "offline" / key
            data["inventory/" + key] = inventory.build(bundle, ROOT / "scripts/deploy/web_vendor",
                    kit=folder / offline.KIT, pin=old.setup.OFFLINE[key])
    return {**data, **graders(operations)}



def templates(pins):
    source("scripts/build_vendor_setup.py")
    reference = old.templates()
    data = {key: next_text(text.decode()) for key, text in reference.items()}
    setup = data["setup.py"]
    for name, prior in old.CHECKS.items():
        setup = old.substitute(setup, prior, pins[next_text(name)])
    compile(setup, "setup.py", "exec")
    data["setup.py"] = setup
    page = data["START.html"]
    original = reference["START.html"].decode()
    old.require(page[page.index("<script>"):] == original[original.index("<script>"):]
                and page[:page.index("<title>")] == original[:original.index("<title>")],
                "설치 화면의 스크립트 및 콘텐츠 보안 정책을 확인하세요.")
    data["README.md"] += """
## R10.49.20 학생 저장 기능 확인

같은 판의 R10.49.19에서만 한 단계 갱신할 수 있습니다. 기존에 배포한 ZIP은 자동으로 변경되지 않습니다.
학생 포털에서 연습 ZIP을 다시 받아 저장 기능과 공식 재제출을 시험하세요.
오프라인 의존성 ZIP은 이 압축 파일에 포함되지 않습니다. 선택한 장비와 판에 맞는 원본 한 개를 따로 준비하세요.
채점기, 서버와 설치 점검기, 학교망의 지원 범위는 서로 다릅니다. 모의 수업은 별도 장비에서만 진행하세요.
"""
    return {key: value.encode("utf-8") for key, value in data.items()}


def operator(work, internal):
    server_bytes = classroom.read(internal, SERVER_PIN, 128)
    old.require(ubuntu.RELEASES.get(RELEASE) == SERVER_PIN, "Ubuntu 시험 도구와 내부 서버 판을 확인하세요.")
    launcher = ubuntu.archive(RELEASE)
    pins = {SERVER: SERVER_PIN, "Autograde-Classroom-Check.pyz": CHECK,
            "Autograde-Ubuntu.pyz": UBUNTU, "Feedback-Check.pyz": FEEDBACK}
    old.require(sha256(launcher).hexdigest() == UBUNTU, "Ubuntu 시험 도구가 변경됐습니다.")
    with ZipFile(BytesIO(server_bytes)) as archive:
        names = archive.namelist()
        old.require(len(set(names)) == len(names) and not archive.testzip()
                    and all(f"inventory/{key}" in names for key in old.setup.OFFLINE), "기관 ZIP의 명세를 확인하세요.")
        for edition, pin in update.LEARNER.items():
            old.require(sha256(archive.read(f"{edition}/{offline.KIT}")).hexdigest() == pin,
                        "기관 ZIP의 설치판이 일치하지 않습니다.")
            for target in ("macos-arm64", "ubuntu-amd64"):
                for disconnected in (True, False):
                    guide = old.setup.installation_guide(archive, internal.parent, edition=edition,
                                                        target=target, offline=disconnected).decode()
                    flag = f"--target {target}" + (" --offline" if disconnected else "") + "\n"
                    old.require(f"\nedition={edition}\n" in guide and flag in guide and guide.count("--stage-install ") == 1
                                and update.TRANSITIONS[20] in guide and "tar -xzf" not in guide,
                                "설치판과 준비 명령을 확인하세요.")
    return {SERVER: server_bytes, "Autograde-Classroom-Check.pyz": classroom.read(work / "Check.pyz", CHECK),
            "Autograde-Ubuntu.pyz": launcher,
            "Feedback-Check.pyz": classroom.read(work / "Feedback-Check.pyz", FEEDBACK, 2),
            **templates(pins)}


def build(work, destination, *, operations=None, internal=None, check=False):
    """Create one deterministic ZIP via exclusive publication, or verify a new build against it."""
    target = Path(os.path.abspath(destination))
    if (operations is None) == (internal is None):
        raise ValueError("내부 서버를 만들 때는 --operations, 설치 묶음을 만들 때는 --internal을 지정하세요.")
    name = SERVER if internal is None else SETUP
    if target.name != name or target.resolve() != target or destination.resolve() != target:
        raise ValueError(f"실제 경로의 {name} 파일명을 사용하세요.")
    if not check and os.path.lexists(target):
        raise FileExistsError(target)
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / name
        files = server(work, operations) if internal is None else operator(work, internal)
        classroom.pack(staged, files)
        staged.chmod(0o600)
        with staged.open("rb") as wrapped:
            fingerprint = file_digest(wrapped, "sha256").hexdigest()
        if name == SERVER:
            old.require(fingerprint == SERVER_PIN, "내부 서버 ZIP이 검증한 원본과 일치하지 않습니다.")
        if check:
            classroom.read(target, fingerprint, 128)
        else:
            os.link(staged, target)
    return fingerprint


def original(value):
    path = Path(os.path.abspath(value))
    if Path(value).resolve(strict=True) != path or path.resolve() != path:
        raise ValueError("심볼릭 링크를 제외한 원본 경로를 사용하세요.")
    return path


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--work", required=True, type=original)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--server", type=Path)
    mode.add_argument("--output", type=Path)
    parser.add_argument("--operations", type=original)
    parser.add_argument("--internal", type=original)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if bool(args.server) != bool(args.operations) or bool(args.output) != bool(args.internal):
        parser.error("--server에는 --operations, --output에는 --internal이 필요합니다.")
    target = args.server or args.output
    print(build(args.work, target, operations=args.operations, internal=args.internal, check=args.check), target.name)


if __name__ == "__main__":
    os.umask(0o077)
    main()
