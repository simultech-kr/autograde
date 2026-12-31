"""Keep the offline faculty preview restricted to the checked synthetic lesson."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_showcase as preview
finally:
    sys.path.pop(0)

sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]
image = runpy.run_path(str(Path(__file__).with_name("test_build_faculty_tour.py")))["_image"]


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for i, name in enumerate(preview.tour.CLASS_SCREENS):
        (root / name).write_bytes(image(i))
    pin, _ = preview.tour._screens(root, preview.tour.CLASS_SCREENS)
    monkeypatch.setattr(preview.tour, "CLASS_REVIEWED", pin)
    (root / "trial.json").write_text(json.dumps(dict(preview.tour.CLASS_TRIAL, notes="private trial memo")))
    (root / "answer.zip").write_bytes(b"private key")
    record = sample(8, students=20)
    record["runs"][0]["checks"].update(dict.fromkeys(preview.report.REQUIRED, True))
    record.update(kit_sha256=preview.MAC_10490_KIT, runner_sha256=preview.MAC_10490_RUNNER,
                  image_sha256="457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
    (root / "record.json").write_text(json.dumps(record))
    return root, root / "record.json", root / "presentation.zip"


def test_showcase_is_self_contained_and_leaves_answers_and_private_data_out(lesson):
    root, metrics, dest = lesson
    digest = preview.build(root, metrics, dest)
    assert digest == sha256(dest.read_bytes()).hexdigest()
    assert digest == preview.build(root, metrics, root / "copy.zip")
    with ZipFile(dest) as archive:
        urls = re.findall('href="([^"]+)"', archive.read("START.html").decode())
        assert urls == ["lesson.html", preview.CURRENT_CLASSROOM, "writing.html"]
        assert sorted(archive.namelist()) == sorted(["START.html", *urls])
        for name in urls:
            html = archive.read(name).decode()
            assert re.findall('href="([^"]+)"', html) == ["START.html"]
            assert not any(token in html for token in ("https:", "http:", "fetch(", "document.cookie", "localStorage"))
        assert "10.49.0 모의 수업 기록" in archive.read("START.html").decode()
        assert "Mac 모의 수업 측정 · R10.49" in archive.read("START.html").decode()
        assert "R10.49" in archive.read(preview.CURRENT_CLASSROOM).decode()
        assert b"private trial memo" not in archive.read("lesson.html")
        assert "모의 수업 통과" in archive.read(preview.CURRENT_CLASSROOM).decode()
        assert "화면 시안" in archive.read("writing.html").decode()
    with pytest.raises(FileExistsError):
        preview.build(root, metrics, dest)
    assert digest == sha256(dest.read_bytes()).hexdigest()


@pytest.mark.parametrize("defect", ["identity", "screen", "kit", "students", "evidence"])
def test_rejects_inconsistent_runs_before_creating_the_zip(lesson, defect):
    root, metrics, dest = lesson
    record = json.loads(metrics.read_bytes())
    if defect == "screen":
        (root / preview.tour.CLASS_SCREENS[0]).write_bytes(image(10))
    elif defect == "identity":
        (root / "trial.json").write_text(json.dumps(dict(preview.tour.CLASS_TRIAL, synthetic=False)))
    elif defect == "kit":
        record["kit_sha256"] = "f" * 64
    elif defect == "students":
        record["runs"][0]["web_capacity"]["students"] = 19
    else:
        del record["runs"][0]["checks"]["receipt_feedback"]
    metrics.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        preview.build(root, metrics, dest)
    assert not dest.exists()


def test_no_mixing_of_older_measurements_and_new_app(lesson, monkeypatch):
    root, metrics, dest = lesson
    record = json.loads(metrics.read_bytes())
    older = preview.release
    pins = older.RELEASES[preview.VERSION]
    record.update(kit_sha256=pins[older.KIT], runner_sha256=pins[older.RUNNER])
    metrics.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="R10.49"):
        preview.build(root, metrics, dest)
    assert not dest.exists()
    monkeypatch.setattr(preview.tour, "CLASS_1048_REVIEWED", preview.tour.CLASS_REVIEWED)
    previous = dict(preview.tour.CLASS_TRIAL, release="R10.48.0",
                    application_sha256="f500a87912f33296afcca79be431e525ed522528e6d67ff2860c74fea8de36e0")
    (root / "trial.json").write_text(json.dumps(previous))
    preview.build(root, metrics, dest)
    with ZipFile(dest) as archive:
        assert "이전 버전 측정 기록" in archive.read("START.html").decode()
        assert "이전 버전 R10.48의 측정 기록" in archive.read(preview.CLASSROOM).decode()


def test_public_runtime_must_be_authenticated_before_unpacking(lesson, monkeypatch):
    root, record, dest = lesson
    invalid = root / "unapproved.zip"
    invalid.write_bytes(b"not a lab archive")
    monkeypatch.setattr(preview.field, "_public_runtime", lambda _: pytest.fail("unverified runtime parsed"))
    with pytest.raises(ValueError, match="wrong Python lab"):
        preview.build(root, record, dest, lab=invalid)
    assert not dest.exists()
    with pytest.raises(ValueError, match="실습 파일"):
        preview.build(root, record, dest, institution=True)


@pytest.fixture
def public_runtime(lesson, monkeypatch):
    root, record, dest = lesson
    bridge = "<script>/*mock bridge*/</script>"
    audit = preview.inventory
    base = [dict(title=f"Component {i}", text=f"</pre><script>unsafe</script> {i}",
                 url=f"https://example.org/{i}") for i in range(9)]
    runtime = dict(bridge=bridge, worker="worker", assets={}, notices=base, pyodide="0.27.7", version="3.12.7")
    pins = audit.NOTICES["verify_runtime"].__globals__
    monkeypatch.setitem(pins, "_SCRIPTS", {k: audit.digest(runtime[k].encode()) for k in ("bridge", "worker")})
    monkeypatch.setitem(pins, "_ASSETS", {})
    monkeypatch.setitem(pins, "_ORIGINAL", audit.canonical(base))
    monkeypatch.setitem(audit.BROWSER, "NOTICES", [
        (str(i), n["title"], f"fixture/{i}", audit.digest(n["text"].encode())) for i, n in enumerate(base)])
    monkeypatch.setattr(audit, "FULL_DIGEST", audit.canonical(base + audit.NOTICES["extra_notices"]()))
    lab = root / "approved.zip"
    lab.write_bytes(b"sample")
    monkeypatch.setattr(preview.release.reference, "_check_lab", lambda raw: raw == b"sample" or pytest.fail())
    monkeypatch.setattr(preview.field, "_public_runtime", lambda raw: runtime)
    return lab, runtime


def test_hands_on_variant_exposes_only_practice_inputs_and_authenticated_js(lesson, public_runtime):
    root, record, dest = lesson
    lab, runtime = public_runtime
    bridge = runtime["bridge"]
    preview.build(root, record, dest, lab=lab)
    with ZipFile(dest) as archive:
        assert set(archive.namelist()) == {"START.html", "lesson.html", preview.CURRENT_CLASSROOM}
        intro = archive.read("START.html").decode()
        assert "lesson.html#history" in intro
        assert "<script>" not in intro and "&lt;script&gt;unsafe" in intro
        page = archive.read("lesson.html").decode()
    assert "private trial memo" not in page and 'id="code"' in page and "practicechange" in page
    payload = json.loads(page.split('id="lab-data">')[1].split('</script>', 1)[0])
    assert len(runtime["notices"]) == 9 and len(payload["notices"]) == 14
    assert payload["notices"] == runtime["notices"] + preview.inventory.NOTICES["extra_notices"]()
    encoded, = re.findall('href="data:application/zip;base64,([^"]+)"', intro)
    with ZipFile(BytesIO(b64decode(encoded, validate=True))) as z:
        assert len(z.namelist()) == 14
        assert sorted(z.read(k) for k in z.namelist()) == sorted(row["text"].encode() for row in payload["notices"])
    assert [(int(row["input"]), int(row["output"])) for row in payload["cases"]] == [(30, 0), (50, 1000), (31, 500)]
    assert all(row.keys() == {"input", "output", "hint"} for row in payload["cases"])
    assert set(payload) == {*runtime, "cases"}
    assert "connect-src 'none'" in page and "worker-src blob:" in page
    assert "allow-same-origin" not in page and "unsafe-inline" not in page
    for block in (page.split("<script>")[1].split("</script>")[0],
                  page.split("<style>")[1].split("</style>")[0], bridge[8:-9]):
        assert "'sha256-" + b64encode(sha256(block.encode()).digest()).decode() + "'" in page
    with pytest.raises(ValueError, match="R10.49.2"):
        preview.pages(root, record, lab=lab, institution=True)


@pytest.mark.parametrize("fault", ["base", "partial", "studio", "digest", "worker", "duplicate-name"])
def test_incomplete_or_modified_runtime_never_creates_a_workshop(lesson, public_runtime, monkeypatch, fault):
    root, record, dest = lesson
    lab, runtime = public_runtime
    audit = preview.inventory
    if fault == "base":
        runtime["notices"][2]["text"] += "!"
    elif fault == "partial":
        runtime["notices"].append(audit.NOTICES["extra_notices"]()[0])
    elif fault == "studio":
        wrong = root / "wrong.json"
        wrong.write_text("[]")
        monkeypatch.setattr(audit, "STUDIO_NOTICES", str(wrong))
    elif fault == "digest":
        monkeypatch.setattr(audit, "FULL_DIGEST", "f" * 64)
    elif fault == "worker":
        runtime["worker"] += "!"
    else:
        monkeypatch.setattr(audit, "EXTRAS", ("same",) * 5)
    with pytest.raises(ValueError):
        preview.build(root, record, dest, lab=lab)
    assert not dest.exists()


def test_institution_classroom_report_requires_fresh_staged_evidence(lesson, monkeypatch):
    root, record, dest = lesson
    data = json.loads(record.read_bytes())
    d = data["runs"][0]["web_capacity"]
    data["kit_sha256"], = [k for k,v in preview.web.EDITIONS.items() if v == "R10.49.2 · 표준판"]
    data["runner_sha256"] = preview.trial.TOOLS_PIN
    monkeypatch.setattr(preview, "_practice", lambda _: dict(panel="<section>@@0@@</section>", css="",
                        script="", payload="{}", credits="<details></details>", bridge_hash="'sha256-example'"))
    record.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="R10.49.2"):
        preview.build(root, record, dest, lab=True, institution=True)
    d["retries"] = {"web_429": 0, "web_busy": 0}
    d["retry_stages"] = dict.fromkeys(preview.report.capacity.WEB_RETRY_STAGES, d["retries"])
    record.write_text(json.dumps(data))
    result = preview.pages(root, record, lab=True, institution=True)
    assert set(result) == {"START.html", "lesson.html", "classroom-20.html"}
    assert "R10.49.2 · 표준판" in result["START.html"].decode()
    assert "10.49.0" in result["lesson.html"].decode()
    assert "R10.49.2 · 표준판" in result["classroom-20.html"].decode()

    monkeypatch.setattr(preview.tour, "CLASS_10492_REVIEWED", preview.tour.CLASS_REVIEWED)
    with pytest.raises(ValueError, match="10.49.2"):
        preview.pages(root, record, lab=True, institution=True)
    info = root / "trial.json"
    info.write_text(json.dumps(preview.tour.CLASS_10492_TRIAL))
    result = preview.pages(root, record, lab=True, institution=True)
    assert "Mac 앱 10.49.2" in result["START.html"].decode()
    assert "세 파일 한 번에 저장" in result["lesson.html"].decode()
    assert "10.49.0" not in result["lesson.html"].decode()
    info.write_text(json.dumps(dict(preview.tour.CLASS_10492_TRIAL, pending_export_blocked=False)))
    with pytest.raises(ValueError, match="10.49.2"):
        preview.pages(root, record, lab=True, institution=True)


def test_case_review_requires_specific_edition_and_reviewed_notices(lesson, monkeypatch):
    root, record, dest = lesson
    monkeypatch.setattr(preview, "_practice", lambda _: dict(panel="<section>@@0@@</section>", css="",
                        script="", payload="{}", credits="<details></details>", bridge_hash="'sha256-example'"))
    args = dict(lab=True, institution=True, case_review=root)

    with pytest.raises(ValueError, match="Mac 10.49.2"):
        preview.pages(root, record, **args)
    monkeypatch.setattr(preview.tour, "CLASS_10492_REVIEWED", preview.tour.CLASS_REVIEWED)
    (root / "trial.json").write_text(json.dumps(preview.tour.CLASS_10492_TRIAL))
    data = json.loads(record.read_bytes())
    stats = data["runs"][0]["web_capacity"]
    stats["retries"] = {"web_429": 0, "web_busy": 0}
    stats["retry_stages"] = dict.fromkeys(preview.report.capacity.WEB_RETRY_STAGES, stats["retries"])
    data["runner_sha256"] = preview.trial.TOOLS_PIN
    for edition in ("R10.49.2 · 표준판", "R10.49.3 · Google 선택판"):
        data["kit_sha256"], = [k for k, v in preview.web.EDITIONS.items() if v == edition]
        record.write_text(json.dumps(data))
        with pytest.raises(ValueError, match="R10.49.3"):
            preview.build(root, record, dest, **args)
        assert not dest.exists()
    data["kit_sha256"], = [k for k, v in preview.web.EDITIONS.items() if v == "R10.49.3 · 표준판"]
    record.write_text(json.dumps(data))
    pins = {}
    for i, key in enumerate(preview.REVIEW_IMAGES):
        raw = image(i + 1)
        (root / (key + ".png")).write_bytes(raw)
        pins[key] = sha256(raw).hexdigest()
    with pytest.raises(ValueError, match="캡처"):
        preview.build(root, record, dest, **args)
    assert not dest.exists()
    monkeypatch.setattr(preview, "REVIEW_IMAGES", pins)
    files = preview.pages(root, record, **args)
    assert set(files) == {"START.html", "lesson.html", "classroom-20.html", "case-review.html"}
    assert "Mac 앱 10.49.2" in files["START.html"].decode()
    assert "R10.49.3" in files["classroom-20.html"].decode()
    review = files["case-review.html"].decode()
    assert review.count("data:image/png;base64,") == 3 and "@@" not in review
    assert "img-src data:" in review and "<script" not in review and "private key" not in review
    assert "오류 찾기와 수정 결과 보기" in review
