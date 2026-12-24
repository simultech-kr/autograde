"""Offline, bounded faculty reports for verified web classroom rehearsals."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[2]
renderer = runpy.run_path(str(ROOT / "scripts/render_faculty_capacity.py"))
rehearsal = runpy.run_path(str(Path(__file__).with_name("test_render_python_web_capacity.py")))["rehearsal"]


@pytest.fixture
def record():
    item = rehearsal()
    item.update(kit_sha256=renderer["KIT"], runner_sha256=renderer["RUNNER"], image_sha256=renderer["IMAGE"])
    run = item["runs"][0]
    run["checks"]["browser_practice"] = True
    run["web_capacity"].update(students=60, submissions=120, replays=24, improved=30, regressed=30,
                               portal_results=120, previous_verified=60, verified_logouts=60,
                               practice_downloads=60, web_submissions=120)
    return item


def pin(record, monkeypatch):
    data = json.dumps(record).encode()
    monkeypatch.setitem(renderer["render"].__globals__, "REPORT", sha256(data).hexdigest())
    return data


def test_faculty_report_is_offline_scoped_and_reproducible(record, monkeypatch, tmp_path):
    data = pin(record, monkeypatch)
    source, target = tmp_path / "private.json", tmp_path / "report.html"
    source.write_bytes(data)
    result = renderer["build"](source, target)
    page = target.read_text(encoding="utf-8")
    assert result == dict(sha256=sha256(target.read_bytes()).hexdigest(), release="R10.35",
                          synthetic=True, production_approved=False)
    assert target.read_bytes() == renderer["render"](data)
    assert "모의 학생 60명의 웹 제출 120건" in page and "57명 이상" in page and "운영 승인은 별도" in page
    assert "7.125초" in page and "9.875초" in page and "하락 30명" in page
    assert "<script" not in page and "https://" not in page and str(tmp_path) not in page
    css = page.split("<style>")[1].split("</style>")[0]
    assert b64encode(sha256(css.encode()).digest()).decode() in page
    with pytest.raises(ValueError):
        renderer["build"](source, target)
    with pytest.raises(ValueError):
        renderer["render"](data + b"\n")


@pytest.mark.parametrize(("prefix", "version"), [
    ("DRAFT", "R10.36"), ("STOP", "R10.37"), ("STUDIO", "R10.38"), ("SEMESTER", "R10.39"),
    ("RECOVERY", "R10.40"), ("RESUME", "R10.41"),
])
def test_classroom_report_is_bound_to_both_installer_and_runner(record, monkeypatch, tmp_path, prefix, version):
    if version in ("R10.39", "R10.40", "R10.41"):
        record["runs"][0]["checks"]["semester_checker"] = True
    data = json.dumps(record).encode()
    settings = renderer["render"].__globals__
    monkeypatch.setitem(settings, prefix + "_REPORT", sha256(data).hexdigest())
    with pytest.raises(ValueError):
        renderer["render"](data)
    record.update(kit_sha256=renderer[prefix + "_KIT"])
    data = json.dumps(record).encode()
    monkeypatch.setitem(settings, prefix + "_REPORT", sha256(data).hexdigest())
    with pytest.raises(ValueError):
        renderer["render"](data)
    record.update(runner_sha256=renderer[prefix + "_RUNNER"])
    data = json.dumps(record).encode()
    monkeypatch.setitem(settings, prefix + "_REPORT", sha256(data).hexdigest())
    source, target = tmp_path / "rehearsal.json", tmp_path / "demo.html"
    source.write_bytes(data)
    assert renderer["build"](source, target)["release"] == version
    html = target.read_text()
    assert "기관 평가판 " + version in html and "R10.35" not in html
    assert ("파일 대조 도구" in html) == (version in ("R10.39", "R10.40", "R10.41"))
    for suffix in ("_KIT", "_RUNNER", "_REPORT"):
        assert settings[prefix + suffix] in html


@pytest.mark.parametrize("missing", ["semester_checker", "browser_practice"])
@pytest.mark.parametrize("prefix", ["SEMESTER", "RECOVERY", "RESUME"])
def test_semester_report_requires_both_checks(record, monkeypatch, missing, prefix):
    record.update(kit_sha256=renderer[prefix + "_KIT"], runner_sha256=renderer[prefix + "_RUNNER"])
    checks = record["runs"][0]["checks"]
    checks["semester_checker"] = True
    del checks[missing]
    data = json.dumps(record).encode()
    monkeypatch.setitem(renderer["render"].__globals__, prefix + "_REPORT", sha256(data).hexdigest())
    with pytest.raises(ValueError):
        renderer["render"](data)


@pytest.mark.parametrize("kit,runner", [("RESUME", "RECOVERY"), ("RECOVERY", "RESUME")])
def test_reject_mixed_resume_installation_and_runner_even_with_valid_checks(record, kit, runner):
    record["runs"][0]["checks"]["semester_checker"] = True
    record.update(kit_sha256=renderer[kit + "_KIT"], runner_sha256=renderer[runner + "_RUNNER"])
    with pytest.raises(ValueError):
        renderer["CAPACITY"]["validate"](json.dumps(record).encode(), record["kit_sha256"], record["runner_sha256"])


@pytest.mark.parametrize("invalid", ["unchecked", "private", "runner", "image", "approved"])
def test_reject_wrong_evidence_even_if_repinned(record, monkeypatch, invalid):
    if invalid == "unchecked":
        record["runs"][0]["checks"].pop("browser_practice")
    elif invalid == "private":
        record["student"] = "example"
    elif invalid == "approved":
        record["production_approved"] = True
    else:
        record[invalid + "_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        renderer["render"](pin(record, monkeypatch))
