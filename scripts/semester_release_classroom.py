"""Offline classroom evidence for the pinned R10.18 to R10.20 Mac semester applications.

Read only authenticated archives. Never install a wheel, import its code, run the
container, or resolve a package online. Previous source notices are applicable
only to the exact dependency, image and browser bytes for which they were reviewed.

Use the checkout by default. For an independent historical review after checkout
changes, pass the original R10.27 instructor ZIP as reference_kit. For example,
from the checkout root with the retained local media in build/python-class-demo:

PYTHONPATH=scripts python3.12 -B - <<'PY'
from pathlib import Path as P
from semester_release_classroom import classroom
d = P("build/python-class-demo")
report, _, _ = classroom(d/"python-handoff-038/final-trial/Autograde-Class-Mac-arm64.zip",
                         d/"teaching-r1012/delivery/R10.12/institution/Autograde-Python-Class-Review-R10.12.zip",
                         release="R10.20", reference_kit=d/"python-student-r1027/instructor/Autograde-Python-Class.zip")
print(report["release"], len(report["teacher_files"]))
PY
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_report as prior
from instructor_release_payload import _verified_source
from instructor_release_report import require
import python_class_browser_review as browser
from python_class_cdx import cyclonedx
from python_class_dependencies import KIT, SERVER, TEACHER as TEACHER_DIR, inspect_dependencies
import python_class_review as course
import semester_release_payload as mac
from semester_release_payload import CATALOG, RESOURCES, STUDENT
from semester_release_payload import TEACHER as TEACHER

RELEASE = "R10.18"
SERVER_WHEEL = "6eb39b6aad06ab4f3e5251d946598232c5e96bc95505028cff1b63cb373790d2"
# R10.18–20 share the exact SERVER_WHEEL above. These are the only differences
# among its 203 application members and the reviewed R10.21 checkout. Each
# pair is (historical archive, current source). Never accept a partial update.
SERVER_CHANGES_1021 = {
    "autograde/instructor_assignment_catalog.py": (
        "aa1b06375ff1cd99a29032498766630b504882cf17db845cfe8e7f70e11028ba",
        "249ed92dcd779ce9a031552b536145c5c40f2caafa7596ecce43a8fa24209db2"),
    "autograde/instructor_assignment_style.py": (
        "6aa98dfe9ed97d0f95ec653258dcb5687a49ae1a67a917e3157fb52b5c5477a4",
        "75da70170125848821664d9d671713f1e0c7ef6fad2952bf6bed158f371a5dac"),
    "autograde/instructor_draft_browser.py": (
        "203f26136651043ec7335d6ec9b4ce1cb8108ecd3b05cda649e1e06c338bee74",
        "287d2dd2ffb510315dd8cb36d947834aef6c541082fec3c4573b36c64a019b84"),
    "autograde/instructor_semester_picker.py": (
        "74945bd32566f0d5d96a09761b44dd82d35f0ebb28172aaf79c6c21e0e07e2fd",
        "37559906e454d3e4901b7349d035c0d6cdfff13359497a34d288b33c36a4b25a"),
    "autograde/instructor_web.py": (
        "fca28978f7364322b1eb88ce10dc87dfc5c52daacb51a52058c2d5246c413fa6",
        "d3e8c526c5422331f5f5ae2173e2db4f449b33881d5bbe90c2bd947891908e2f"),
    "autograde/python_semester.py": (
        "cfd5f19018423be64ea44e8a977c5721e3ea2f99fe2b30c96d0c9cffc3529f50",
        "89d6dac2db9a04d1f988b2ed22dc03df3aad8a360d4bfa0eb8fccd82619e750d"),
    "autograde/semester_results.py": (
        "580a6db4c9c67cb3233945d6412855ac429f35306c29bf52ec3ed749c97ef852",
        "3ca5444f5ba20270e1b470d378226fcfdeb3438ce2509bf0da1a3eddb153ebcb"),
}
# R10.22 differs from R10.21 in eight modules. Keep a separate, complete
# comparison against the original R10.18–20 wheel, including semester_results
# which changed in R10.21. Never mix individual entries from the two reviews.
SERVER_CHANGES_1022 = {
    "autograde/assignment_admin.py": (
        "d7f3a704df63ed867ef8dafa36ce473e759fcb6e78983299cf104fff4273232e",
        "75894e37cf6370c0711c12367d895ab6347606595bc55c4c8f2656c062860cd3"),
    "autograde/instructor_assignment_catalog.py": (
        "aa1b06375ff1cd99a29032498766630b504882cf17db845cfe8e7f70e11028ba",
        "a36c874b2abb3e23110f2e7b52b91db95d8693337f640588733c3e20138c922a"),
    "autograde/instructor_assignment_style.py": (
        "6aa98dfe9ed97d0f95ec653258dcb5687a49ae1a67a917e3157fb52b5c5477a4",
        "3ae9fea0377f21583f2bd951968325e99a3d8082d163a8cc9483dc21892d55df"),
    "autograde/instructor_draft_browser.py": (
        "203f26136651043ec7335d6ec9b4ce1cb8108ecd3b05cda649e1e06c338bee74",
        "a8d38e5390e7b728555e57745ace5d18621cbabe002120d09cc43a0d98c58b25"),
    "autograde/instructor_semester_picker.py": (
        "74945bd32566f0d5d96a09761b44dd82d35f0ebb28172aaf79c6c21e0e07e2fd",
        "3073e1db1afcec67c164b82b66cd54fa17e3b19b28051bc7dd5f8e3bff4353ef"),
    "autograde/instructor_web.py": (
        "fca28978f7364322b1eb88ce10dc87dfc5c52daacb51a52058c2d5246c413fa6",
        "3ce68453811d8fe66998c1e3ba8052b98ce0518a87d5aeab76ef2403dd20dba0"),
    "autograde/platform_http.py": (
        "b77ee272101323a6d54bddd287a5e08ca10257a88301a872cb0991b49b233103",
        "068c5b933f9551dd1e5577e8848cf09ecf1c84d65333a528e6d6c141ab7aa85f"),
    "autograde/python_semester.py": (
        "cfd5f19018423be64ea44e8a977c5721e3ea2f99fe2b30c96d0c9cffc3529f50",
        "89501fd1ca0668a01da1d47265c2a740f4a54e86201ea2cc181a7202de5032cc"),
    "autograde/semester_results.py": (
        "580a6db4c9c67cb3233945d6412855ac429f35306c29bf52ec3ed749c97ef852",
        "3ca5444f5ba20270e1b470d378226fcfdeb3438ce2509bf0da1a3eddb153ebcb"),
}
# R10.18 shipped before the ten-lesson import warning. Always verify that exact
# console against its independent pin, even if a later checkout changes the UI.
CONSOLE = "08bd30990ed019fe8399416f41b40979ebeafcd336c6ba6f96f63a4666b3abae"
CONSOLE_1019 = "574df7c1709f7b14e24b7a1cdfe049550c26f73df07093867ca7723a3c95c992"
# Both reviewed classroom archives predate the direct Node macOS version guard.
# Their published teacher_files records and original Teacher.zip members agree.
CONSOLE_RUNNER = "ffc761025c2180b7927c8e6f4a095fb28e2140292fa3aaddb8143b5764004d62"
SEAT_RUNNER = "a457821d7e00d0a2f50f9425926bb1a6bfd8f48125f1162b1ae96fe5fb7582e3"
CONSOLE_1020 = "95a5afe85e8ad203e61edbdfd54b3cf1b7310699e4ed5cda4d0e803d2ebf4df7"
RUNNER_1020 = "2506752f8dcb6fd38cb4709812d40e099ac6e622d0ef559a94415e66b91fcbdd"
SEAT_1020 = "5526116e559ea486128e1977fb7e7532b810bcfe71de5ab1605b253bceb511b2"
STUDENTS = {f"Autograde-Python-{key}.zip": digest for key, digest in STUDENT.items()}


def _artifact(name, data, scope):
    return dict(name=name, bytes=len(data), sha256=sha256(data).hexdigest(), scope=scope)


def _check_console(teacher, manifest, release):
    name = "scripts/python_demo_console.html"
    pin = {RELEASE: CONSOLE, mac.R1019.release: CONSOLE_1019, mac.R1020.release: CONSOLE_1020}.get(release)
    require(pin and manifest.get(name) == pin == sha256(teacher.read(SERVER + name)).hexdigest(),
            f"{release} 교수자 시연 화면이 검토본과 다릅니다.")


def _check_runner(teacher, manifest, release):
    name = "scripts/python_demo_console.py"
    pin = {RELEASE: CONSOLE_RUNNER, mac.R1019.release: CONSOLE_RUNNER, mac.R1020.release: RUNNER_1020}.get(release)
    require(pin and manifest.get(name) == pin == sha256(teacher.read(SERVER + name)).hexdigest(),
            f"{release} 교수자 시연 실행 파일이 검토본과 다릅니다.")


def _check_seat(teacher, manifest, release):
    name = "scripts/ide/demo-macos-seat.mjs"
    pin = {RELEASE: SEAT_RUNNER, mac.R1019.release: SEAT_RUNNER, mac.R1020.release: SEAT_1020}.get(release)
    require(pin and manifest.get(name) == pin == sha256(teacher.read(SERVER + name)).hexdigest(),
            f"{release} 학생 IDE 실행 파일이 검토본과 다릅니다.")


# Complete ordered module maps make a mixed checkout fail even when every
# individual file came from a reviewed build. R10.18–20 share a single wheel.
HISTORICAL_MODULES = "b12a4c346b8c1f4b32ca7272a19f09167846090c659c951750896a363149e8b2"
SCHEDULED_MODULES = "7ce7cf5fafb6d9e2b1c6589178ada8c177780ac9477d42c0efbd6e26f86a55c1"
# R10.27 adds two modules. These pin the checkout used to inspect old kits,
# never the wheel accepted from an archive (still SERVER_WHEEL above).
FEEDBACK_MODULES = "df5b6ec35f4e8632d8089c05849565cf9a9148cfb5955a396425173ecffad041"
FEEDBACK_ADDITIONS = frozenset({"autograde/published_grade.py", "autograde/student_attempt_view.py"})
FEEDBACK_KIT_BYTES = 51_473_818
FEEDBACK_KIT = "976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a"
FEEDBACK_WHEEL = "9988046e797c31fcebd4d416706e48d82ae9440d880b049b188e5a45c085cd89"


def _module_digest(modules):
    return sha256(json.dumps(modules, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _checkout_modules(src):
    root = src / "autograde"
    require(root.is_dir() and not root.is_symlink(), "교수자 서버 원본 폴더를 확인하세요.")
    modules = {}
    for path in root.rglob("*"):
        require(not path.is_symlink(), "교수자 서버 원본에 연결된 파일이 있습니다.")
        if path.is_dir() or (path.parent.name == "__pycache__" and path.suffix == ".pyc"):
            continue
        require(path.is_file(), "교수자 서버 원본에 일반 파일이 아닌 항목이 있습니다.")
        modules[path.relative_to(src).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return modules


def _feedback_reference(path):
    """Read the reviewed source map without extracting or importing the supplied kit."""
    with _verified_source(path, FEEDBACK_KIT_BYTES, FEEDBACK_KIT, "R10.27 reference ZIP") as stream, ZipFile(stream) as kit:
        payload = kit.read("server/school_autograde-0.1.0-py3-none-any.whl")
        require(sha256(payload).hexdigest() == FEEDBACK_WHEEL, "R10.27 참조 wheel이 검토본과 다릅니다.")
        with ZipFile(io.BytesIO(payload)) as wheel:
            names = [name for name in wheel.namelist() if name.startswith("autograde/")]
            require(len(names) == len(set(names)) == 205, "R10.27 참조 파일 목록이 다릅니다.")
            modules = {name: sha256(wheel.read(name)).hexdigest() for name in names}
            require(_module_digest(modules) == FEEDBACK_MODULES, "R10.27 참조 소스가 검토본과 다릅니다.")
        launchers = {name.removeprefix("server/"): sha256(kit.read(name)).hexdigest()
                     for name in kit.namelist() if name.startswith(("server/scripts/", "server/runtime/"))}
    return modules, launchers


def _check_server_sources(archive, src, release, *, reference_kit=None):
    files = [name for name in archive.namelist() if name.startswith("autograde/")]
    if reference_kit is None:
        checkout, launchers = _checkout_modules(src), None
    else:
        checkout, launchers = _feedback_reference(reference_kit)
    additions = checkout.keys() - set(files)
    require(files and len(files) == len(set(files)) and FEEDBACK_ADDITIONS.isdisjoint(files)
            and set(files) <= checkout.keys()
            and (not additions or additions == FEEDBACK_ADDITIONS),
            "교수자 서버 wheel의 파일 목록이 다릅니다.")
    original = {name: sha256(archive.read(name)).hexdigest() for name in files}
    if additions:
        # Do not let a partial checkout pass through an older delta comparison.
        matches = (_module_digest(original) == HISTORICAL_MODULES
                   and _module_digest(checkout) == FEEDBACK_MODULES)
    else:
        changes = {k: (original[k], checkout[k]) for k in original if original[k] != checkout[k]}
        matches = (not changes or changes in (SERVER_CHANGES_1021, SERVER_CHANGES_1022)
                   or (_module_digest(original) == HISTORICAL_MODULES
                       and _module_digest(checkout) == SCHEDULED_MODULES))
    require(release in (RELEASE, mac.R1019.release, mac.R1020.release) and matches,
            "교수자 서버 wheel과 현재 소스 또는 실습 자료가 다릅니다.")
    return launchers


def _check_inputs(teacher, wheel, release, *, reference_kit=None):
    """Compare the private wheel and prepared offline installer with this release's sources."""
    payload = teacher.read(wheel["path"])
    require(sha256(payload).hexdigest() == wheel["sha256"] == SERVER_WHEEL and wheel["name"] == "school-autograde",
            "학기용 서버 wheel의 해시가 다릅니다.")
    with ZipFile(io.BytesIO(payload)) as archive:
        launchers = _check_server_sources(archive, course.ROOT / "src", release, reference_kit=reference_kit)

    # inspect_dependencies has already checked every manifest member, including
    # the image and each dependency wheel. Reconstruct the generated script.
    manifest = json.loads(teacher.read(KIT))
    offline = {key: value for key, value in manifest.items() if key.startswith("offline/")}
    if launchers is None:
        builder = runpy.run_path(str(course.WORKSHOP / "offline_kit.py"))
        config = builder["_json"](dict(wheels=sorted(k for k in offline if k.endswith(".whl")),
                                       image=builder["IMAGE"], tag=builder["TAG"], pin=builder["PIN"],
                                       hashes=offline))
    _check_console(teacher, manifest, release)
    _check_runner(teacher, manifest, release)
    _check_seat(teacher, manifest, release)
    for name, digest in manifest.items():
        if name in offline or SERVER + name == wheel["path"] or name in (
                "scripts/python_demo_console.html", "scripts/python_demo_console.py", "scripts/ide/demo-macos-seat.mjs"):
            continue
        if launchers is None:
            raw = (course.ROOT / name).read_bytes()
            if name == "scripts/prepare-python-demo.command":
                raw = raw.replace(b"\nOFFLINE = None\n", b"\nOFFLINE = " + config + b"\n")
            expected = sha256(raw).hexdigest()
        else:
            # The pinned reference already contains the generated offline installer.
            expected = launchers.get(name)
        require(sha256(teacher.read(SERVER + name)).hexdigest() == digest == expected,
                "교수자 서버 실행 파일이 검토 원본과 다릅니다.")

    # The embedded kit retains its four-topic guide, distinct from the ten
    # student handouts. Validate this template against the classroom builder.
    template = (course.WORKSHOP / "browser/Grade.command.in").read_text(encoding="utf-8")
    for topic in course.TOPICS:
        expected = template.replace("@@TOPIC@@", topic.split("-")[1]).replace("@@TITLE@@", topic)
        require(teacher.read(TEACHER_DIR + topic + ".command") == expected.encode(),
                "교수자 실행 도구가 원본과 다릅니다.")
    require(teacher.read(course.HOME + "START.html") ==
            course.CLASSROOM["_guide"](browser.exercises(), release="R10.12"),
            "내장 교수자 도구의 안내 페이지가 다릅니다.")


