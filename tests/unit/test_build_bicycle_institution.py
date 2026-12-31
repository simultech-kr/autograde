"""Exercise the two-edition delivery contract without accessing any real installation."""
import io
import json
from pathlib import Path
import re
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_bicycle_institution as release
finally:
    sys.path.pop(0)


@pytest.fixture
def sources(monkeypatch):
    base = {**release.LOCKS, **release.PERFORMANCE_BACKEND,
            **dict.fromkeys(release.PRE_TRANSFER_FILES, release.digest(b"new portal"))}
    snapshot = {**base, **dict.fromkeys(release.TRIAL_MODULES, release.digest(b"lesson"))}
    monkeypatch.setattr(release, "CANDIDATE_INPUT",
                        release.digest(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()))
    names = "\n".join(sorted(base)) + "\n"
    monkeypatch.setattr(release, "SOURCE_NAMES", release.digest(names.encode()))
    return snapshot


def test_only_approved_inventory_and_locks_are_accepted(sources):
    release.check_inventory(sources)
    for omitted in release.TRIAL_MODULES:
        with pytest.raises(ValueError, match="inventory"):
            release.check_inventory({name: sha for name, sha in sources.items() if name != omitted})
    for changed in (release.LOCKS, {**sources, "src/autograde/extra.py": "unreviewed"},
                    {**sources, "web/package-lock.json": "different"}):
        with pytest.raises(ValueError):
            release.check_inventory(changed)


def test_trial_modules_are_explicitly_staged_for_both_editions():
    assert release.TRIAL_MODULES == {
        "src/autograde/python_tariff.py",
        "src/autograde/semester_gradebook.py",
        "src/autograde/instructor_semester_gradebook.py",
        "src/autograde/assignment_transfer.py",
        "src/autograde/instructor_assignment_transfer.py",
    }
    assert release.TRIAL_MODULES.issubset(release.builder().TRIAL_FILES)


def wheel(code=b"lesson", extra=None, *, changed=release.TARIFF):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name in ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD"):
            z.writestr("school_autograde-0.1.0.dist-info/" + name, "")
        for name in sorted(release.TRIAL_MODULES):
            if name != changed or code is not None:
                z.writestr(name.removeprefix("src/"), code if name == changed else b"lesson")
        if extra:
            z.writestr(extra, b"local")
    return buffer.getvalue()


@pytest.mark.parametrize("changed", sorted(release.TRIAL_MODULES))
def test_python_files_must_match_distribution_exactly(sources, changed):
    sources = {name: sources[name] for name in release.TRIAL_MODULES}
    release.check_wheel(wheel(), sources)
    for altered in (wheel(None, changed=changed), wheel(b"old", changed=changed), wheel(extra="autograde/roster.csv")):
        with pytest.raises(ValueError, match="Wheel"):
            release.check_wheel(altered, sources)


@pytest.fixture
def synthetic(sources, monkeypatch):
    state = SimpleNamespace(wheels=dict.fromkeys(release.REQUIREMENTS, "same"), checks=[])
    snapshot = (sources, "test-commit", True)

    def build(archive, *, trial, with_google, python_lab):
        assert trial is True and with_google == (archive.name == "google.tar.gz")
        archive.parent.mkdir(exist_ok=True)
        archive.write_bytes(b"sample")

    kit = SimpleNamespace(snapshot=lambda *_: snapshot, build=build,
                          sha=lambda path: release.digest(path.read_bytes()))
    monkeypatch.setattr(release, "builder", lambda: kit)
    monkeypatch.setattr(release, "verify_archive",
                        lambda kit, archive, edition, inputs: {"wheel_sha256": state.wheels[edition]})
    monkeypatch.setattr(release, "smoke_install",
                        lambda kit, archive, edition, wheels, *, version: state.checks.append((edition, version)))
    return state


def test_identical_candidates_and_no_overwrite(synthetic, tmp_path):
    first, second = (tmp_path.resolve() / name for name in ("일반 수업", "trial"))
    report = release.build(Path("lab"), first, Path("wheels"))
    assert report["new_install_only"] is True
    guide = (first / "README.md").read_text(encoding="utf-8")
    assert report["candidate"] == "R10.49.42" and report["candidate"] in guide.splitlines()[0]
    assert "다른 수업에서 가져오기" in guide and "기존 수강생·제출물·점수·일정은 복사되지 않습니다" in guide
    assert "수강 상태 새로고침" in guide and "서버 임시본 → 자동 저장 켜기" in guide
    assert "요청이 몰려 저장을 기다릴 때" in guide
    assert f"{release.digest(guide.encode())}  README.md\n" in (first / "SHA256SUMS").read_text()
    assert synthetic.checks == [("standard", "R10.49.42"), ("google", "R10.49.42")]
    assert release.build(Path("lab"), second) == report
    assert synthetic.checks == [("standard", "R10.49.42"), ("google", "R10.49.42")]
    assert (first / "SHA256SUMS").read_bytes() == (second / "SHA256SUMS").read_bytes()
    with pytest.raises(ValueError, match="new directory"):
        release.build(Path("lab"), first)


