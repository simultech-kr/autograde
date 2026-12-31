"""Offline, hash-only evidence for adjacent reviewed school-autograde wheels.

Read authenticated archives as data. Never import the inspected code, install a wheel,
or treat a matching version, bundled source or declared commit as proof of authorship.
"""
from email.parser import BytesHeaderParser
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
import tomllib
from zipfile import ZipFile

from scripts.build_compact_portal import sums
from scripts.institution_packages import _inspect_wheel, digest, require
from scripts.institution_wheel_lineage import _contents
from scripts.portal_components import evidence as ev
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog, intake, notices


NAME, VERSION = "school-autograde", "0.1.0"
WHEEL = "source/release/school_autograde-0.1.0-py3-none-any.whl"
INFO = "school_autograde-0.1.0.dist-info/"
MANIFEST = "source/.autograde-source-manifest.json"
SOURCE = "source/src/"
ROOT = "Autograde-Institution-Python/"
# An adjacent review explicitly allows each changed and new program member.
# No removals or dependency changes. In .57 the long description gains one logout instruction.
CHANGES = {
    54: ({"autograde/instructor_browser.py", "autograde/web_tokens.css"}, set()),
    55: ({"autograde/instructor_account_web.py", "autograde/instructor_navigation.py",
          "autograde/instructor_sessions.py", "autograde/operations_portal.py", "autograde/platform_http.py"},
         {"autograde/instructor_account_history.py"}),
    56: ({"autograde/instructor_assignment_catalog.py", "autograde/instructor_course_start.py",
          "autograde/instructor_portal.py", "autograde/instructor_web.py",
          "autograde/student_membership_api.py", "autograde/student_registration.py",
          "autograde/student_registration_web.py"}, set()),
    57: ({"autograde/instructor_account_web.py", "autograde/instructor_browser.py",
          "autograde/instructor_identity.py", "autograde/instructor_navigation.py",
          "autograde/instructor_portal.py", "autograde/instructor_sessions.py",
          "autograde/instructor_web.py", "autograde/instructor_web_api.py",
          "autograde/platform_http.py", "autograde/web_theme.py", "autograde/web_tokens.css"},
         {"autograde/instructor_seat.js"}),
    58: ({"autograde/instructor_browser.py", "autograde/instructor_web.py", "autograde/operations.py",
          "autograde/operations_cli.py", "autograde/operations_readiness.py",
          "autograde/operations_readiness_browser.py", "autograde/operations_seats_browser.py",
          "autograde/operations_web.py", "autograde/platform_http.py", "autograde/platform_portal.py",
          "autograde/student_browser.py", "autograde/student_exam_portal.py",
          "autograde/student_material_portal.py", "autograde/student_portal.py",
          "autograde/student_portal_view.py", "autograde/student_privacy_web.py",
          "autograde/student_registration_web.py"},
         {"autograde/operations_live_browser.py", "autograde/operations_live_view.py"}),
    59: ({"autograde/operations_live_browser.py", "autograde/operations_live_view.py",
          "autograde/student_portal_data.py"}, set()),
    60: ({"autograde/backup_health.py", "autograde/backup_integrity.py", "autograde/course_runtime.py",
          "autograde/deployment_backup.py", "autograde/fixed_stdio_grader.py", "autograde/instructor_design.py",
          "autograde/instructor_navigation.py", "autograde/instructor_portal.py", "autograde/instructor_web.py",
          "autograde/instructor_web_api.py", "autograde/operations.py", "autograde/operations_cli.py",
          "autograde/operations_live_browser.py", "autograde/operations_live_view.py",
          "autograde/operations_readiness.py", "autograde/platform_portal.py", "autograde/restore_students.py",
          "autograde/student_exam_portal.py", "autograde/student_material_portal.py",
          "autograde/student_membership_api.py", "autograde/student_portal.py", "autograde/student_portal_api.py",
          "autograde/student_privacy_web.py", "autograde/student_registration_web.py",
          "autograde/student_workbench_api.py"},
         {"autograde/backup_reports.py", "autograde/recovery_report.py", "autograde/restore_counts.py"}),
    61: ({"autograde/backup_health.py", "autograde/backup_integrity.py", "autograde/course_admin.py",
          "autograde/course_labels.py", "autograde/deployment_backup.py",
          "autograde/fixed_stdio_container_driver.py", "autograde/fixed_stdio_grader.py",
          "autograde/google_classroom_web.py", "autograde/instructor_account_web.py",
          "autograde/instructor_course_start.py", "autograde/instructor_design.py",
          "autograde/instructor_students.py", "autograde/instructor_web.py",
          "autograde/learning_checkpoints.py", "autograde/operations_cli.py",
          "autograde/operations_live_browser.py", "autograde/operations_live_view.py",
          "autograde/operations_readiness.py", "autograde/platform_http.py",
          "autograde/recovery_report.py", "autograde/student_registration_web.py", "autograde/web_theme.py"},
         {"autograde/backup_checkpoints.py", "autograde/backup_extensions.py",
          "autograde/backup_ide_health.py", "autograde/instructor_course_opening.py"}),
}


