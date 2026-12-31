"""The professor's single start page must match the four lab measurements and private materials."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from scripts import build_teaching_demo as demo

OUT = Path(__file__).resolve().parents[3] / "output"


def test_data_and_content_policy_cover_exactly_the_published_measurements():
    rows = demo.field.load_records()
    page = demo.render(rows).decode("utf-8")
    assert "@@" not in page and "connect-src 'none'" in page
    for key in ("script", "style"):
        code = page.split(f"<{key}>")[1].split(f"</{key}>")[0].encode()
        assert "sha256-" + b64encode(sha256(code).digest()).decode() in page
    data = json.loads(re.search(r"const trials = (.+);", page)[1])
    assert sorted(data) == ["4", "8"]
    for row in rows:
        edition, _, workers = demo.field.field_briefing.identity(row, target=38)
        if edition == "standard":
            sample = row["runs"][0]["web_capacity"]
            for wave in ("first", "final"):
                assert data[str(workers)][wave] == sample[wave + "_visible_seconds"]["max"]


def test_cannot_substitute_unmeasured_or_ambiguous_conditions():
    records = demo.field.load_records()
    invalid = deepcopy(records)
    invalid[0]["runner_sha256"] = "0" * 64
    for fixture in ([], records * 2, invalid):
        with pytest.raises(ValueError):
            demo.render(fixture)


def test_no_partial_folder_without_the_pinned_exercise(tmp_path):
    out = tmp_path.resolve()
    (out / demo.INPUTS["practice.html"][0]).write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        demo.build(out, out / "trial")
    assert not (out / "trial").exists()


@pytest.mark.skipif(not all((OUT / n).is_file() for n, _ in demo.INPUTS.values()),
                    reason="requires instructor-only offline workshop and gradebook exemplars")
def test_personal_data_free_release_contains_only_reviewed_examples(tmp_path):
    dest = tmp_path.resolve() / "release"
    digest = demo.build(OUT, dest)
    site = dest / demo.NAME
    archive = dest / (demo.NAME + ".zip")
    expected = {"START.html", "practice.html", "scores.html", "score-input.xlsx", "results.html", "SHA256SUMS"}
    with ZipFile(archive) as z:
        assert sorted(z.namelist()) == sorted(f"{site.name}/{name}" for name in expected)
        for name in expected:
            assert z.read(f"{site.name}/{name}") == (site / name).read_bytes()
    assert b64encode((site / "score-input.xlsx").read_bytes()) in (site / "scores.html").read_bytes()
    with pytest.raises(ValueError):
        demo.build(OUT, dest)
    assert digest == sha256(archive.read_bytes()).hexdigest()


def test_preserves_the_issued_38_start_page():
    assert sha256(demo.render(demo.field.load_records())).hexdigest() == (
        "21da372746a8fb806811eb3cd40df6984cca854064b60c92cb553e9379601fdb")


def test_39_waits_keep_submission_and_score_measurements_separate():
    from scripts.classroom_performance_policy import PERFORMANCE
    rows = demo.field.load_records()
    for row in rows:
        edition, _, _ = demo.field.field_briefing.identity(row, target=38)
        row["kit_sha256"] = PERFORMANCE[edition]
    # Include two runs with distinct maxima, plus other editions / worker counts.
    first = rows[0]
    later = deepcopy(first)
    later["runs"][0]["web_capacity"]["final_receipt_seconds"]["max"] = 9.125
    later["runs"][0]["web_capacity"]["first_visible_seconds"]["max"] = 42.25
    summary = demo.class_waits([*rows, later])
    expected = first["runs"][0]["web_capacity"]
    assert summary["first"] == dict(receipt=expected["first_receipt_seconds"]["max"], visible=42.25)
    assert summary["final"] == dict(receipt=9.125, visible=expected["final_visible_seconds"]["max"])
    markup = demo._render_panel(39, summary).decode()
    assert "connect-src 'none'" in markup and "@@" not in markup
    assert 'id="wave"' in markup and 'id="staff"' not in markup
    assert json.loads(re.search(r"const trials = (.+);", markup)[1]) == summary
    for tag in ("script", "style"):
        content = markup.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        assert "sha256-" + b64encode(sha256(content).digest()).decode() in markup
    with pytest.raises(ValueError):
        demo.class_waits(rows[1:])
    with pytest.raises(ValueError):
        demo.class_waits(demo.field.load_records())


def test_preserve_39_panel_and_default_target_selection():
    sample = {"first": {"receipt": 1, "visible": 42.125}, "final": {"receipt": 4, "visible": 19.0}}
    assert sha256(demo._render_panel(39, sample)).hexdigest() == (
        "74505522d774dda2d1d09ac4f957932edfe6802d8098293c43021be841cc8b67")
    assert demo.resolve_target(None, [], []) == 38
    assert demo.resolve_target(None, ["pair"], []) == 39
    for target, records, baseline in ((38, ["pair"], []), (None, [], ["older"]), (39, [], []), (40, [], []),
                                      (40, [], ["pair"]), (41, [], []), (42, ["pair"], [])):
        with pytest.raises(ValueError):
            demo.resolve_target(target, records, baseline)


def test_40_excludes_unrelated_editions_workers_and_versions_from_each_maximum():
    from scripts.classroom_transfer_policy import TRANSFER
    rows = demo.field.load_records()
    with pytest.raises(ValueError, match="R10.49.40"):
        demo.class_waits(rows, target=40)
    for row in rows:
        edition, _, workers = demo.field.field_briefing.identity(row, target=38)
        row["kit_sha256"] = TRANSFER[edition]
        if (edition, workers) != ("standard", 4):
            row["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 500
    first = rows[0]
    latest = deepcopy(first)
    latest["runs"][0]["web_capacity"]["first_visible_seconds"]["max"] = 142.125
    latest["runs"][0]["web_capacity"]["final_receipt_seconds"]["max"] = 9.125
    summary = demo.class_waits([*rows, latest], target=40)
    original = first["runs"][0]["web_capacity"]
    assert summary["first"] == dict(receipt=original["first_receipt_seconds"]["max"], visible=142.125)
    assert summary["final"] == dict(receipt=9.125, visible=original["final_visible_seconds"]["max"])
    with pytest.raises(ValueError, match="R10.49.39"):
        demo.class_waits(rows)
    with pytest.raises(ValueError, match="표준판"):
        demo.class_waits(rows[1:], target=40)


@pytest.mark.parametrize("comparison", [False, True])
@pytest.mark.parametrize("target", [40, 41])
def test_zip_uses_its_own_repeated_trials_and_optional_reference(monkeypatch, tmp_path, comparison, target):
    import runpy
    if target == 41:
        from scripts import build_transfer_room as previous, build_draft_room as current
    else:
        from scripts import build_performance_room as previous, build_transfer_room as current
    sample = runpy.run_path(str(Path(__file__).with_name("test_performance_field_briefing.py")))["sample"]
    root = tmp_path.resolve()
    data = {"practice.html": b"exercise", "scores.html": b64encode(b"workbook"), "score-input.xlsx": b"workbook"}
    for name, raw in data.items():
        (root / name).write_bytes(raw)
    monkeypatch.setattr(demo, "INPUTS", {name: (name, sha256(raw).hexdigest()) for name, raw in data.items()})
    if target == 41:
        (root / "workshop.html").write_bytes(b"quiz")
        monkeypatch.setattr(demo, "WORKSHOP", ("workshop.html", sha256(b"quiz").hexdigest()))

    def pair(release, minute, wait):
        path = root / f"synthetic-{release}-{minute}"
        pins = []
        for edition in ("standard", "google"):
            (path / edition).mkdir(parents=True)
            row = sample(edition, target=release, minute=minute, longest=wait if edition == "standard" else 300)
            raw = json.dumps(row).encode()
            (path / edition / "report.json").write_bytes(raw)
            pins.append(sha256(raw).hexdigest())
        policy = current if release == target else previous
        monkeypatch.setitem(policy.MEASUREMENTS, tuple(pins), 4)
        return path

    records = [pair(target, 0, 30.001), pair(target, 1, 24)]
    baseline = [pair(target - 1, 0, 180)] if comparison else []
    dest = root / "demo"
    demo.build(root, dest, target=target, records=records, baseline=baseline)
    with ZipFile(dest / (demo.NAME + ".zip")) as archive:
        page = archive.read(demo.NAME + "/START.html").decode()
        results = archive.read(demo.NAME + "/results.html")
        assert results == demo.faculty_results(current.measurement_page(records, baseline))
        assert b"README.md" not in results and b'href="START.html#class-results"' in results
        expected = set(data) | {"START.html", "results.html", "SHA256SUMS"}
        if target == 41:
            expected.update(("classroom.html", "workshop.html"))
            assert "Mac 앱 1.10" in page and "Mac 앱 1.9" not in page
            assert "학생용 HTML" in page and "정답과 비공개 테스트" in page
            assert "자동 저장 켜기" in page and "공식 제출" in page
            assert set(re.findall(r'href="([^"]+)"', page)) == expected - {"START.html", "SHA256SUMS"}
            assert archive.read(demo.NAME + "/workshop.html") == b"quiz"
            assert sha256(archive.read(demo.NAME + "/classroom.html")).hexdigest() == demo.CLASSROOM_SHA256
        else:
            assert "비공개 초안" in page
        assert sorted(archive.namelist()) == sorted(demo.NAME + "/" + name for name in expected)
        assert {entry.compress_type for entry in archive.infolist()} == {
            ZIP_DEFLATED if target == 41 else ZIP_STORED}
    assert f"R10.49.{target} 표준판" in page and "표준판 2회 측정" in page
    assert f"R10.49.{target - 1}" not in page and ("버전별 측정 결과 비교" in page) == comparison
    assert "분반 수업 시작" in page
    assert "@@" not in page and "connect-src 'none'" in page
    assert ".toFixed(3)" in page and ".toFixed(2)" not in page
    assert json.loads(re.search(r"const trials = (.+);", page)[1]) == {
        "first": {"visible": 2, "receipt": 2}, "final": {"visible": 30.001, "receipt": 2},
    }
    for tag in ("script", "style"):
        content = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        assert "sha256-" + b64encode(sha256(content).digest()).decode() in page
    with pytest.raises(ValueError):
        demo.materials(root, records=records)  # No implicit upgrade of the .39 default.
    if target == 41:
        from scripts import prepare_python_class_tour as tour
        monkeypatch.setattr(tour, "document", lambda: "Unreviewed classroom data")
        with pytest.raises(ValueError, match="검토된 수업"):
            demo.build(root, root / "changed", target=target, records=records)
        (root / "workshop.html").write_bytes(b"Unreviewed code")
        with pytest.raises(ValueError, match="workshop.html"):
            demo.build(root, root / "changed", target=target, records=records)
        assert not (root / "changed").exists()


def test_preserve_issued_40_launch_and_results_pages():
    from scripts import build_transfer_room as room
    folder = Path(room.__file__).parent / "distribution_inputs"
    current = [folder / "classroom-4940" / item for item in ("trial40", "repeat40")]
    before = [folder / "classroom-4939" / item for item in ("trial39", "repeat39")]
    summary = demo.class_waits(room.load_measurements(current), target=40)
    page = demo._render_panel(40, summary, count=2, comparison=True)
    assert sha256(page).hexdigest() == "14723cc5a252fe0bacf4342303a1ffe4304570c031929e216de4b42c36b37fd3"
    results = demo.faculty_results(room.measurement_page(current, before))
    assert sha256(results).hexdigest() == "a6954c62f909d8faadcb43b29eeeddb8e1c182b09b69e75eb670bebca76c1367"
