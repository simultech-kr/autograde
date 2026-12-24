"""Synthetic teacher preview and public practice material, with no publisher key."""
import base64
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_portal_delivery as desk
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Packaging runs on the institution build host")


def packed(files):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return raw.getvalue()


@pytest.fixture
def before_draft_release(monkeypatch):
    # Exercise registration in isolation, including once the real ZIP is pinned.
    for key in ("RELEASES", "PREVIEWS", "_UBUNTU_HOSTS"):
        monkeypatch.setattr(desk, key, {k: v for k, v in getattr(desk, key).items()
                                      if not k.startswith("R10.35.2")})


@pytest.mark.parametrize("size,digest", [(0, "a" * 64), (-1, "a" * 64), (True, "a" * 64),
                                         (100, "a" * 63), (100, "invalid"), (100, None)])
def test_invalid_draft_pins_do_not_enable_any_delivery(before_draft_release, size, digest):
    with pytest.raises(ValueError):
        desk.register_draft_release(size, digest)
    for data in (desk.RELEASES, desk.PREVIEWS, desk._UBUNTU_HOSTS):
        assert not any(k.startswith("R10.35.2") for k in data)


@pytest.mark.parametrize("base,suffix,cpu,host", [
    ("R10.35.1", "", "arm64", "Apple Silicon Mac"),
    (desk.UBUNTU, "-ubuntu-arm64", "aarch64", "Ubuntu 24.04 LTS ARM64"),
    (desk.UBUNTU_AMD64, "-ubuntu-amd64", "x86_64", "Ubuntu 24.04 LTS x86-64 (amd64)"),
])
def test_draft_zip_keeps_prior_delivery_and_selects_correct_server(
        before_draft_release, tmp_path, monkeypatch, base, suffix, cpu, host):
    prior = desk.RELEASES[base]
    public = packed({"Autograde-Python-Lab.html": b"student practice"})
    files = dict.fromkeys(desk.PREVIEWS[base], b"original")
    files["student/" + prior["student"][0]] = public
    old, server = packed(files), ("install " + cpu).encode()
    for role, body in (("instructor", old), ("institution", server), ("student", public)):
        name = prior[role][0]
        monkeypatch.setitem(prior, role, (name, len(body), sha256(body).hexdigest()))
        if role != "student":
            (tmp_path / name).write_bytes(body)
    old_path, it = (tmp_path / prior[key][0] for key in ("instructor", "institution"))
    old_output = tmp_path / "prior"
    original = desk.build(old_path, it, old_output, server_uname=cpu)

    files["MAKE-LESSON.html"] = b"private draft editor"
    current = packed(files)
    teacher = tmp_path / "Autograde-Python-Demo-R10.35.2.zip"
    teacher.write_bytes(current)
    output = tmp_path / "new"
    with pytest.raises(ValueError):
        desk.build(teacher, it, output, server_uname=cpu)
    desk.register_draft_release(len(current), sha256(current).hexdigest())
    with pytest.raises(ValueError):
        desk.register_draft_release(len(old), sha256(old).hexdigest())
    release = "R10.35.2" + suffix
    assert desk.PREVIEWS[release] == desk.PREVIEWS[base]
    assert desk.PREVIEWS[release] is not desk.PREVIEWS[base]
    assert all(desk.RELEASES[release][k] == prior[k] for k in ("student", "institution"))
    assert desk.check(old_output, server_uname=cpu) == original
    for wrong in {"x86_64", "arm64", "aarch64"} - {cpu}:
        with pytest.raises(ValueError, match="uname -m"):
            desk.build(teacher, it, output, server_uname=wrong)
    assert not output.exists()
    result = desk.build(teacher, it, output, server_uname=cpu)
    assert desk.check(output, server_uname=cpu) == result
    assert result["release"] == release and result["files"] == 29
    assert result["manifest_sha256"] != original["manifest_sha256"]
    assert (output / "student" / prior["student"][0]).read_bytes() == public
    assert (output / "institution" / it.name).read_bytes() == server
    assert (output / "preview/MAKE-LESSON.html").read_bytes() == b"private draft editor"
    manifest = (output / "verification/delivery.json").read_bytes()
    entry = desk.verifier.CLI["_select"](manifest, teacher.name, "instructor")
    assert entry["release"] == release and entry["sha256"] == sha256(current).hexdigest()
    for name in ("START.html", "verification/VERIFY.html"):
        text = (output / name).read_text(encoding="utf-8")
        assert host in text and it.name in text
        assert (teacher.name if name == "START.html" else base64.b64encode(manifest).decode()) in text
        assert ("check-ubuntu.py" in text) == (cpu == "x86_64" and name == "verification/VERIFY.html")
    (output / "instructor" / teacher.name).write_bytes(old)
    with pytest.raises(ValueError):
        desk.check(output)