def _review(media, board, pins):
    with ev.pinned(media / board.review / (board.review + ".zip"), board.review_sha256, 4 << 20) as review:
        index = json.loads(review.read("index.json"))
        row, = (r for r in index["rows"] if r["id"] == ev.SERVER)
        case = json.loads(review.read(row["path"]))
        metadata = review.read("current/server-METADATA.txt")
    require(index["release"] == case["release"] == board.version and case["item"] == row
            and (row["title"], row["version"], row["sha256"]) == (NAME, VERSION, board.release.WHEEL)
            and row["sources"] == ["current/server-METADATA.txt"] and row["update"] is True
            and row["targets"] == [f"{ed}/{target}" for ed in intake.EDITIONS for target in intake.TARGETS]
            and case["evidence"] == dict(kind="server-wheel", path=WHEEL, version_source="METADATA",
                                         sha256=board.release.WHEEL)
            and {r["file"]: r["sha256"] for r in [*index["profiles"], index["update"]]} == pins
            and all(index[k] is v for k, v in notices.FLAGS.items()), "자체 서버 검토 자료와 배포 대상이 다릅니다.")
    return metadata


def _installation(media, board, pins, inner_pins, ed, target, program):
    name = catalog.install(ed, target, board.number)
    inner = f"Autograde-Compact-{ed}-{target}.zip"
    with ev.original(media, name, pins, board.number) as outer:
        compact = outer.read(inner)
    require(digest(compact) == inner_pins[inner], "내부 설치 ZIP의 지문이 다릅니다.")
    with ZipFile(BytesIO(compact)) as kit:
        manifest = json.loads(kit.read("manifest.json"))
        # Compare the actual bytes before reusing the updater's in-memory TAR inspection.
        require((manifest["release"], manifest["edition"], manifest["target"]) == (board.version, ed, target)
                and manifest["wheel_sha256"] == board.release.WHEEL
                and manifest["files"]["server.tar.gz"] == dict(sha256=board.release.ARCHIVES[ed], size=len(program))
                and kit.read("server.tar.gz") == program, "설치본과 갱신본의 서버가 다릅니다.")
    return dict(file=name, sha256=pins[name], inner=inner, inner_sha256=inner_pins[inner],
                server_sha256=board.release.ARCHIVES[ed])


