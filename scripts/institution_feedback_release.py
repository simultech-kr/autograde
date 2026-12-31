"""Verify the complete feedback handoff before inspecting any of its packages."""
from hashlib import file_digest
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from zipfile import ZIP_STORED, ZipFile

from . import institution_feedback_browser as browser
from . import institution_inventory as inventory
from . import institution_packages as packages
from . import prepare_offline_classroom as offline
from .institution_packages import digest, require
from .mac_trial_inventory import _properties

RELEASE = browser.RELEASE
FOLLOWUP = browser.FOLLOWUP
GUIDED = browser.GUIDED
MANIFEST = browser.MANIFEST
manifest_pin = browser.manifest_pin
FILES = {
    browser.DEMO: ("demo", "교수자 시연 전용"),
    browser.STUDENT: ("student", "학생용 자전거 대여료 연습"),
    browser.ROOM: ("room", "실습실 점검 담당자용"),
    browser.INSTALLER: ("server", "기관 서버 설치용"),
    "faculty/instructor-only/Autograde-Instructor-Bicycle.zip": ("teacher", "교수자 과제 등록용 · 자전거"),
    "faculty/instructor-only/Autograde-Instructor-Python.zip": ("teacher", "교수자 과제 등록용 · Python"),
}
TEMPLATE = Path(__file__).with_name("institution_feedback_files.html")


def verify(folder, *, release=RELEASE):
    expected = manifest_pin(release)
    files = {path.replace(RELEASE, release): details for path, details in FILES.items()}
    raw = offline.local(folder / "SHA256SUMS", 16 << 10)
    require(digest(raw) == expected, "이 판의 기관 배포 원본 SHA256SUMS와 다릅니다.")
    entries = {name: pin for pin, name in (s.split("  ") for s in raw.decode("ascii").splitlines())}
    extras = {"faculty/workshop.html", "check-files.html"} if release == GUIDED else set()
    require(len(entries) == 22 + len(extras) and extras <= entries.keys()
            and {key for key in entries if key.endswith(".zip")} == files.keys(),
            "기관 배포본에 포함된 파일 종류와 개수를 확인하세요.")
    directories = {p.as_posix() for key in entries for p in Path(key).parents if p != Path(".")}
    remaining = directories | entries.keys() | {"SHA256SUMS"}
    stack = [folder]
    info = {}
    while stack:
        for item in stack.pop().iterdir():
            name = item.relative_to(folder).as_posix()
            require(name in remaining, "검수 대상 밖의 항목이 있습니다. 원본 폴더를 사용하세요.")
            remaining.remove(name)
            if name in directories:
                require(stat.S_ISDIR(item.lstat().st_mode), "전달본에 연결 폴더를 사용할 수 없습니다.")
                stack.append(item)
            elif name != "SHA256SUMS":
                with offline._input(item, 128 << 20) as stream:
                    require(file_digest(stream, "sha256").hexdigest() == entries[name],
                            "검수 대상과 파일 내용이 다릅니다.")
                    if name in files:
                        kind, label = files[name]
                        info[name] = dict(kind=kind, label=label, filename=item.name,
                                          sha256=entries[name], size=os.fstat(stream.fileno()).st_size)
    require(not remaining, "기관 전달본에서 빠진 항목이 있습니다.")
    return entries, info


def source(folder, entries, path):
    data = offline.local(folder / path, 128 << 20)
    require(digest(data) == entries[path], "검수 도중 자료가 변경되었습니다.")
    return data


def student_range(demo, student):
    """Record a slice only for this exact stored member, not arbitrary uploads."""
    with ZipFile(BytesIO(demo)) as archive:
        member = archive.getinfo(browser.STUDENT)
        require(archive.namelist().count(browser.STUDENT) == 1 and member.compress_type == ZIP_STORED
                and member.file_size == member.compress_size == len(student) and not member.flag_bits & 1,
                "교수자 ZIP의 학생용 원본을 확인하세요.")
        with archive.open(member) as stream:
            offset = archive.fp.tell()
            require(stream.read() == student and demo[offset:offset + len(student)] == student,
                    "학생용 자료와 교수자 ZIP 안의 자료가 다릅니다.")
    return offset


