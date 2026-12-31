"""Check browser runtimes in each independently approved feedback handoff.

No HTML, wheel, or code supplied by the institution is executed. The caller
checks the whole delivery tree. Re-check the bytes used for nested inspection
against its independently pinned manifest before opening any archive.
"""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from . import institution_browser_review as reader
from .institution_packages import EDITIONS, MIB, digest, require


RELEASE = "R10.49.15"
MANIFEST = "e9f18202f0a6ea0c19a6b7f6a181234d1d53f95ac0f0ccd8766d6a39a0b163ad"
FOLLOWUP = "R10.49.16"
FOLLOWUP_MANIFEST = "e59e5a654a44dc0e0e634b0b50ac98005dff7d93e294b5b9c4b9cb75e76ce3c8"
GUIDED = "R10.49.17"
GUIDED_MANIFEST = "f605f28e267cd94a874359b34d2399b7f36ec06d9c45da43aa76de04c249a620"
DEMO = f"Autograde-Python-Demo-{RELEASE}-Instructor-Only.zip"
ROOM = f"room/Autograde-Field-{RELEASE}.zip"
INSTALLER = f"operations/Autograde-Python-Institution-{RELEASE}.zip"
STUDENT = "faculty/student/Autograde-Student-Bicycle.zip"
WORKSHOP = "faculty/workshop.html"
INSTRUCTOR = {
    "faculty/instructor-only/START.html": "교수자 모의 채점",
    "faculty/instructor-only/MAKE-LESSON.html": "교수자 과제 편집기",
    "faculty/instructor-only/practice.html": "자전거 대여료 실습 시연",
}
portal = reader.portal
review = reader.review


def manifest_pin(release):
    pins = {RELEASE: MANIFEST, FOLLOWUP: FOLLOWUP_MANIFEST, GUIDED: GUIDED_MANIFEST}
    require(release in pins, "지원하는 기관 평가판을 선택하세요.")
    return pins[release]


def _faculty(read, demo_path, *, guided):
    """Validate the public lab, each edition's private tools and all their packaged copies."""
    rows = []
    tools = [(STUDENT, "학생용 자전거 연습"), *INSTRUCTOR.items()]
    if guided:
        tools.append((WORKSHOP, "교수자 3분 수업 체험"))
    raw = read(demo_path, (40 if guided else 32) * MIB)
    with ZipFile(BytesIO(raw)) as demo:
        demo_pin = digest(raw)
        for path, title in tools:
            source = read(path, reader._MAX_HTML)
            require(reader._member(demo, path, reader._MAX_HTML) == source,
                    "교수자 시연 ZIP이 전달 폴더의 실습 원본과 다릅니다.")
            if path == STUDENT:
                with ZipFile(BytesIO(source)) as student:
                    require(student.namelist() == [review.PAGE], "학생용 실습 ZIP의 파일 구성을 확인하세요.")
                    page = reader._member(student, review.PAGE, reader._MAX_HTML)
                reference = review._page(page, "data")
                content = digest(page)
                rows.append(reader._row(title, path, digest(source), len(reference[0]),
                                        "학생에게 전달하는 연습 ZIP입니다.", review.PAGE, content))
                inner = path + "!/" + review.PAGE
            else:
                require(review._page(source, "runtime") == reference,
                        "교수자 도구와 학생용 실습의 실행 자료 또는 고지가 다릅니다.")
                content, inner = digest(source), path
                rows.append(reader._row(title, path, content, len(reference[0]), "교수자 전용 화면입니다."))
            rows.append(reader._row(title + " · 시연 ZIP", demo_path, demo_pin, len(reference[0]),
                                    "교수자 시연 ZIP에서 동일한 실습 파일을 확인했습니다.", inner, content))
    return rows, reference


def _room(raw, reference, room_path):
    """Compare the compressed seat template, room notices and stock lab."""
    lab = Path(portal.kit.LAB).name
    with ZipFile(BytesIO(raw)) as archive:
        screen = reader._member(archive, "START.html", reader._MAX_HTML)
        stock = reader._member(archive, lab, 8 * MIB)
    portal.kit._check_lab(stock)
    seat = reader._seat(screen)
    notices = reader._block(screen, b'<script type="application/json" id="licenses">', MIB)
    require(review._page(seat, "runtime") == reference and
            portal.kit._json(b'{"items":' + notices + b'}') == {"items": reference[0]},
            "실습실 운영 화면과 좌석 템플릿의 실행 자료 또는 고지가 다릅니다.")
    count, pin = len(reference[0]), digest(raw)
    return [
        reader._row("실습실 운영 화면", room_path, pin, count, "좌석에 전달할 고지입니다.",
                    "START.html", digest(screen)),
        reader._row("좌석 점검 템플릿", room_path, pin, count, "압축된 좌석 화면의 실행 자료를 대조했습니다.",
                    "START.html 내 좌석 템플릿", digest(seat)),
        reader._row("실습실 대조용 원본", room_path, pin, len(portal.BROWSER["NOTICES"]),
                    "서버의 기본 실습 원본과 같은 파일입니다. 학생에게 배포하지 마세요.",
                    f"{lab}!/{review.PAGE}", portal.kit.PAGE_SHA256),
    ]


def _servers(raw, reference, installer):
    rows, pin = [], digest(raw)
    with ZipFile(BytesIO(raw)) as archive:
        for edition, label in EDITIONS.items():
            path = f"{edition}/{portal.KIT_NAME}"
            page, source = portal.server_sources(reader._member(archive, path, 16 * MIB))
            prefix = path + "!/Autograde-Institution-Python/source/"
            inner = prefix + portal.kit.LAB + "!/" + review.PAGE
            record, base, assets = portal.read_runtime(page, "server", label + " 서버 템플릿", inner)
            extra = portal.NOTICES["extra_notices"]()
            require(base + extra == reference[0] and assets == reference[1],
                    "설치판의 기본 자료와 보충 고지가 학생용 실습과 다릅니다.")
            rows.append(reader._row(record["title"], installer, pin, len(base),
                                    "학생용 실습을 만들기 전의 원본입니다.", inner, record["page_sha256"]))
            rows.append(reader._row(label + " 보충 고지", installer, pin, len(extra),
                                    "서버 소스와 설치용 wheel의 보충 고지가 일치합니다.",
                                    prefix + source["wheel_file"] + "!/" + source["supplemental_file"],
                                    source["supplemental_file_sha256"]))
    return rows


def collect(folder, *, release=RELEASE):
    expected = manifest_pin(release)
    root = portal.kit.regular_path(folder)
    manifest = portal.kit._read(root / "SHA256SUMS", 16 << 10)
    require(digest(manifest) == expected, f"{release} 기관용 전달 폴더의 SHA256SUMS를 확인하세요.")
    pins = {name: pin for pin, name in (line.split("  ") for line in manifest.decode("ascii").splitlines())}

    def read(path, limit):
        data = portal.kit._read(root / path, limit)
        require(digest(data) == pins.get(path), f"{path}의 SHA-256이 다릅니다.")
        return data

    demo, room, installer = (path.replace(RELEASE, release) for path in (DEMO, ROOM, INSTALLER))
    rows, reference = _faculty(read, demo, guided=release == GUIDED)
    rows.extend(_room(read(room, 16 * MIB), reference, room))
    rows.extend(_servers(read(installer, 128 * MIB), reference, installer))
    notices, texts = portal.notice_files(reference[0])
    return rows, dict(python=portal.BROWSER["PYTHON"], notices=notices), texts