def _server(program, board, ed):
    require(digest(program) == board.release.ARCHIVES[ed], "갱신본의 서버 지문이 다릅니다.")
    files = {}
    with tarfile.open(fileobj=BytesIO(program), mode="r|gz") as archive:
        for member in archive:
            name = member.name.removeprefix(ROOT)
            require(member.name != name and member.isfile() and member.size <= 8 << 20 and name not in files
                    and all(p not in ("", ".", "..") for p in name.split("/")), "서버 내부 파일을 확인하세요.")
            files[name] = archive.extractfile(member).read()
    listing = files.pop("SHA256SUMS")
    pins = {k: digest(v) for k, v in files.items()}
    require(sums(pins) == listing, "서버 내부 파일의 SHA-256 목록이 다릅니다.")
    source = json.loads(files[MANIFEST])
    release = json.loads(files["RELEASE.json"])
    require(release["schema"] == "autograde.python-installation.v1" and release["production_approved"] is False
            and release["trial"] is True and release["modified"] is True
            and release.get("google_client_available", False) is (ed == "google")
            and release["source_files"] == len(source) and release["manifest_sha256"] == pins[MANIFEST]
            and release["wheel_sha256"] == pins[WHEEL] == board.release.WHEEL
            and release["requirements_sha256"] == pins["source/release/server-requirements.txt"]
            and all(pins.get("source/" + key) == pin for key, pin in source.items())
            and [k for k in files if k.endswith(".whl")] == [WHEEL]
            and all(k.removeprefix("source/") in source for k in files if k.startswith(SOURCE) or k in
                    (WHEEL, "source/README.md", "source/pyproject.toml")), "서버 원본 목록과 wheel이 다릅니다.")
    return files, dict(member=f"server/{ed}.tar.gz", sha256=board.release.ARCHIVES[ed],
                       release_sha256=pins["RELEASE.json"], declared_source_commit=release["source_commit"],
                       modified=release["modified"], manifest_sha256=pins[MANIFEST], source_files=len(source),
                       sums_sha256=digest(listing), verified_files=len(files))


def _project(files, members, metadata):
    project = tomllib.loads(files["source/pyproject.toml"].decode())["project"]
    headers = BytesHeaderParser().parsebytes(metadata)
    wheel = BytesHeaderParser().parsebytes(members[INFO + "WHEEL"])
    entries = "[console_scripts]\n" + "".join(f"{k} = {v}\n" for k, v in sorted(project["scripts"].items()))
    require(members[INFO + "METADATA"] == metadata
            and headers["Name"] == project["name"] == NAME and headers["Version"] == project["version"] == VERSION
            and headers["Requires-Python"] == project["requires-python"] and headers["Summary"] == project["description"]
            and project["readme"] == "README.md" and metadata.partition(b"\n\n")[2] == files["source/README.md"]
            and wheel.get_all("Tag") == ["py3-none-any"] and wheel["Root-Is-Purelib"] == "true"
            and members[INFO + "top_level.txt"] == b"autograde\n"
            and members[INFO + "entry_points.txt"] == entries.encode(), "서버 wheel 메타데이터와 프로젝트가 다릅니다.")

    # Only this release's simple requirements. Setuptools sorts comma-separated bounds.
    def spec(text):
        match = re.fullmatch(r"([a-z0-9.\[\]-]+)([<>=0-9.,]*)", text)
        require(match is not None, "고정된 프로젝트 의존성의 형식을 확인하세요.")
        name, bounds = match.groups()
        return name + ",".join(sorted(bounds.split(",")))

    extra = project["optional-dependencies"]
    deps = [spec(text) for text in project["dependencies"]]
    deps.extend(f'{spec(text)}; extra == "{key}"' for key, items in extra.items() for text in items)
    require(sorted(headers.get_all("Provides-Extra")) == sorted(extra)
            and sorted(headers.get_all("Requires-Dist")) == sorted(deps), "서버 wheel 의존성 선언이 다릅니다.")
    return dict(metadata_sha256=digest(metadata), pyproject_sha256=digest(files["source/pyproject.toml"]),
                readme_sha256=digest(files["source/README.md"]), entry_points=len(project["scripts"]),
                declared_dependencies=len(deps), tag="py3-none-any")


def _wheel(files, metadata):
    raw = files[WHEEL]
    members = _contents(raw, INFO)  # Includes RECORD row coverage, sizes, hashes and the unsigned self-row.
    (row,), texts = _inspect_wheel(Path(WHEEL).name, raw, local=True)
    require(not row["declared"] and not texts and not row["notices"], "자체 서버 wheel의 고지 범위가 달라졌습니다.")
    payload = {k: v for k, v in members.items() if not k.startswith(INFO)}
    source = {k.removeprefix(SOURCE): v for k, v in files.items() if k.startswith(SOURCE + "autograde/")}
    require(payload and source == payload, "wheel과 동봉된 서버 소스가 다릅니다.")
    details = _project(files, members, metadata)
    details.update(member=WHEEL, sha256=digest(raw), member_sha256={k: digest(v) for k, v in sorted(members.items())},
                   record_sha256=digest(members[INFO + "RECORD"]), record_verified_files=len(members) - 1,
                   matched_source_files=len(payload), source_prefix=SOURCE, license_declared=False,
                   bundled_license_files=0)
    return details