def test_reviewed_mac_server_with_encrypted_drafts_is_paired_with_existing_faculty_release():
    pins = desk.RELEASES["R10.36"]
    assert pins["institution"] == ("Autograde-Portal-R10.36-macos-arm64.zip", 55622454,
                                   "26ad51f63166033f528e85d9fdd67fd73e034d7c643d180ce613712cd9f09a93")
    for role in ("student", "instructor"):
        assert pins[role] == desk.RELEASES["R10.35.2"][role]
    assert desk._paired_release(Path(pins["instructor"][0]), Path(pins["institution"][0]), "arm64") == "R10.36"


def test_previous_delivery_screens_and_verifiers_are_byte_identical():
    # Deterministic fake chunks allow checking every legacy template without private archives.
    prior = sha256()
    for release in ("R10.33", "R10.34", "R10.34.1", "R10.35", "R10.35.1", "R10.35.2",
                    "R10.35.1-ubuntu-arm64", "R10.35.1-ubuntu-amd64",
                    "R10.35.2-ubuntu-arm64", "R10.35.2-ubuntu-amd64", "R10.36", "R10.37",
                    "R10.38", "R10.39", "R10.40", "R10.41"):
        rows = []
        for role, (name, size, digest) in desk.RELEASES[release].items():
            record = dict(audience=role, name=name, size=size, sha256=digest, release=release)
            if size > 32 << 20:
                step = desk.verifier.CLI["_CHUNK"]
                record["chunks"] = ["f" * 64 for _ in range(0, size, step)]
            rows.append(record)
        manifest = desk.shared._encode_manifest(rows)
        prior.update(desk._screen(manifest, release))
        for _, body in sorted(desk._receiving(manifest, release).items()):
            prior.update(body)
        if release == "R10.36":
            assert prior.hexdigest() == "5a38a46f5a4aafc8dc6dd1c378752c7669949d3a53a8260773d18b98c04f0d8f"
        if release == "R10.37":
            assert prior.hexdigest() == "3dce2c720891c67b3c1e4ea7c9261e6f776b7fe199df8d2583d08fbfad5e6bea"
    assert prior.hexdigest() == "eea91a176289417ac7c58be378a372e7e14e6ece36f5a65f59b633a112a2a55b"


@pytest.fixture
def before_server_release(monkeypatch):
    for key in ("RELEASES", "PREVIEWS", "_UBUNTU_HOSTS"):
        monkeypatch.setattr(desk, key, {k: v for k, v in getattr(desk, key).items()
                                       if not k.startswith(tuple(desk._SERVER_SERIES))})