@pytest.mark.parametrize("previous,guide_hash", [
    ("R10.49.40", "d71aa4fe7ad802c0460536e8b1fe288f1d4d5b8ed81af17a443fdb1eeac3118b"),
    ("R10.49.41", "f42fb7d4a600890f0cdd0df7772e55f225467fa53299480539afeacfbce98c5a"),
])
def test_transfer_candidate_cannot_be_relabelled(synthetic, sources, tmp_path, monkeypatch, previous, guide_hash):
    path = tmp_path.resolve() / "transfer"
    with pytest.raises(ValueError, match="Unsupported"):
        release.build(Path("lab"), path, version="R10.49.43")
    for version in ("R10.49.38", "R10.49.39"):
        with pytest.raises(ValueError, match="inventory"):
            release.build(Path("lab"), path, version=version)
    with pytest.raises(ValueError, match="issued"):
        release.build(Path("lab"), path, version=previous)
    assert not path.exists()
    sources[release.TARIFF] = release.digest(b"older valid source")
    monkeypatch.setitem(release.ISSUED_INPUTS, previous,
                        release.digest(json.dumps(sources, sort_keys=True, separators=(",", ":")).encode()))
    with pytest.raises(ValueError, match="reviewed candidate"):
        release.build(Path("lab"), path, version="R10.49.42")
    result = release.build(Path("lab"), path, Path("wheels"), version=previous)
    assert result["candidate"] == previous and result["new_install_only"]
    guide = (path / "README.md").read_bytes()
    assert release.digest(guide) == guide_hash
    assert "다른 수업에서 가져오기" in guide.decode()
    assert ("자동 저장 켜기" in guide.decode()) == (previous == "R10.49.41")
    assert synthetic.checks == [("standard", previous), ("google", previous)]


def test_transfer_candidate_rejects_unwired_portal_and_mixed_scheduler(synthetic, sources, tmp_path):
    path = tmp_path.resolve() / "mixed"
    for name, previous in release.PRE_TRANSFER_FILES.items():
        with pytest.raises(ValueError, match="Assignment transfer"):
            release.check_inventory({**sources, name: previous})
    for name in release.PERFORMANCE_BACKEND:
        with pytest.raises(ValueError, match="Grading backend"):
            release.check_inventory({**sources, name: release.digest(b"other backend")})
    sources.update(release.PRE_TRANSFER_FILES)
    with pytest.raises(ValueError, match="Assignment transfer"):
        release.build(Path("lab"), path, Path("wheels"))
    assert not path.exists() and not synthetic.checks


@pytest.mark.parametrize("version,other", [("R10.49.38", "R10.49.39"), ("R10.49.39", "R10.49.38")])
def test_issued_labels_require_all_original_inputs(version, other, sources, synthetic, tmp_path, monkeypatch):
    for name in release.TRANSFER_MODULES:
        del sources[name]
    sources.update(release.PRE_TRANSFER_FILES)
    if version == "R10.49.38":
        sources["src/autograde/fixed_stdio_grader.py"] = release.digest(b"old scheduler")
    original = release.digest(json.dumps(sources, sort_keys=True, separators=(",", ":")).encode())
    monkeypatch.setitem(release.ISSUED_INPUTS, version, original)
    path = tmp_path.resolve() / "issued"
    with pytest.raises(ValueError, match="inventory"):
        release.build(Path("lab"), path)
    with pytest.raises(ValueError, match="issued"):
        release.build(Path("lab"), path, version=other)
    for name in release.TRANSFER_MODULES:
        with pytest.raises(ValueError, match="inventory"):
            release.check_inventory({**sources, name: "unexpected"}, version=version)
    with pytest.raises(ValueError, match="issued"):
        release.check_inventory({**sources, release.TARIFF: "updated source"}, version=version)
    assert not path.exists()
    result = release.build(Path("lab"), path, Path("wheels"), version=version)
    assert result["candidate"] == version
    assert version in (path / "README.md").read_text(encoding="utf-8").splitlines()[0]
    assert "다른 수업에서 가져오기" not in (path / "README.md").read_text(encoding="utf-8")
    assert synthetic.checks == [("standard", version), ("google", version)]


def test_transfer_smoke_checks_current_modules_and_both_instructor_paths():
    exec(release.TRANSFER_SMOKE, {"Path": Path, "site": release.ROOT / "src"})