def _check_dependencies(current, originals, old, evidence):
    def external(data):
        return [item for item in data["wheels"]["components"] if not item["first_party"]]

    # Compare the full wheel SHA-256, not just pinned versions or LICENSE bytes.
    require(external(current) == external(old) and current["grader"] == old["grader"],
            "제3자 wheel 또는 채점기가 원문 검토 대상과 다릅니다.")
    expected = {old["grader"]["inventory_path"], *old["grader"]["notices"]}
    expected.update(path for row in external(old) for path in row["notices"])
    require(expected == set(originals) and all(evidence.get(name) == data
                                               for name, data in originals.items()),
            "실제 채점기 또는 패키지의 원문이 검토 자료와 다릅니다.")
    own = [row for row in current["wheels"]["components"] if row["first_party"]]
    require(len(own) == 1, "교수자 서버 wheel을 확인하세요.")
    return own[0]


def _check_page(stock, page):
    # A lesson replaces only the public exercise JSON. All code, Wasm, lock,
    # library, and notice bytes on both sides of it must remain identical.
    head, marker, tail = page.partition(browser.PREFIX)
    data, end, rest = tail.partition(browser.SUFFIX)
    require(marker and end and stock.startswith(head + marker) and
            stock.endswith(end + rest) and b"<" not in data, "학생 실습 파일의 실행 환경이 다릅니다.")
    lessons = json.loads(data)
    require(isinstance(lessons, list) and len(lessons) == 1 and isinstance(lessons[0], dict),
            "학생 실습 파일에 과제 한 개가 필요합니다.")