@pytest.mark.parametrize("version, target, size, digest", [
    ("R10.36", "macos-arm64", True, "a" * 64),
    ("R10.36", "macos-arm64", 0, "a" * 64),
    ("R10.36", "ubuntu-arm64", 65 << 20, "a" * 64),
    ("R10.36", "ubuntu-amd64", 100, None),
    ("R10.36", "ubuntu-amd64", 100, "a" * 63),
    ("R10.36", "../macos-arm64", 100, "a" * 64),
    ("R10.37", "ubuntu-arm64", 100, "a" * 64),
    ("R10.37", "ubuntu-amd64", 100, "a" * 64),
    ("R10.38", "ubuntu-arm64", 100, "a" * 64),
    ("R10.38", "ubuntu-amd64", 100, "a" * 64),
    ("R10.38", "macos-amd64", 100, "a" * 64),
    ("R10.38", "macos-arm64", 100, desk.RELEASES["R10.35.2"]["instructor"][2]),
    ("R10.39", "ubuntu-arm64", 100, "a" * 64),
    ("R10.39", "ubuntu-amd64", 100, "a" * 64),
    ("R10.39", "macos-arm64", 100, desk.CHECK_TEACHER[2]),
    ("R10.40", "ubuntu-arm64", 100, "a" * 64),
    ("R10.40", "ubuntu-amd64", 100, "a" * 64),
    ("R10.40", "macos-arm64", 100, desk.CLASSROOM_TEACHER[2]),
    ("R10.41", "ubuntu-arm64", 100, "a" * 64),
    ("R10.41", "ubuntu-amd64", 100, "a" * 64),
    ("R10.41", "macos-arm64", 100, desk.CLASSROOM_TEACHER[2]),
    ("R10.42", "ubuntu-arm64", 100, "a" * 64),
    ("R10.42", "ubuntu-amd64", 100, "a" * 64),
    ("R10.42", "macos-amd64", 100, "a" * 64),
    ("R10.42", "macos-arm64", 100, desk.CLASSROOM_TEACHER[2]),
    ("R10.99", "macos-arm64", 100, "a" * 64),
    ("R10.36", "ubuntu-amd64", 100, desk.RELEASES["R10.35"]["institution"][2]),
])
def test_unreviewed_profiles_leave_all_registries_unchanged(before_server_release, version, target, size, digest):
    with pytest.raises(ValueError):
        desk.register_server_release(version, target, size, digest)
    for registry in (desk.RELEASES, desk.PREVIEWS, desk._UBUNTU_HOSTS):
        assert not any(key.startswith(tuple(desk._SERVER_SERIES)) for key in registry)