def _release(media, board):
    pins = catalog.expected(board.number)
    listing = catalog.reference(f"compact{board.number}/SHA256SUMS").decode("ascii")
    inner_pins = {name: pin for pin, name in (line.split("  ") for line in listing.splitlines())}
    metadata = _review(media, board, pins)
    update = board.release.UPDATE
    installers, servers, wheels = {}, {}, []
    with ev.original(media, update, pins, board.number) as kit:
        for ed in intake.EDITIONS:
            program = kit.read(f"server/{ed}.tar.gz")
            files, servers[ed] = _server(program, board, ed)
            wheels.append(_wheel(files, metadata))
            for target in intake.TARGETS:
                installers[f"{ed}/{target}"] = _installation(media, board, pins, inner_pins, ed, target, program)
    require(wheels[0] == wheels[1], "표준판과 Google 연동판의 자체 서버 wheel이 다릅니다.")
    return dict(review_sha256=board.review_sha256, installers=installers, wheel=wheels[0],
                update=dict(file=update, sha256=pins[update], servers=servers))


def collect(media: Path, *, number=54) -> dict:
    """Return a JSON-compatible attachment. Compare actual adjacent kits, not the older board's reference."""
    require(type(number) is int and number in CHANGES, "자체 서버 변경 대조를 지원하는 판을 선택하세요.")
    before, after = for_number(number - 1), for_number(number)
    old, new = _release(media, before), _release(media, after)
    prior, current = old["wheel"], new["wheel"]
    a, b = prior["member_sha256"], current["member_sha256"]
    changed = {k: dict(previous_sha256=a[k], sha256=b[k]) for k in sorted(a.keys() & b.keys()) if a[k] != b[k]}
    expected, additions = CHANGES[number]
    added, removed = b.keys() - a.keys(), a.keys() - b.keys()
    info = {INFO + "RECORD"}
    same_metadata = prior["metadata_sha256"] == current["metadata_sha256"]
    if number == 57:
        # Verify every header as well as the exact change to the README body.
        old_meta, new_meta = (_review(media, board, catalog.expected(board.number)) for board in (before, after))
        instruction = ("- 개인 교수자 계정으로 공용 PC를 이용했다면 변경 사항을 저장하고 **계정·포털 → 로그아웃**을 누릅니다. "
                       "다시 로그인해야 하는지 확인한 뒤 모든 탭을 닫습니다.\n").encode()
        require(new_meta.count(instruction) == 1 and new_meta.replace(instruction, b"") == old_meta
                and new_meta.partition(b"\n\n")[0] == old_meta.partition(b"\n\n")[0],
                "서버의 설치 안내와 메타데이터 변경을 확인하세요.")
        info.add(INFO + "METADATA")
    require(prior["sha256"] != current["sha256"] and same_metadata == (number != 57)
            and changed.keys() == expected | info and added == additions and not removed,
            "인접 판의 자체 서버 wheel 변경 범위를 확인하세요.")
    comparison = dict(same_version=True, same_metadata=same_metadata, unchanged_members=len(a.keys() & b.keys()) - len(changed),
                      added_members=sorted(added), removed_members=sorted(removed),
                      changed_payload_members={k: v for k, v in changed.items() if not k.startswith(INFO)},
                      changed_metadata_members={k: v for k, v in changed.items() if k.startswith(INFO)})
    return dict(schema="autograde.first-party-wheel.v1", id=ev.SERVER, name=NAME, version=VERSION,
                release=after.version, previous_release=before.version, wheel_sha256=current["sha256"],
                previous_wheel_sha256=prior["sha256"], releases={before.version: old, after.version: new},
                comparison=comparison, producer_build_attested=False, ownership_verified=False,
                **notices.FLAGS)