def _students(archive, stock):
    require(archive.read(RESOURCES + "Lab.html") == stock, "앱과 서버의 학생 실습 환경이 다릅니다.")
    artifacts = []
    for name, pin in STUDENTS.items():
        raw = archive.read(CATALOG + "student/" + name)
        artifact = _artifact(name, raw, "학생 실습")
        require(artifact["sha256"] == pin, "학생 실습 ZIP이 검토본과 다릅니다.")
        with ZipFile(io.BytesIO(raw)) as student:
            require(student.namelist() == [course.PAGE], "학생 실습 ZIP 구성이 다릅니다.")
            _check_page(stock, student.read(course.PAGE))
        artifacts.append(artifact)
    return artifacts


def classroom(app: Path, review: Path, *, release: str = RELEASE,
              reference_kit: Path | None = None) -> tuple[dict, dict, dict[str, bytes]]:
    """Build a new teacher report, classroom BOM, and verified notice files."""
    media = {RELEASE: mac, mac.R1019.release: mac.R1019, mac.R1020.release: mac.R1020}.get(release)
    require(media is not None, "검토되지 않은 학기용 앱 버전입니다.")
    old, _, evidence = prior.classroom(review)
    with _verified_source(app, media.SIZE, media.SHA256) as stream, ZipFile(stream) as archive:
        raw = archive.read(RESOURCES + "Teacher.zip")
        artifact = _artifact("Teacher.zip", raw, "교수자 전용")
        require(artifact["sha256"] == media.TEACHER, "학기용 교수자 ZIP의 해시가 다릅니다.")
        with ZipFile(io.BytesIO(raw)) as teacher:
            current, originals = inspect_dependencies(teacher)
            wheel = _check_dependencies(current, originals, old, evidence)
            _check_inputs(teacher, wheel, release, reference_kit=reference_kit)
            stock = teacher.read(course.LAB)
            require(browser._check_stock(stock) == old["browser"]["page_sha256"],
                    "학생 실습 환경이 원문 검토 대상과 다릅니다.")
            files = [_artifact(path, teacher.read(path), "교수자 ZIP 내부")
                     for path in sorted(teacher.namelist())]
        artifacts = [artifact, *_students(archive, stock)]

    # Do not reuse prior first-party metadata, rows, root identities, or counts.
    current.update(browser=old["browser"], native=old["native"], pip_source=old["pip_source"],
                   teacher_files=files)
    report = course.review(current, evidence, artifacts, release=release)
    report["limits"][0] = ("Mac 앱에 내장된 교수자 도구와 학생용 실습 ZIP 10개의 실행 환경을 대조했습니다. "
                           "기관 서버, 별도 IDE와 사용자 PC의 설치 프로그램은 이 명세에 포함하지 않습니다.")
    return report, cyclonedx(report, evidence), evidence