@pytest.mark.parametrize("version,target,cpu,host", [
    ("R10.36", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.36", "ubuntu-arm64", "aarch64", "Ubuntu 24.04 LTS ARM64"),
    ("R10.36", "ubuntu-amd64", "x86_64", "Ubuntu 24.04 LTS x86-64 (amd64)"),
    ("R10.37", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.38", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.39", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.40", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.41", "macos-arm64", "arm64", "Apple Silicon Mac"),
    ("R10.42", "macos-arm64", "arm64", "Apple Silicon Mac"),
])
def test_new_server_pairs_its_own_teaching_material_with_unchanged_student_zip(
        before_server_release, tmp_path, monkeypatch, version, target, cpu, host):
    suffix = "" if target == "macos-arm64" else "-" + target
    release = version + suffix
    prior = desk.RELEASES[desk.DRAFT_RELEASE]
    lab = packed({"Autograde-Python-Lab.html": b"practice"})
    members = dict.fromkeys(desk.PREVIEWS[desk.DRAFT_RELEASE], b"private")
    members["student/" + prior["student"][0]] = lab
    cafe = version == "R10.42"
    resume = version == desk.RESUME_RELEASE or cafe
    recovery = version == desk.RECOVERY_RELEASE or resume
    semester = version == desk.CHECK_RELEASE or recovery
    studio = version == desk.STUDIO_RELEASE or semester
    fixed = "CLASSROOM_TEACHER" if recovery else "CHECK_TEACHER" if semester else "STUDIO_TEACHER"
    if recovery:
        members["Autograde-Field-R10.39.html"] = b"field"
    if semester:
        members.update(dict.fromkeys(desk.CHECK_FILES, b"mock checker"))
    teacher = tmp_path / (getattr(desk, fixed)[0] if studio else prior["instructor"][0])
    instructor = packed(members)
    teacher.write_bytes(instructor)
    for role, data in (("instructor", instructor), ("student", lab)):
        if studio and role == "instructor":
            monkeypatch.setattr(desk, fixed, (teacher.name, len(data), sha256(data).hexdigest()))
            continue
        monkeypatch.setitem(prior, role, (prior[role][0], len(data), sha256(data).hexdigest()))

    kit = tmp_path / f"Autograde-Portal-{version}-{target}.zip"
    raw = b"verified kit " + target.encode()
    kit.write_bytes(raw)
    folder = tmp_path / "output"
    with pytest.raises(ValueError):
        desk.build(teacher, kit, folder)
    desk.register_server_release(version, target, len(raw), sha256(raw).hexdigest())
    assert [name for name in desk.RELEASES if name.startswith(version)] == [release]
    assert desk.PREVIEWS[release] == set(members)
    assert not desk.CHECK_FILES.intersection(desk.PREVIEWS[desk.DRAFT_RELEASE])
    assert desk.RELEASES[release]["student"] == prior["student"]
    assert desk.RELEASES[release]["instructor"] == (getattr(desk, fixed) if studio else prior["instructor"])
    if studio:
        with pytest.raises(ValueError):
            desk._paired_release(tmp_path / prior["instructor"][0], kit, cpu)
    with pytest.raises(ValueError, match="이미 등록"):
        desk.register_server_release(version, target, len(raw), "d" * 64)
    with pytest.raises(ValueError):
        desk.build(tmp_path / desk.RELEASES["R10.35.1"]["instructor"][0], kit, folder)
    for wrong in {"arm64", "aarch64", "x86_64"} - {cpu}:
        with pytest.raises(ValueError, match="uname -m"):
            desk.build(teacher, kit, folder, server_uname=wrong)
    kit.write_bytes(raw[:-1] + b"?")
    with pytest.raises(ValueError, match="크기 또는 내용"):
        desk.build(teacher, kit, folder)
    assert not folder.exists()
    kit.write_bytes(raw)
    result = desk.build(teacher, kit, folder, server_uname=cpu)
    assert desk.check(folder, server_uname=cpu) == result
    assert result["release"] == release
    assert (folder / "student" / prior["student"][0]).read_bytes() == lab
    assert (folder / "instructor" / teacher.name).read_bytes() == instructor
    manifest = (folder / "verification/delivery.json").read_bytes()
    assert desk.verifier.CLI["_select"](manifest, kit.name, "institution")["release"] == release
    for path in ("START.html", "verification/VERIFY.html"):
        page = (folder / path).read_text(encoding="utf-8")
        assert all(name in page for name in (teacher.name, kit.name, host))
        assert "Autograde-Portal-R10.35-" not in page
        assert (f"Autograde-Python-Demo-{version}" in page) == (studio and not recovery)
    start = (folder / "START.html").read_text(encoding="utf-8")
    label = "실습" if recovery else "시연"
    assert "작업본을 암호화" in start and f"서버 {version} · 교수자 {label} {desk._SERVER_SERIES[version]}" in start
    assert ('id="upgrade"' in start) == (version == "R10.37" or studio)
    assert ('id="studio"' in start) == studio
    assert ('id="semester"' in start) == semester
    assert ('id="receipt-recovery"' in start) == recovery
    assert ('id="resume-practice"' in start) == resume
    assert ('id="campus-cafe"' in start) == cafe
    if cafe:
        assert start.count('id="upgrade"') == start.count('id="campus-cafe"') == 1
        assert "R10.40에서 R10.41로 갱신" not in start
        for term in ('href="#campus-cafe"', 'href="#upgrade"', "캠퍼스 카페 실습 3회", "ZIP 업로드 없이",
                     "02 초안 만들기", "비공개 초안", "현재 저장 버전 검증 시작", "학생에게 과제 공개",
                     "직전 제출과 코드 비교", "평가 항목 변화", "점수 증감", "portal_shutdown", "clean",
                     "R10.39 모의 시험 결과", "R10.42의 동작", "R10.41로 돌아가야 할 때"):
            assert term in start
        assert {p.name for p in (folder / "student").iterdir()} == {prior["student"][0]}
        assert "캠퍼스 카페" not in (folder / "preview/START-HERE.html").read_text(encoding="utf-8")
    if resume:
        for term in ("선택한 파일로 실습", "main.py", "제출 전 확인하기", "고지 14건"):
            assert term in start
    if recovery:
        with pytest.raises(ValueError, match="Autograde-Python-Classroom-R10.39"):
            desk._paired_release(tmp_path / desk.CHECK_TEACHER[0], kit, cpu)
        transition = {"R10.40": "R10.39에서 R10.40으로 갱신", "R10.41": "R10.40에서 R10.41로 갱신",
                      "R10.42": "R10.41에서 R10.42로 갱신"}[version]
        for term in ("실습 설정 열기", "32 KiB", "접수번호", "점수와 이전 최고점 보기", transition):
            assert term in start
        assert (folder / "preview/Autograde-Field-R10.39.html").read_bytes() == b"field"
    if version == "R10.39":
        for phrase in ("정산 파일 대조하기", "R10.38에서 R10.39로 갱신", "Nginx", "check.html", "모의 채점 열기"):
            assert phrase in start
        assert {p.name for p in (folder / "student").iterdir()} == {prior["student"][0]}
        for asset in desk.CHECK_FILES:
            assert (folder / "preview" / asset).read_bytes() == b"mock checker"
    if version == "R10.38":
        for phrase in ("포털에서 모의 채점 편집기 받기", "오프라인에서 Python 과제 만들기",
                       "Python 과제 편집기 받기", "MAKE-LESSON.html", "모의 채점 열기 → 세 코드 실행",
                       "학생용 연습 ZIP 받기", "교수자용 ZIP 가져오기", "비공개 초안", "R10.37에서 R10.38로 갱신",
                       "portal_shutdown", "clean", "이미 중지된 상태", "logs/portal.log", "마지막 접수 번호"):
            assert phrase in start
        assert "기존 R10.36" not in start
    if version == "R10.37":
        for phrase in ("기존 R10.36은 종료 확인 응답이 없습니다", "portal_shutdown", "clean",
                       "이미 중지된 상태", "logs/portal.log", "마지막 접수 번호"):
            assert phrase in start
    (folder / "institution" / kit.name).write_bytes(raw[:-1] + b"?")
    with pytest.raises(ValueError, match="크기 또는 내용"):
        desk.check(folder)


@pytest.mark.parametrize(("previous", "current"), [
    ("R10.36", "R10.37"), ("R10.37", "R10.38"), ("R10.38", "R10.39"), ("R10.41", "R10.42"),
])
def test_previous_mac_kit_cannot_be_relabelled_as_next_release(before_server_release, tmp_path, previous, current):
    old = tmp_path / f"Autograde-Portal-{previous}-macos-arm64.zip"
    new = tmp_path / f"Autograde-Portal-{current}-macos-arm64.zip"
    earlier, updated = b"legacy", b"newest"
    desk.register_server_release(previous, "macos-arm64", len(earlier), sha256(earlier).hexdigest())
    teacher = tmp_path / desk.RELEASES[previous]["instructor"][0]
    with pytest.raises(ValueError):
        desk._paired_release(teacher, new)
    with pytest.raises(ValueError, match="이미 등록"):
        desk.register_server_release(current, "macos-arm64", len(earlier), sha256(earlier).hexdigest())
    desk.register_server_release(current, "macos-arm64", len(updated), sha256(updated).hexdigest())
    assert desk._paired_release(teacher, old) == previous
    assert desk._paired_release(tmp_path / desk.RELEASES[current]["instructor"][0], new) == current
    for release, swapped in ((previous, updated), (current, earlier)):
        with pytest.raises(ValueError, match="크기 또는 내용"):
            desk._entry("institution", swapped, release)


def test_faculty_portal_adds_only_the_reviewed_tour_and_keeps_the_original_student_zip(tmp_path, monkeypatch):
    sample = packed({"Autograde-Python-Lab.html": b"public practice"})
    teacher = packed({"START-HERE.html": '<div class="muted">Chrome에서 오프라인으로 연습하세요.</div>'.encode(),
                      "student/Autograde-Python-Lab.zip": sample, "MAKE-LESSON.html": b"private"})
    page = b"synthetic tour"
    monkeypatch.setitem(desk.RELEASES["R10.34.1"], "instructor", ("prior.zip", len(teacher), sha256(teacher).hexdigest()))
    monkeypatch.setattr(desk, "TOUR_SHA256", sha256(page).hexdigest())
    result = desk._faculty_zip(teacher, page)
    assert result == desk._faculty_zip(teacher, page)
    with zipfile.ZipFile(io.BytesIO(result)) as bundle:
        assert bundle.read("student/Autograde-Python-Lab.zip") == sample
        assert bundle.read("MAKE-LESSON.html") == b"private"
        assert bundle.read("PORTAL-TOUR.html") == page
        assert bundle.read("START-HERE.html").count(b'href="PORTAL-TOUR.html"') == 1
    with pytest.raises(ValueError):
        desk._faculty_zip(teacher, page + b"changed")
    with pytest.raises(ValueError):
        desk._faculty_zip(teacher[:-1], page)
    root = tmp_path.resolve()
    prior, tour, output = root / "prior.zip", root / "tour.html", root / "teacher.zip"
    prior.write_bytes(teacher)
    tour.write_bytes(page)
    monkeypatch.setitem(desk.RELEASES["R10.35"], "instructor", (output.name, len(result), sha256(result).hexdigest()))
    assert desk.faculty(prior, tour, output)["release"] == "R10.35"
    with pytest.raises(FileExistsError):
        desk.faculty(prior, tour, output)
    assert output.read_bytes() == result


def prepare(tmp_path, monkeypatch, *, extra=False, changed=False):
    lab = {"Autograde-Python-Lab.html": b"public exercise"}
    if extra:
        lab["solution.py"] = b"private"
    student = packed(lab)
    sample = dict.fromkeys(desk.PREVIEW, b"teacher material")
    sample["student/" + desk.PINS["student"][0]] = student
    if changed:
        sample["another-student.csv"] = b"private"
    data = {"student": student, "instructor": packed(sample), "institution": b"test IT"}
    root = tmp_path.resolve()
    for role, content in data.items():
        n = desk.PINS[role][0]
        monkeypatch.setitem(desk.PINS, role, (n, len(content), sha256(content).hexdigest()))
        if role != "student":
            (root / n).write_bytes(content)
    return root / desk.PINS["instructor"][0], root / desk.PINS["institution"][0], root / "desk"


def test_published_files_are_separate_and_manifest_bound_to_audience(tmp_path, monkeypatch):
    args = prepare(tmp_path, monkeypatch)
    summary, root = desk.build(*args), args[-1]
    assert desk.check(root) == summary and not summary["publisher_signed"] and not summary["production_approved"]
    assert {p.name for p in (root / "student").iterdir()} == {desk.PINS["student"][0]}
    manifest = (root / "verification/delivery.json").read_bytes()
    assert sha256(manifest).hexdigest() == summary["manifest_sha256"]
    assert not list(root.rglob("*.sig"))
    items = json.loads(manifest)["artifacts"]
    assert [row["audience"] for row in items] == ["student", "instructor", "institution"]
    for row in items:
        assert (root / row["audience"] / row["name"]).stat().st_size == row["size"]
        assert desk.verifier.CLI["_select"](manifest, row["name"], row["audience"]) == row
        with pytest.raises(ValueError):
            desk.verifier.CLI["_select"](manifest, row["name"], "instructor" if row["audience"] == "student" else "student")
    for page in ("START.html", "verification/VERIFY.html"):
        text = (root / page).read_text()
        assert "Ubuntu" not in text and "{{" not in text
        assert "connect-src 'none'" in text
        for kind in ("script", "style"):
            body, = re.findall(f"<{kind}>(.*?)</{kind}>", text, re.S)
            expected = base64.b64encode(sha256(body.encode()).digest()).decode()
            assert f"{kind}-src 'sha256-{expected}'" in text
    with pytest.raises(ValueError):
        desk.build(*args)


def test_server_uname_is_checked_before_opening_unverified_archives(tmp_path):
    # A Mac can prepare either Ubuntu handoff. Do not infer an architecture
    # from the build machine or accept conflicting command-line values.
    pins = desk.RELEASES[desk.UBUNTU]
    output = tmp_path / "delivery"
    command = [sys.executable, "-ISB", desk.__file__, "build", "--output", output,
               "--instructor", tmp_path / pins["instructor"][0],
               "--institution", tmp_path / pins["institution"][0]]
    for args, error in [
        (["--server-uname", "x86_64"], "Ubuntu 24.04 LTS ARM64"),
        (["--server-uname", "arm64"], "aarch64"),
        (["--server-uname", "x86_64", "--server-uname", "aarch64"], "한 번만"),
    ]:
        result = subprocess.run(command + args, capture_output=True, encoding="utf-8", timeout=10)
        assert result.returncode == 2 and not result.stdout and error in result.stderr
        assert not output.exists()


@pytest.mark.parametrize("fault", ["extra_in_lab", "extra_in_demo", "switch", "tamper", "linked_input"])
def test_do_not_build_from_other_contents_or_names(tmp_path, monkeypatch, fault):
    inst, it, output = prepare(tmp_path, monkeypatch, extra=fault=="extra_in_lab", changed=fault=="extra_in_demo")
    if fault == "switch":
        inst, it = it, inst
    if fault == "tamper":
        it.write_bytes(b"tEst IT")
    if fault == "linked_input":
        real = it.rename(it.with_suffix(".moved"))
        it.symlink_to(real)
    with pytest.raises(ValueError):
        desk.build(inst, it, output)
    assert not output.exists()


@pytest.mark.parametrize("change", ["unexpected", "missing", "edit", "symlink", "alias", "manifest"])
def test_recheck_rejects_recipient_mixup_and_changed_tools(tmp_path, monkeypatch, change):
    args = prepare(tmp_path, monkeypatch)
    desk.build(*args)
    root = args[-1]
    lab = root / "student" / desk.PINS["student"][0]
    if change == "unexpected":
        (root / "student/answer.py").write_bytes(b"private")
    elif change == "missing":
        lab.unlink()
    elif change == "symlink":
        lab.unlink()
        lab.symlink_to(root / "preview/student" / lab.name)
    elif change == "alias":
        moved = lab.parent.rename(lab.parent.with_name("temporary"))
        lab.parent.symlink_to(moved)
    elif change == "manifest":
        (root / "verification/delivery.json").write_text("{}")
    else:
        (root / "verification/VERIFY.html").write_text("modified")
    with pytest.raises(ValueError):
        desk.check(root)


def test_large_package_uses_distinct_hashes_for_every_chunk_including_tail(monkeypatch):
    data = b"A" * (32 << 20) + b"end"
    monkeypatch.setitem(desk.PINS, "institution", ("a.zip", len(data), sha256(data).hexdigest()))
    item = desk._entry("institution", data)
    assert item["chunks"] == [sha256(b"A" * (8 << 20)).hexdigest()] * 4 + [sha256(b"end").hexdigest()]
    with pytest.raises(ValueError):
        desk._entry("institution", data[:-1] + b"?")
