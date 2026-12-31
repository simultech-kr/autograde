"""Compare the offline teaching page with all four Ubuntu .59 submission waves."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu receipt checking requires POSIX files", allow_module_level=True)

import refresh_report as report


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
ORIGINAL = ASSETS / "refresh-linux59/capacity40"
PUBLISHED = ASSETS / "refresh59/index.html"
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
WAVES = {"first": "첫 제출", "final": "재제출"}


def test_published_page_rebuilds_offline_and_only_links_to_existing_sections(tmp_path):
    command = [sys.executable, "-ISB", str(Path(report.__file__).resolve())]
    target = tmp_path / "수업 확인.html"
    page = PUBLISHED.read_bytes()
    for args in (["--output", str(target)], ["--check"]):
        child = subprocess.run(command + args, cwd=tmp_path, check=True, capture_output=True, timeout=15)
        assert child.stdout.strip().decode() == sha256(page).hexdigest()
    assert target.read_bytes() == report.render() == page
    target.write_bytes(b"keep")
    retry = subprocess.run(command + ["--output", str(target)], cwd=tmp_path, capture_output=True, timeout=15)
    assert retry.returncode != 0 and target.read_bytes() == b"keep"
    html = page.decode()
    assert "@@DATA@@" not in html and "@@TABLE@@" not in html
    assert "default-src 'none'" in html and "form-action 'none'" in html
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    links = re.findall(r'\b(?:href|src)="([^"]+)"', html)
    assert {"#timing", "#results", "#action"} <= set(links) <= {"#" + name for name in ids}
    assert "R10.49.59" in html and 'lang="ko"' in html


def test_interactive_plot_and_static_table_match_each_receipt_without_extra_fields():
    html = PUBLISHED.read_text(encoding="utf-8")
    payload, = re.findall(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    panels = json.loads(payload, object_pairs_hook=report.gate._unique)
    assert set(panels) == {f"{ed}-{phase}" for ed in EDITIONS for phase in WAVES}
    rows = []
    for edition, name in EDITIONS.items():
        raw = json.loads((ORIGINAL / f"{edition}.json").read_bytes())
        assert raw["edition"] == edition and raw["students"] == 40 and raw["workers"] == 4
        assert raw["refresh"]["samples"] == 80
        for phase, title in WAVES.items():
            wave = raw["waves"][phase]
            durations = [
                raw["metrics"][f"{phase}_receipt_seconds"],
                wave["receipt_to_running_seconds"],
                wave["running_to_graded_seconds"],
                wave["graded_to_publication_seconds"],
                raw["metrics"][f"{phase}_visible_seconds"],
            ]
            assert panels[f"{edition}-{phase}"] == {
                "times": durations,
                "timeline": wave["timeline"],
                "peak": wave["queue_peak"],
                "lag": raw["refresh"]["publication_to_visible_seconds"],
                "late": raw["refresh"]["published_after_minute"],
                "reads": raw["portal_reads"]["requests"],
            }
            assert wave["timeline"][-1][1:] == [0, 0, 0, 40]
            rows.append((f"{name} · {title}", *(f"{durations[i]['p95']:.3f}" for i in (0, 1, 4))))
    static = html.split('<section class="panel" id="results">', 1)[1].split("</section>", 1)[0]
    assert re.findall(r'<th scope="row">([^<]+)</th><td>([^<]+)</td><td>([^<]+)</td><td>([^<]+)</td>', static) == rows


@pytest.fixture
def local_copy(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    for filename in ("standard.json", "google.json", "verified.json"):
        (folder / filename).write_bytes((ORIGINAL / filename).read_bytes())
    monkeypatch.setattr(report, "DATA", folder)
    assert report.render() == PUBLISHED.read_bytes()
    return folder


@pytest.mark.parametrize("edition", EDITIONS)
@pytest.mark.parametrize("rewrite_proof", [False, True])
def test_edits_to_durations_are_refused_even_with_a_matching_rewritten_receipt(local_copy, edition, rewrite_proof):
    path = local_copy / f"{edition}.json"
    row = json.loads(path.read_bytes())
    row["refresh"]["publication_to_visible_seconds"]["p95"] = 0.001
    path.write_text(json.dumps(row), encoding="utf-8")
    if rewrite_proof:
        proof = local_copy / "verified.json"
        changed = json.loads(proof.read_bytes())
        changed["receipts"][path.name] = sha256(path.read_bytes()).hexdigest()
        proof.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError):
        report.render()


@pytest.mark.parametrize("fault", ["missing", "swap", "duplicate", "oversize", "symlink", "hardlink"])
def test_unusable_inputs_stop_generation(local_copy, fault):
    path = local_copy / "google.json"
    if fault == "missing":
        path.unlink()
    elif fault == "swap":
        path.write_bytes((local_copy / "standard.json").read_bytes())
    elif fault == "duplicate":
        path.write_bytes(b'{"edition":"google",' + path.read_bytes()[1:])
    elif fault == "oversize":
        path.write_bytes(b" " * ((128 << 10) + 1))
    elif fault == "symlink":
        path.symlink_to(path.rename(local_copy / "other.json"))
    else:
        os.link(path, local_copy / "alias.json")
    with pytest.raises((OSError, ValueError)):
        report.render()


@pytest.mark.parametrize("slot", ["@@DATA@@", "@@TABLE@@"])
@pytest.mark.parametrize("copies", [0, 2])
def test_template_must_have_one_copy_of_each_slot(tmp_path, monkeypatch, slot, copies):
    text = (report.HERE / "refresh_report.html").read_text(encoding="utf-8")
    (tmp_path / "refresh_report.html").write_text(text.replace(slot, slot * copies), encoding="utf-8")
    monkeypatch.setattr(report, "HERE", tmp_path.resolve())
    with pytest.raises(ValueError):
        report.render()


@pytest.mark.parametrize("unsafe", ["</script>", "&lt;", float("nan")])
def test_renderer_rejects_unsafe_embedded_data_even_after_validation(monkeypatch, unsafe):
    results = report.read_runs()
    results["google"]["waves"]["final"]["timeline"][0][0] = unsafe
    monkeypatch.setattr(report, "read_runs", lambda: results)
    with pytest.raises(ValueError):
        report.render()
