"""Exercise the institution handoff with tiny archives and no customer data."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_handoff as bundle
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
base = bundle.base
LAB = bundle.reference.LAB


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return json.dumps(obj, sort_keys=True).encode()


def zipped(files):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buf.getvalue()


def sample(release, *, change=""):
    metadata = b"Name: school-autograde\nVersion: 0.1.0\n"
    if change == "metadata":
        metadata += b"Requires-Dist: unexpected==0\n"
    # Allow a new README while binding the installed first-party metadata.
    metadata += b"\n" + release.encode()
    wheel = {"school_autograde-0.1.0.dist-info/METADATA": metadata}
    if change == "license":
        wheel["school_autograde-0.1.0.dist-info/licenses/LICENSE"] = b"other"
    files = {name: (name + ("!" if name == change else "")).encode() for name in bundle.FIXED}
    files["release/kit.whl"] = zipped(wheel)
    manifest = encoded({name: digest(raw) for name, raw in files.items()})
    count = len(files)
    commit = ("a" if release == base.RELEASE else "b") * 40
    receipt = dict(schema="autograde.python-installation.v1", manifest_sha256=digest(manifest),
                   source_commit=commit, source_files=count, trial=False, production_approved=False,
                   modified=False, wheel_sha256=digest(files["release/kit.whl"]),
                   requirements_sha256=digest(files["release/server-requirements.txt"]))
    entries = {"source/" + key: value for key, value in files.items()}
    entries.update({"RELEASE.json": encoded(receipt), "source/.autograde-source-manifest.json": manifest,
                    "START-HERE.md": release.encode()})
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for name, data in entries.items():
            info = tarfile.TarInfo("Autograde-Institution-Python/" + name)
            info.size = len(data)
            archive.addfile(info, BytesIO(data))
    raw = buf.getvalue()
    inventory = dict(schema="autograde.installation-review.v1", release=release, passed=True,
                     changed_sources=[], source_count=count, source_commit=commit, kit_sha256=digest(raw),
                     production_approved=False, trial=False,
                     practice_lab=dict(matched=True, expected_sha256=digest(LAB.encode()),
                                       expected_page_sha256=bundle.reference.PAGE_SHA256),
                     components=[dict(name="school-autograde", status="present", first_party=True,
                                      manifest_sha256=digest(metadata)),
                                 dict(name="next", version="16.4.6", first_party=False, status="present")])
    return raw, inventory


def inspection(folder, record):
    files = {"index.html": b"example", "inventory.json": encoded(record)}
    if record["passed"]:
        files["components.cdx.json"] = b"{}"
    checks = "".join(f"{digest(data)}  {name}\n" for name, data in files.items()).encode()
    folder.mkdir()
    for name, data in {**files, "SHA256SUMS": checks}.items():
        (folder / name).write_bytes(data)
    return digest(checks)


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    old, previous = sample(base.RELEASE)
    kit, current = sample(bundle.RELEASE)
    grader = zipped({"README.md": b"grader"})
    station = zipped({"station_runner.py": f"SOURCE_SHA256 = '{digest(bundle.RUNNER_SOURCE.encode())}'\n".encode(),
                      "portal_station_browser.py": bundle.STUDENT_SAMPLE.encode()})
    monkeypatch.setattr(bundle.reference, "LAB_SHA256", digest(LAB.encode()))
    monkeypatch.setitem(base.PINS, base.KIT, digest(old))
    notice = "notices/origins/example.txt"
    component = dict(group="web", name="next", version="16.4.6", path="node_modules/next", status="checked",
                     comparison=dict(kind="copy", commit="", summary="same", remaining="review"),
                     upstream=[notice], origins={notice: "example"}, notices=[])
    report = dict(release=base.RELEASE, host="macOS-arm64", image_platform="linux/arm64",
                  grader_python="3.12.14", public_python="3.12.7", grader_sha256=digest(grader),
                  kit_sha256=digest(old), production_approved=False, license_review_complete=False,
                  origins_review=dict(publisher_signed=False), components=[component], limits=[],
                  files={notice: digest(b"notice")})
    members = {base.KIT: old, base.GRADER: grader, "review.json": encoded(report), notice: b"notice",
               "installed/inventory.json": encoded(previous), "never-include.txt": b"old"}
    prior = root / "prior.zip"
    prior.write_bytes(zipped({base.NAME + "-review2/" + k: v for k, v in members.items()}))
    monkeypatch.setattr(bundle, "PRIOR", digest(prior.read_bytes()))
    for name, data in {base.KIT: kit, base.GRADER: grader, base.INSPECTOR: b"inspect",
                       base.RUNNER: b"runner", bundle.STATION: station}.items():
        monkeypatch.setitem(bundle.PINS, name, digest(data))
        if name != base.GRADER:
            (root / name).write_bytes(data)
    for group in ("installed", "restored"):
        monkeypatch.setattr(bundle, "INSTALLED", inspection(root / group, current))
    drift = dict(current, passed=False, changed_sources=["src/autograde/python_faculty.py"])
    monkeypatch.setattr(bundle, "CHANGED", inspection(root / "differences", drift))
    return dict(release=root, prior=prior, station=root / bundle.STATION, reports=root)


@pytest.mark.parametrize(("profile", "flag", "transition"), [
    ("DRAFT", "draft_editor", "faculty-draft-r10.35-r10.36"),
    ("STOP", "verified_stop", "portal-drain-r10.36-r10.37"),
    ("STUDIO", "faculty_studio", "faculty-studio-r10.37-r10.38"),
    ("CHECK", "semester_check", "semester-check-r10.38-r10.39"),
    ("RECOVERY", "receipt_recovery", "receipt-recovery-r10.39-r10.40"),
    ("RESUME", "resume_practice", "resume-practice-r10.40-r10.41"),
    ("CAFE", "cafe_review", "cafe-review-r10.41-r10.42"),
])
def test_draft_release_requires_its_own_kit_reports_and_upgrade_guide(
        delivery, monkeypatch, profile, flag, transition):
    folder = delivery["release"]
    name = getattr(bundle, profile + "_NAME")
    release = getattr(bundle, profile + "_RELEASE")
    output = folder / (name + ".zip")
    options = {flag: True}
    # A new label must not turn the old installer into the new release.
    with pytest.raises(ValueError):
        bundle.build(output, **delivery)
    with pytest.raises(ValueError):
        bundle.build(output, **options, **delivery)
    flags = {"draft_editor", "verified_stop", "faculty_studio", "semester_check", "receipt_recovery", "resume_practice", "cafe_review"}
    for other in flags - {flag}:
        with pytest.raises(ValueError, match="하나만"):
            bundle.build(output, **options, **{other: True}, **delivery)
    kit, current = sample(release)
    monkeypatch.setattr(bundle, profile + "_PINS", {**bundle.PINS, base.KIT: digest(kit)})
    (folder / base.KIT).write_bytes(kit)
    with pytest.raises(ValueError):
        bundle.build(output, **options, **delivery)
    assert not output.exists()
    folder = folder / "draft-records"
    folder.mkdir()
    delivery["reports"] = folder
    for group in ("installed", "restored"):
        monkeypatch.setattr(bundle, profile + "_INSTALLED", inspection(folder / group, current))
    drift = dict(current, passed=False, changed_sources=["src/autograde/workshops/faculty/author_draft.js"])
    monkeypatch.setattr(bundle, profile + "_CHANGED", inspection(folder / "differences", drift))
    result = bundle.build(output, **options, **delivery)
    with zipfile.ZipFile(output) as archive:
        prefix = name + "/"
        info = json.loads(archive.read(prefix + "review.json"))
        page = archive.read(prefix + "START.html").decode()
        guide = archive.read(prefix + "INSTALL.md").decode()
        assert info["installed_report_sha256"] == digest(archive.read(prefix + "installed/SHA256SUMS"))
        assert info["drift_report_sha256"] == digest(archive.read(prefix + "differences/SHA256SUMS"))
        assert info["runner_sha256"] == digest(archive.read(prefix + base.RUNNER))
        assert info["inspector_sha256"] == digest(archive.read(prefix + base.INSPECTOR))
    assert info["kit_sha256"] == digest(kit) and info["release"] == release
    assert info["source_commit"] == current["source_commit"] and info["source_count"] == current["source_count"]
    assert guide.endswith(release)
    assert 'id="upgrade"' in page and transition in page
    assert "작업본 열기" in page and "rollback-plan" in page
    if profile in ("STOP", "STUDIO", "CHECK", "RECOVERY", "RESUME", "CAFE"):
        assert all(key in page for key in ("portal_shutdown", "clean", "logs/portal.log"))
    if profile in ("STUDIO", "CHECK", "RECOVERY", "RESUME", "CAFE"):
        assert 'id="faculty-studio"' in page
        assert "모의 채점 편집기 받기" in page and "Python 과제 편집기 받기" in page
        assert "MAKE-LESSON.html" in page and "세 코드 실행" in page and "학생용 연습 ZIP" in page
        assert "정답과 비공개 테스트" in page
        if profile in ("CHECK", "RECOVERY", "RESUME", "CAFE"):
            previous = {"CHECK": "R10.38", "RECOVERY": "R10.39", "RESUME": "R10.40", "CAFE": "R10.41"}[profile]
            suffix = "으로" if profile == "RESUME" else "로"
            assert f"먼저 {previous}{suffix} 갱신" in page and 'id="semester-check"' in page
            assert "check.html" in page and "2,000건" in page
            assert f"{release} 설치 안내" in page and guide.startswith(f"# {release} 설치 안내 보충")
            assert transition in guide
        else:
            assert "먼저 R10.37로 갱신" in page and 'id="semester-check"' not in page
    else:
        assert 'id="faculty-studio"' not in page and "MAKE-LESSON.html" not in page
    if profile in ("RECOVERY", "RESUME", "CAFE"):
        assert 'id="receipt-recovery"' in page and f"기존 {previous} 서버" in page
        supplement, separator, original = guide.partition("\n---\n")
        assert separator and "START-HERE.md" in original and original.strip().endswith(release)
        for text in (page, supplement):
            for phrase in ("학생 안내", "실습 상태 확인", "실습 설정 열기", "연습 ZIP 배포", "웹 공식 제출",
                           "BOM", "LF", "UTF-8 기준 32 KiB", "과제 목록", "접수번호", "자동으로 조회",
                           "점수와 이전 최고점 보기", "접수번호만 조회", f"{previous}{suffix} 복귀",
                           "데이터베이스 형식과 프록시 설정", "portal_shutdown", "clean", "logs/portal.log",
                           "백업", "rollback-plan", "학기 과제 정산", "check.html"):
                assert phrase in text
            assert "semester-check-r10.38-r10.39" not in text and f"{previous} 설치 안내" not in text
            if profile in ("RESUME", "CAFE"):
                assert 'id="resume-practice"' in page and "receipt-recovery-r10.39-r10.40" not in text
                for phrase in ("웹에서 공식 제출", "웹에서 다시 제출", "main.py", "선택한 파일로 실습", "취소",
                               "작성한 코드를 파일 내용으로 바꾸기", "제출 전 확인하기", "다시 확인",
                               "이 코드로 공식 제출", "공용 PC", "학생용 과제 ZIP", "고지 문서",
                               "R10.40의 9개", "R10.41의 14개"):
                    assert phrase in text, phrase
            else:
                assert "상태 새로고침" in text
        for phrase in ("compatibility.reviewed_transition", "조회 요청(GET)만 재시도", "제출(POST)은 반복하지",
                       "nginx-autograde-portal.conf.example", "semester-results", "grades.csv", "submissions.zip",
                       "120초", "실제 학생 자료"):
            assert phrase in supplement
    else:
        assert 'id="receipt-recovery"' not in page and "R10.40" not in page + guide
    if profile == "CAFE":
        assert 'id="cafe-review"' in page and "기존 R10.41 서버" in page
        for text in (page, supplement):
            for term in ("캠퍼스 카페 실습 3회", "02 초안 만들기", "직전 제출과 코드 비교",
                         "새로 통과 2개", "개인용 Mac 시연 앱", "R10.41로 복귀"):
                assert term in text, term
    else:
        assert 'id="cafe-review"' not in page and "R10.42" not in page + guide
    if profile not in ("RESUME", "CAFE"):
        assert 'id="resume-practice"' not in page and "R10.41" not in page + guide
    assert result["production_approved"] is False


def test_deliverable_is_reproducible_scoped_and_includes_station(delivery):
    folder = delivery["release"]
    path = folder / (bundle.NAME + ".zip")
    other = folder / "copy" / path.name
    other.parent.mkdir()
    result = bundle.build(path, **delivery)
    assert bundle.build(other, **delivery) == result
    assert path.read_bytes() == other.read_bytes() and result["sha256"] == digest(path.read_bytes())
    with pytest.raises(ValueError):
        bundle.build(path)
    with zipfile.ZipFile(path) as archive:
        files = {n.removeprefix(bundle.NAME + "/"): archive.read(n) for n in archive.namelist()}
    assert {"never-include.txt", "prior.zip"}.isdisjoint(files)
    lines = files.pop("SHA256SUMS").decode().splitlines()
    assert lines == [f"{digest(data)}  {name}" for name, data in sorted(files.items())]
    assert all(digest(files[name]) == pin for name, pin in bundle.PINS.items())
    assert files["INSTALL.md"].endswith(bundle.RELEASE.encode())
    assert "components.cdx.json" not in files and "installed/components.cdx.json" in files
    assert "differences/inventory.json" in files and files["notices/origins/example.txt"] == b"notice"
    report = json.loads(files["review.json"])
    assert report["release"] == bundle.RELEASE and report["station_compatibility"] == base.RELEASE
    assert report["reused_material"]["review2_sha256"] == bundle.PRIOR
    for record in (report, result):
        assert record["evaluation_only"] is True
        assert record["production_approved"] is record["publisher_signed"] is record["license_review_complete"] is False
    page = files["START.html"].decode()
    assert 'id="upgrade"' not in page and 'id="faculty-studio"' not in page
    assert "점검 도구 5개" in page and "--lab Autograde-Python-Lab.zip" in page and bundle.STUDENT_SAMPLE in page
    assert f'href="{bundle.STATION}"' in page and bundle.PINS[bundle.STATION] in page
    del report["station_sha256"]
    old_page = base.portal_handoff_page.render(report).decode()
    assert "점검 도구 4개" in old_page and bundle.STATION not in old_page


@pytest.mark.parametrize("change", [*bundle.FIXED, "metadata", "license", "component", "first-party"])
def test_reuse_refuses_manifested_drift(delivery, change):
    kit, inventory = sample(bundle.RELEASE, change=change)
    if change == "component":
        inventory["components"][1]["version"] = "other"
    if change == "first-party":
        inventory["components"][0]["manifest_sha256"] = "a" * 64
    with pytest.raises(ValueError):
        bundle._reuse(delivery["prior"], kit, inventory)


@pytest.mark.parametrize("name", [
    "prior.zip", bundle.STATION, base.KIT, base.RUNNER, base.INSPECTOR, "installed/components.cdx.json",
    "differences/inventory.json", "restored/index.html", "restored/SHA256SUMS",
])
def test_changed_input_blocks_publication(delivery, name):
    path = delivery["release"] / name
    path.write_bytes(b"changed")
    target = delivery["release"] / (bundle.NAME + ".zip")
    with pytest.raises(ValueError):
        bundle.build(target, **delivery)
    assert not target.exists()