def files_page(items, *, release=RELEASE):
    html = TEMPLATE.read_text("utf-8")
    marker = "@ARCHIVES@"
    require(release in (RELEASE, FOLLOWUP, GUIDED) and html.count(RELEASE) == html.count(marker) == 1,
            "배포 확인 화면을 점검하세요.")
    inline = json.dumps(items, ensure_ascii=False, sort_keys=True).replace("<", r"\u003c")
    return html.replace(RELEASE, release).replace(marker, inline).encode()


def guided_files_page(stage):
    """Build inside the private staging directory from six already verified archives."""
    paths = {name.replace(RELEASE, GUIDED): role for name, role in FILES.items()}
    require({p.relative_to(stage).as_posix() for p in stage.rglob("*.zip")} == paths.keys(),
            "배포할 ZIP 여섯 개를 확인하세요.")
    items = {}
    for path, (kind, label) in paths.items():
        with offline._input(stage / path, 128 << 20) as stream:
            items[path] = dict(kind=kind, label=label, filename=Path(path).name,
                               size=os.fstat(stream.fileno()).st_size,
                               sha256=file_digest(stream, "sha256").hexdigest())
    demo = browser.DEMO.replace(RELEASE, GUIDED)
    entries = {name: item["sha256"] for name, item in items.items()}
    items[demo]["offset"] = student_range(source(stage, entries, demo),
                                         source(stage, entries, browser.STUDENT))
    return files_page(items, release=GUIDED).replace("구성 명세로 돌아가기".encode(), "수업 시연으로 돌아가기".encode())


def targets(report):
    """Only the chosen install, browser and matching Linux grader belong in each slice."""
    result = {}
    bom = inventory.sbom(report)
    for ed, title in packages.EDITIONS.items():
        for system, platform in packages.SYSTEMS.items():
            target = f"{title} · {platform}"
            arch = system.split("-")[-1]
            scopes = {target, "브라우저 실습", "Linux 채점기 · " + arch}
            rows, entries = [], []
            for item, part in zip(report["components"], bom["components"], strict=True):
                selected = sorted(scopes.intersection(item["targets"]))
                if selected:
                    rows.append(dict(item, targets=selected))
                    props = [dict(p, value=" | ".join(selected)) if p["name"] == "autograde:targets" else p
                             for p in part["properties"]]
                    entries.append(dict(part, properties=props))
            require({scope for row in rows for scope in row["targets"]} == scopes,
                    "설치판에 필요한 실습 자료 또는 채점기 구성 명세가 없습니다.")
            transfer = report["dependency_archives"][f"{ed}/{system}.zip"]
            original = bom["metadata"]
            root = dict(original["component"], name=f"Autograde Python · {target}")
            meta = dict(original, component=root, properties=original["properties"] + _properties(
                edition=ed, platform=system, transfer_sha256=transfer, grader="linux/" + arch))
            path = f"targets/{ed}/{system}/"
            result[path + "software.cdx.json"] = inventory.encode(dict(bom, metadata=meta, components=entries))
            result[path + "issues.csv"] = inventory.issues_csv(rows)
    return result


def finalize(report, files, catalog, addendum, source_reports):
    for prefix, records in (("babel/", addendum), ("browser/", source_reports)):
        require(prefix + "README.md" in records and
                all(path.startswith(prefix) and ".." not in Path(path).parts for path in records),
                "추가 근거 파일 구성을 확인하세요.")
    newer = {**targets(report), "check-files.html": files_page(catalog, release=report["release"]),
             **addendum, **source_reports}
    require(not files.keys() & newer.keys(), "기존 배포 검토 파일과 중복됩니다.")
    result = dict(files, **newer)
    del result["SHA256SUMS"]
    result["SHA256SUMS"] = inventory.checksums(result)
    return result