@pytest.mark.parametrize("version", ["R10.49.38", "R10.49.39", "R10.49.40", "R10.49.41"])
def test_archived_editions_keep_their_original_input_identities(version):
    folder = release.ROOT.parent / "output" / f"Autograde-Python-Institution-{version}"
    if not folder.is_dir():
        pytest.skip("Requires the corresponding offline institutional release")
    kit = release.builder()
    record = json.loads((folder / "CHECK.json").read_bytes())
    assert record["candidate"] == version
    for edition in release.REQUIREMENTS:
        archive = folder / "server" / f"{edition}.tar.gz"
        with tarfile.open(archive, "r:gz") as tar:
            inputs = json.load(tar.extractfile(f"{kit.NAME}/source/{kit.deploy.EXPORT_MANIFEST}"))
        for name in (kit.deploy.PYTHON_LAB, kit.deploy.SERVER_REQUIREMENTS, release.WHEEL):
            del inputs[name]
        release.check_inventory(inputs, version=version)
        assert release.verify_archive(kit, archive, edition, inputs) == record["editions"][edition]
        for other in set(release.VERSIONS) - {version}:
            with pytest.raises(ValueError):
                release.check_inventory(inputs, version=other)


def test_first_class_requires_enrollment_before_authoring_and_checked_web_publication():
    guide = release.README
    operator = (release.ROOT / "scripts/deploy/INSTITUTION-PYTHON.md").read_text(encoding="utf-8")
    assert "### 모의 학생 초대와 수강 확인" in operator
    assert "Python 3.12 수업 예제" not in guide + operator
    offset = 0
    for step in ("수업 운영 시작", "6단계", "준비 상태 점검", "모의 학생 초대와 수강 확인",
                 "링크만 복사", "회원가입", "이 수업 수강 신청", "발급 대기 1명", "본인 확인 코드 발급",
                 "일회용 코드 발급", "15분 안에", "계정 활성화", "입력 대기", "코드 재발급", "이용 가능 1명",
                 "Python 실습 선택", "자전거 요금 조건 바꾸기", "이 조건으로 초안 만들기",
                 "문제·일정 저장", "화면 공유를 멈추세요", "등록한 채점 ZIP 다운로드",
                 "현재 저장 버전 검증 시작", "학생 화면 미리보기", "브라우저 + IDE",
                 "연습 ZIP", "웹 공식 제출", "과제와 브라우저 실습 함께 공개",
                 "브라우저에서 실습", "예제 실행", "제출 전 확인하기", "이 코드로 공식 제출",
                 "평가 항목·수정 힌트 보기", "작성한 코드 이어서 실습", "이전 최고 60점", "엑셀 없이",
                 "분반 전체 정산", "공개 최고점", "과제별 점수와 합계", "성적표에 반영", "현재 공개본이 유지",
                 "실습 점수 반영 내역", "기존 시험·출석", "합계는 빈칸",
                 "선택 항목으로 학생 화면 미리보기", "현재 공개본과 비교", "선택 항목 학생 공개",
                 "내 점수 → 시험·출석 성적", "최신 정산에서 다시 반영", "수강생 엑셀 저장 (.xlsx)",
                 "로그아웃", "백업", "복원이 중단"):
        offset = guide.index(step, offset) + len(step)


def test_walkthrough_tariff_matches_distributed_exercise_and_answer_files():
    from autograde.instructor_student_preview import publication_controls
    from autograde.python_workshop import build_workshop

    values = re.search(r"무료 시간 `(\d+)`, 추가 단위 `(\d+)`, 단위 요금 `(\d+)`, 최대 요금 `(\d+)`",
                       release.README)
    assert values
    params = dict(zip(("free_minutes", "block_minutes", "block_fee", "fee_limit"), values.groups(), strict=True))
    lesson = build_workshop(tariff=params)
    controls = publication_controls({**lesson["document"], "latest_check": {"job_id": "sample"}})
    for label in ("브라우저 + IDE", "과제와 브라우저 실습 함께 공개"):
        assert label in controls and label in release.README
    cases = lesson["document"]["tests"]
    practice = [case for case in cases if case.get("practice")]
    assert len(practice) == 3 and all(case["public"] for case in practice)
    for case in practice:
        assert f'{int(case["input"])}분은 {int(case["output"]):,}원' in release.README
    assert lesson["document"]["negative_score"] == 60
    with zipfile.ZipFile(io.BytesIO(lesson["grading"])) as grading:
        for name in ("negative/main.py", "solution/main.py"):
            assert name in release.README
        before, after = re.search(r"`(extra_minutes // \d+)`를\s+`([^`]+)`로 고칩니다", release.README).groups()
        assert grading.read("negative/main.py").replace(before.encode(), after.encode()) == grading.read("solution/main.py")


def test_wheel_mismatch_leaves_no_partial_release(synthetic, tmp_path):
    synthetic.wheels["google"] = "changed"
    with pytest.raises(ValueError, match="wheel differs"):
        release.build(Path("lab"), tmp_path.resolve() / "trial")
    assert not list(tmp_path.iterdir())


def test_failed_clean_install_leaves_no_partial_release(synthetic, tmp_path, monkeypatch):
    def stop(kit, archive, edition, wheels, *, version):
        if edition == "google":
            raise ValueError("missing dependency")
    monkeypatch.setattr(release, "smoke_install", stop)
    with pytest.raises(ValueError, match="missing dependency"):
        release.build(Path("lab"), tmp_path.resolve() / "trial", Path("wheels"))
    assert not list(tmp_path.iterdir())
