"""Offline R10.18–20 classroom proof, including replacements hidden behind identical versions."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/python-class-demo"
APP = BUILD / "python-semester-r1018/delivery/mac/Autograde-Class-Mac-arm64.zip"
APP19 = BUILD / "python-handoff-037/trial/Autograde-Class-Mac-arm64.zip"
APP20 = BUILD / "python-handoff-038/final-trial/Autograde-Class-Mac-arm64.zip"
REVIEW = BUILD / ("teaching-r1012/delivery/R10.12/institution/"
                  "Autograde-Python-Class-Review-R10.12.zip")
FEEDBACK_REFERENCE = BUILD / "python-student-r1027/instructor/Autograde-Python-Class.zip"


@pytest.fixture
def checks(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import semester_release_classroom
    return semester_release_classroom


@pytest.fixture
def samples():
    old = dict(wheels=dict(components=[
        dict(name="cryptography", version="1.0", first_party=False, sha256="a" * 64,
             notices=["wheel.txt"]),
        dict(name="school-autograde", version="0.1.0", first_party=True, sha256="b" * 64),
    ]), grader=dict(archive_sha256="c" * 64, notices=["grader.txt"], inventory_path="index.json"))
    now = deepcopy(old)
    now["wheels"]["components"][1]["sha256"] = "d" * 64
    originals = {"grader.txt": b"image", "index.json": b"{}", "wheel.txt": b"license"}
    return now, originals, old, {**originals, "source.txt": b"supplement"}


def test_first_party_wheel_is_always_from_new_kit(checks, samples):
    assert checks._check_dependencies(*samples)["sha256"] == "d" * 64


@pytest.mark.parametrize("changed", ["wheel", "image", "notice", "missing", "extra", "inventory"])
def test_dependency_mismatch_stops_notice_reuse(checks, samples, changed):
    now, originals, _, _ = samples
    if changed == "wheel":
        now["wheels"]["components"][0]["sha256"] = "e" * 64
    elif changed == "image":
        now["grader"]["archive_sha256"] = "e" * 64
    elif changed == "notice":
        originals["wheel.txt"] += b"!"
    elif changed == "inventory":
        originals["index.json"] = b"null"
    elif changed == "missing":
        del originals["grader.txt"]
    else:
        originals["source.txt"] = b"supplement"
    with pytest.raises(ValueError, match="원문"):
        checks._check_dependencies(*samples)


def test_browser_payload_allows_only_a_single_lesson_replacement(checks):
    prefix, suffix = checks.browser.PREFIX, checks.browser.SUFFIX
    stock = b"html" + prefix + b"[{},{}]" + suffix + b"worker and wasm"
    page = stock.replace(b"[{},{}]", b'[{"title":"lesson"}]')
    checks._check_page(stock, page)
    for bad in (stock, page[1:], page[:-1], page.replace(b"worker and", b"substituted"),
                page.replace(b"lesson", b"</script>"), page.replace(prefix, b"")):
        with pytest.raises(ValueError):
            checks._check_page(stock, bad)


def test_invalid_reference_never_authorizes_a_report(checks, tmp_path):
    review = tmp_path / "untrusted.zip"
    review.write_bytes(b"not an authenticated review")
    with pytest.raises(ValueError, match="해시"):
        checks.classroom(tmp_path / "missing.zip", review)


def test_unknown_release_fails_before_opening_either_archive(checks, tmp_path):
    with pytest.raises(ValueError, match="버전"):
        checks.classroom(tmp_path / "app", tmp_path / "review", release="R10.21")


def test_historical_source_check_accepts_only_the_complete_pinned_transition(checks, tmp_path, monkeypatch):
    (tmp_path / "autograde").mkdir()
    first, second, normal, lesson = ("autograde/" + path for path in
                                     ("first.py", "second.py", "unchanged.py", "lesson.txt"))
    historical = {first: b"one", second: b"two", normal: b"same", lesson: b"public exercise"}
    current = {**historical, first: b"updated one", second: b"updated two"}
    changes = {key: (sha256(historical[key]).hexdigest(), sha256(current[key]).hexdigest())
               for key in (first, second)}
    monkeypatch.setattr(checks, "SERVER_CHANGES_1021", changes)
    newest = {**current, first: b"newest one", normal: b"newest module"}
    next_changes = {key: (sha256(historical[key]).hexdigest(), sha256(newest[key]).hexdigest())
                    for key in (first, second, normal)}
    monkeypatch.setattr(checks, "SERVER_CHANGES_1022", next_changes)

    def compare(archive_files, checkout, release="R10.20"):
        buf = BytesIO()
        with ZipFile(buf, "w") as wheel:
            for name, body in archive_files.items():
                wheel.writestr(name, body)
        for name, body in checkout.items():
            (tmp_path / name).write_bytes(body)
        with ZipFile(buf) as wheel:
            checks._check_server_sources(wheel, tmp_path, release)

    compare(historical, historical)
    for version in ("R10.18", "R10.19", "R10.20"):
        compare(historical, current, version)
        compare(historical, newest, version)
    # Valid individual files from two different reviews are not a reviewed tree.
    for mixture in ({**newest, first: current[first]}, {**newest, normal: current[normal]}):
        with pytest.raises(ValueError):
            compare(historical, mixture)
    with pytest.raises(ValueError):
        compare(historical, newest, "R10.21")
    with pytest.raises(ValueError):
        compare(current, newest)
    with pytest.raises(ValueError):
        compare({**historical, normal: b"not the original"}, newest)
    with pytest.raises(ValueError):
        compare(historical, current, "unreviewed")
    with pytest.raises(ValueError):
        compare(current, historical)
    with pytest.raises(ValueError):
        compare(historical, {**current, second: historical[second]})
    for name in historical:
        with pytest.raises(ValueError):
            compare({**historical, name: b"replaced archive file"}, current)
        with pytest.raises(ValueError):
            compare(historical, {**current, name: b"replaced checkout file"})
    with pytest.raises(ValueError, match="목록"):
        compare(historical, {**current, "autograde/untracked.py": b"extra module"})


def test_server_source_check_keeps_the_independent_wheel_pin(checks):
    teacher = Mock()
    teacher.read.return_value = b"new contents with unchanged metadata"
    wheel = {"name": "school-autograde", "path": "server.whl", "sha256": checks.SERVER_WHEEL}
    with pytest.raises(ValueError, match="wheel의 해시"):
        checks._check_inputs(teacher, wheel, "R10.20")


def test_feedback_checkout_requires_exact_historical_pair(checks, tmp_path, monkeypatch):
    old = {"autograde/original.py": b"original", "autograde/workshops/test.json": b"lesson"}
    changed = {**old, "autograde/original.py": b"new"}
    extra = {"autograde/published_grade.py": b"grade", "autograde/student_attempt_view.py": b"view"}
    current = {**changed, **extra}

    def digest(files):
        return checks._module_digest({k: sha256(v).hexdigest() for k, v in files.items()})

    monkeypatch.setattr(checks, "HISTORICAL_MODULES", digest(old))
    monkeypatch.setattr(checks, "SCHEDULED_MODULES", digest(changed))
    monkeypatch.setattr(checks, "FEEDBACK_MODULES", digest(current))

    def compare(checkout, *, shipped=old, release="R10.20"):
        buf = BytesIO()
        with ZipFile(buf, "w") as wheel:
            for name, body in shipped.items():
                wheel.writestr(name, body)
        with TemporaryDirectory(dir=tmp_path) as work, ZipFile(buf) as wheel:
            for name, body in checkout.items():
                path = Path(work) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            checks._check_server_sources(wheel, Path(work), release)

    compare(changed)
    for release in ("R10.18", "R10.19", "R10.20"):
        compare({**current, "autograde/__pycache__/original.cpython-312.pyc": b"cache"}, release=release)
    for name in current:
        with pytest.raises(ValueError):
            compare({**current, name: b"modified"})
        with pytest.raises(ValueError):
            compare({k: v for k, v in current.items() if k != name})
    for rogue in ("autograde/unreviewed.py", "autograde/workshops/extra.py", "autograde/workshops/extra.json"):
        with pytest.raises(ValueError, match="목록"):
            compare({**current, rogue: b"extra"})
    for mismatch in (dict(shipped=changed), dict(shipped=current), dict(release="R10.27")):
        with pytest.raises(ValueError):
            compare(current, **mismatch)
    with pytest.raises(ValueError):
        compare({**old, **extra})


def _wheel_modules(data, expected):
    assert sha256(data).hexdigest() == expected
    with ZipFile(BytesIO(data)) as wheel:
        names = [k for k in wheel.namelist() if k.startswith("autograde/")]
        assert len(names) == len(set(names))
        return {k: sha256(wheel.read(k)).hexdigest() for k in names}


def test_reviewed_source_pins_match_the_r1021_server_wheel(checks):
    archive = BUILD / "python-handoff-039/school_autograde-0.1.0-py3-none-any.whl"
    if not archive.is_file():
        pytest.skip("requires the reviewed R10.21 server wheel")
    raw = archive.read_bytes()
    assert sha256(raw).hexdigest() == "c938eecef266e5a0c9e2d6c643b1db49ddd7b15edc77f37b70684c867e75f997"
    with ZipFile(BytesIO(raw)) as wheel:
        for name, (old, new) in checks.SERVER_CHANGES_1021.items():
            assert old != new == sha256(wheel.read(name)).hexdigest()
            assert checks.SERVER_CHANGES_1022[name][0] == old


def test_r1022_exact_transition_matches_historical_wheels(checks):
    name = "school_autograde-0.1.0-py3-none-any.whl"
    teacher = BUILD / "python-handoff-038/kit/Autograde-Python-Class.zip"
    prior = BUILD / "python-handoff-039" / name
    current = BUILD / "python-handoff-040" / name
    if not all(path.is_file() for path in (teacher, prior, current)):
        pytest.skip("requires the reviewed R10.20–22 server wheels")
    with ZipFile(teacher) as kit:
        filename, = [item for item in kit.namelist() if item.endswith("/" + name)]
        first = kit.read(filename)

    old = _wheel_modules(first, checks.SERVER_WHEEL)
    intermediate = _wheel_modules(prior.read_bytes(), "c938eecef266e5a0c9e2d6c643b1db49ddd7b15edc77f37b70684c867e75f997")
    latest = _wheel_modules(current.read_bytes(), "ccd48460d6b0181a5d613e8ff583c68f799e24f86038bf60ea719e68ad776695")
    assert len(old) == 203 and old.keys() == intermediate.keys() == latest.keys()
    assert sum(intermediate[k] != latest[k] for k in old) == 8
    assert {k: (old[k], intermediate[k]) for k in old if old[k] != intermediate[k]} == checks.SERVER_CHANGES_1021
    assert {k: (old[k], latest[k]) for k in old if old[k] != latest[k]} == checks.SERVER_CHANGES_1022
    assert checks._module_digest(old) == checks.HISTORICAL_MODULES

def test_scheduled_pin_still_matches_the_r1023_wheel(checks):
    name = "school_autograde-0.1.0-py3-none-any.whl"
    previous = BUILD / "python-handoff-040" / name
    scheduled = BUILD / "python-handoff-041" / name
    if not previous.is_file() or not scheduled.is_file():
        pytest.skip("requires the reviewed R10.22 and R10.23 wheels")
    prior = _wheel_modules(previous.read_bytes(), "ccd48460d6b0181a5d613e8ff583c68f799e24f86038bf60ea719e68ad776695")
    modules = _wheel_modules(scheduled.read_bytes(), "691f99d33c00f8ccb6c98fb07f7bba6ee3a001f882e9fd56398725da566c2cc1")
    assert len(modules) == 203 and modules.keys() == prior.keys()
    assert checks._module_digest(modules) == checks.SCHEDULED_MODULES
    mixed = {**modules, "autograde/platform_state.py": prior["autograde/platform_state.py"]}
    assert checks._module_digest(mixed) != checks.SCHEDULED_MODULES


def test_feedback_source_map_contains_both_new_modules_and_the_workshop_assets(checks, tmp_path):
    # A new checkout may add modules. Exercise source discovery independently
    # of the exact historical map, which is checked against the real kit below.
    sources = {"autograde/published_grade.py": b"grade", "autograde/student_attempt_view.py": b"attempt",
               "autograde/workshops/python_bicycle/starter/main.py": b"student",
               "autograde/workshops/python_bicycle/instructor/tests.json": b"[]"}
    for name, data in sources.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    assert checks._checkout_modules(tmp_path) == {k: sha256(v).hexdigest() for k, v in sources.items()}
    assert sources.keys() <= checks._checkout_modules(ROOT / "src").keys()


@pytest.mark.parametrize("change", ["size", "hash", "wheel"])
def test_unapproved_reference_does_not_fall_back_to_local_checkout(checks, tmp_path, monkeypatch, change):
    fake = tmp_path / "unreviewed.zip"
    with ZipFile(fake, "w") as kit:
        kit.writestr("server/school_autograde-0.1.0-py3-none-any.whl", b"unreviewed")
    if change != "size":
        monkeypatch.setattr(checks, "FEEDBACK_KIT_BYTES", fake.stat().st_size)
    if change == "wheel":
        monkeypatch.setattr(checks, "FEEDBACK_KIT", sha256(fake.read_bytes()).hexdigest())
    # Even if the local checkout itself matches, a specified reference must pass.
    path = tmp_path / "autograde/original.py"
    path.parent.mkdir()
    path.write_bytes(b"example")
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("autograde/original.py", path.read_bytes())
    with ZipFile(data) as archive:
        checks._check_server_sources(archive, tmp_path, "R10.20")
        message = {"size": "path or size", "hash": "hash mismatch", "wheel": "참조 wheel"}[change]
        with pytest.raises(ValueError, match=message):
            checks._check_server_sources(archive, tmp_path, "R10.20", reference_kit=fake)


def test_r1027_feedback_wheel_matches_reviewed_map_but_is_not_a_historical_wheel(checks):
    teacher = FEEDBACK_REFERENCE
    if not teacher.is_file():
        pytest.skip("requires the R10.27 feedback demo kit")
    raw = teacher.read_bytes()
    assert sha256(raw).hexdigest() == "976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a"
    with ZipFile(BytesIO(raw)) as kit:
        name, = [k for k in kit.namelist() if k.endswith("/school_autograde-0.1.0-py3-none-any.whl")]
        pin = "9988046e797c31fcebd4d416706e48d82ae9440d880b049b188e5a45c085cd89"
        modules, launchers = checks._feedback_reference(teacher)
        assert _wheel_modules(kit.read(name), pin) == modules
        assert len(modules) == 205 and checks.FEEDBACK_ADDITIONS <= modules.keys()
        assert checks._module_digest(modules) == checks.FEEDBACK_MODULES
        assert checks._module_digest(modules) != checks.SCHEDULED_MODULES
        assert launchers["scripts/demo_python_class.py"] == "27565144f1cdcdaf4a651a962a55b0f8592454a96008535fa2ae7fe03d5ff11f"
        with pytest.raises(ValueError, match="wheel의 해시"):
            checks._check_inputs(kit, dict(name="school-autograde", path=name, sha256=pin), "R10.20",
                                 reference_kit=teacher)


def test_historical_runner_is_pinned_separately_from_new_checkout(checks, monkeypatch):
    raw = b"old teacher script"
    teacher = Mock()
    teacher.read.return_value = raw
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(checks, "CONSOLE_RUNNER", digest)
    manifest = {"scripts/python_demo_console.py": digest}
    for release in ("R10.18", "R10.19"):
        checks._check_runner(teacher, manifest, release)
    with pytest.raises(ValueError):
        checks._check_runner(teacher, manifest, "unreviewed")
    with pytest.raises(ValueError):
        checks._check_runner(teacher, {}, "R10.19")
    teacher.read.return_value = b"modified"
    with pytest.raises(ValueError):
        checks._check_runner(teacher, manifest, "R10.18")


def test_seat_launcher_requires_historical_manifest_and_source(checks, monkeypatch):
    name = "scripts/ide/demo-macos-seat.mjs"
    raw = b"original seat"
    teacher = Mock()
    teacher.read.return_value = raw
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(checks, "SEAT_RUNNER", digest)
    for release in ("R10.18", "R10.19"):
        checks._check_seat(teacher, {name: digest}, release)
        with pytest.raises(ValueError, match="IDE"):
            checks._check_seat(teacher, {}, release)
    teacher.read.return_value = raw + b"!"
    with pytest.raises(ValueError, match="IDE"):
        checks._check_seat(teacher, {name: digest}, "R10.19")


def test_teacher_console_requires_both_the_manifest_and_the_matching_bytes(checks, monkeypatch):
    name = "scripts/python_demo_console.html"
    teacher = Mock()
    old, new = b"old", b"new"
    old_hash, new_hash = (sha256(data).hexdigest() for data in (old, new))
    monkeypatch.setattr(checks, "CONSOLE", old_hash)
    monkeypatch.setattr(checks, "CONSOLE_1019", new_hash)
    for release, pin, content in (("R10.18", old_hash, old), ("R10.19", new_hash, new)):
        teacher.read.return_value = content
        checks._check_console(teacher, {name: pin}, release)
        for manifest in ({}, {name: old_hash if pin == new_hash else new_hash}):
            with pytest.raises(ValueError, match="시연 화면"):
                checks._check_console(teacher, manifest, release)
        teacher.read.return_value = old if content == new else new
        with pytest.raises(ValueError, match="시연 화면"):
            checks._check_console(teacher, {name: pin}, release)


@pytest.mark.parametrize("app,release", [(APP, "R10.18"), (APP19, "R10.19"), (APP20, "R10.20")])
def test_classroom_matches_real_release_and_omits_prior_first_party_hashes(checks, app, release):
    import json
    if not (app.is_file() and REVIEW.is_file() and FEEDBACK_REFERENCE.is_file()):
        pytest.skip("requires local semester classroom, prior review and original R10.27 instructor kit")
    old, _, _ = checks.prior.classroom(REVIEW)
    with pytest.raises(ValueError, match="path or size|hash mismatch"):
        checks.classroom(app, REVIEW, release="R10.19" if release == "R10.18" else "R10.18")
    if release == "R10.18":
        report, bom, evidence = checks.classroom(app, REVIEW, reference_kit=FEEDBACK_REFERENCE)
        teacher = checks.TEACHER
    else:
        report, bom, evidence = checks.classroom(app, REVIEW, release=release, reference_kit=FEEDBACK_REFERENCE)
        teacher = (checks.mac.R1019 if release == "R10.19" else checks.mac.R1020).TEACHER
    assert report["release"] == release
    assert report["rows"] == checks.course.review_rows(report, evidence)
    assert not report["production_approved"] and not report["license_review_complete"]
    assert report["artifacts"][0]["sha256"] == teacher
    assert [row["name"] for row in report["artifacts"][1:]] == list(checks.STUDENTS)
    assert len(report["teacher_files"]) == 27
    assert bom["metadata"]["component"]["hashes"][0]["content"] == teacher
    own, = (w for w in report["wheels"]["components"] if w["first_party"])
    previous, = (w for w in old["wheels"]["components"] if w["first_party"])
    component, = (item for item in bom["components"] if item["name"] == own["name"])
    assert component["hashes"][0]["content"] == own["sha256"] == checks.SERVER_WHEEL
    for stale in (previous["sha256"], old["artifacts"][0]["sha256"], "R10.12"):
        assert stale not in json.dumps([report, bom])
