"""R10.23 Mac IDE evidence. All cases except the real assembly are synthetic."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "build/python-class-demo"
FOLDER = BASE / "python-release-r1023"
INPUTS = dict(
    mac=FOLDER / "instructor/Autograde-Class-Mac-arm64.zip",
    notices=FOLDER / "institution/Autograde-Class-Notices-R10.23.zip",
    baseline_review=BASE / "semester-institution-r1020/delivery/institution/Autograde-Class-Mac-Review-R10.20.zip",
    cache=BASE / "semester-institution-r1019/qa/new-public",
)
atomic_publish = pytest.mark.skipif(
    sys.platform != "darwin" and not sys.platform.startswith("linux"),
    reason="The internal publisher requires macOS renamex_np or Linux renameat2",
)


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import semester_notice_followup
    return semester_notice_followup


@pytest.fixture
def pair(tool, monkeypatch):
    monkeypatch.setattr(tool.current, "_validate", lambda _data: None)
    row = dict(group="Mac 학생 IDE", attention=["선언 확인"], name="example")
    report = dict(schema="autograde.semester-review.v1", release="R10.20", rows=[row], unassigned=[["a", "b"]],
                  payload=dict(ide_version="0.5.38"), license_review_complete=False, production_approved=False,
                  ide_summary=dict(extension="0.5.38", artifacts=[dict(path="Autograde IDE.app.zip", sha256=tool.IDE_PIN)],
                                   origins_path=tool.board.variants.ORIGINS))
    anchor = dict(sha256=tool.IDE_PIN, baseline_sha256=tool.IDE_PIN, identical=True, path=tool.IDE_PATH)
    current = dict(components=[dict(row, evidence="Mac 학생 IDE")], unassigned=[["a", "b"]],
                   application=dict(ide_version="0.5.38"), anchors={"Mac 학생 IDE": anchor})
    return report, current


@pytest.mark.parametrize("fault", ["release", "version", "archive", "identical", "path", "nested",
                                   "approval", "missing", "evidence", "change"])
def test_pair_must_match_the_known_ide_and_review_before_classification(tool, pair, fault):
    report, current = pair
    tool._match(report, current)
    if fault == "release":
        report["release"] = "R10.19"
    elif fault == "version":
        report["ide_summary"]["extension"] = "0.5.37"
    elif fault == "archive":
        report["ide_summary"]["artifacts"][0]["sha256"] = "b" * 64
    elif fault == "identical":
        current["anchors"]["Mac 학생 IDE"]["identical"] = False
    elif fault == "path":
        current["anchors"]["Mac 학생 IDE"]["path"] = "../IDE.zip"
    elif fault == "nested":
        current["unassigned"][0][1] = "wrong"
    elif fault == "approval":
        report["production_approved"] = True
    elif fault == "missing":
        current["components"].clear()
    elif fault == "evidence":
        current["components"][0]["evidence"] = "교수자 서버"
    else:
        current["components"][0]["name"] = "replacement"
    with pytest.raises(ValueError):
        tool._match(report, current)


@pytest.mark.parametrize("module", ["variants", "paths"])
@pytest.mark.parametrize("fault", ["default", "legacy", "version", "release", "approved", "nonbool"])
def test_new_pair_is_explicit_and_never_a_general_bypass(tool, pair, module, fault):
    report, _ = pair
    mode = dict(baseline_1020=True)
    if fault == "default":
        mode = {}
    elif fault == "legacy":
        report["release"] = "R10.19"
        report["ide_summary"]["extension"] = "0.5.37"
    elif fault == "version":
        report["ide_summary"]["extension"] = "0.5.37"
    elif fault == "release":
        report["release"] = "R10.23"
    elif fault == "approved":
        report["license_review_complete"] = True
    elif fault == "nonbool":
        mode = dict(baseline_1020="R10.20")

    def fail(path):
        pytest.fail("unexpected read " + path)

    with pytest.raises(ValueError):
        getattr(tool.board, module).assess(report, fail, fail, **mode)


def test_cache_is_exact_and_offline(tool, tmp_path, monkeypatch):
    cache = tmp_path.resolve()
    for key in tool.board.SOURCES:
        (cache / key).write_bytes(key.encode())
    manifest = {k: sha256(k.encode()).hexdigest() for k in tool.board.SOURCES}
    monkeypatch.setattr(tool, "CACHE_PIN", sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest())
    assert len(tool._cache(cache)) == 20
    (cache / "tag.json").write_bytes(b"other")
    with pytest.raises(ValueError):
        tool._cache(cache)


@pytest.mark.parametrize("path", ["../unexpected.txt", "evidence/../changed.txt", "evidence/payload.py",
                                  "review/notices/file.wasm", "/tmp/example", "review/notices//changed.txt"])
def test_unexpected_files_never_reach_delivery(tool, tmp_path, path):
    output = tmp_path.resolve() / "new"
    with pytest.raises(ValueError):
        tool._bundle({"START.html": b"ok", path: b"rejected"}, output)
    assert not output.exists()


@atomic_publish
def test_reproducible_and_refuses_existing_or_symbolic_destinations(tool, tmp_path):
    root = tmp_path.resolve()
    files = {"START.html": b"ok", "evidence/data.json": b"{}"}
    digest = tool._bundle(files, root / "one")
    assert tool._bundle(files, root / "two") == digest
    link = root / "link"
    link.symlink_to(root / "one")
    for target in (root / "one", link):
        with pytest.raises(ValueError):
            tool.build(mac=None, baseline_review=None, notices=None, cache=None, output=target)
    assert sha256((link / (tool.NAME + ".zip")).read_bytes()).hexdigest() == digest


def test_escapes_report_text_and_never_offers_approval(tool):
    result = dict(rows=[dict(id="P01", category="demo", group="우선 검토", name="<script>", action="a",
                             finding="b", location="<tag>", evidence=[])], mac_sha256="mac", ide_sha256="ide",
                  notices_sha256="notices", baseline_review_sha256="report", public_inputs_sha256="public", **tool.FLAGS)
    page = tool.render(result).decode()
    assert "<script>" not in page and "&lt;script&gt;" in page and "&lt;tag&gt;" in page
    assert "default-src 'none'" in page and "@STYLE@" not in page
    for key in tool.FLAGS:
        with pytest.raises(ValueError):
            tool.render(dict(result, **{key: True}))


def test_untrusted_prior_review_rejected_before_other_reads(tool, tmp_path):
    fake = tmp_path.resolve() / "report"
    fake.write_bytes(b"wrong")
    with pytest.raises(ValueError):
        tool._inputs(fake, None)


def test_unknown_archive_fails_before_any_container_parsing(tool, tmp_path, monkeypatch):
    fake = tmp_path.resolve() / "evidence.zip"
    fake.write_bytes(b"0" * tool.DELIVERY_SIZE)
    monkeypatch.setattr(tool, "ZipFile", lambda *args: pytest.fail("parsed an untrusted ZIP"))
    with pytest.raises(ValueError):
        tool.check(fake)


def test_existing_folder_is_never_used_for_in_place_output(tool, tmp_path):
    output = tmp_path.resolve()
    sentinel = output / "keep"
    sentinel.write_bytes(b"original")
    with pytest.raises(ValueError):
        tool.build(mac=None, baseline_review=None, notices=None, cache=None, output=output)
    assert list(output.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == b"original"


@atomic_publish
@pytest.mark.skipif(not all(p.exists() for p in INPUTS.values()), reason="Requires exact R10.20 and R10.23 archives")
def test_real_offline_classification_and_every_exported_reference(tool, tmp_path):
    output = tmp_path.resolve() / "actual"
    result = tool.build(output=output, **INPUTS)
    archive = output / result["archive"]
    assert sha256(archive.read_bytes()).hexdigest() == result["sha256"]
    assert tool.check(archive) == result
    folder = output / tool.NAME
    report = json.loads((folder / "report.json").read_bytes())
    assert report["references"] == {"ide": 117, "review": 56, "supplement": 14}
    assert report["pending_reviews"] == len(report["rows"]) == 36
    assert all(report[k] is result[k] is False for k in tool.FLAGS)
    groups = Counter(row["group"] for row in report["rows"])
    assert groups == {"추가 경로": 10, "우선 검토": 26}
    assert len({r["id"] for r in report["rows"]}) == 36
    assert len({r["location"] for r in report["rows"]}) == 36
    assert sum(r["category"] == "하위 고지" for r in report["rows"]) == 9
    icon, = [r for r in report["rows"] if r["category"] == "아이콘"]
    assert icon["location"].endswith("fileicons/images/license.svg")
    references = set()
    for row in report["rows"]:
        assert row["action"] and row["finding"] and row["evidence"]
        for proof in row["evidence"]:
            if proof["source"] == "ide":
                continue
            name = ("review/" if proof["source"] == "review" else "") + proof["path"]
            assert sha256((folder / name).read_bytes()).hexdigest() == proof["sha256"]
            references.add(name)
    with ZipFile(archive) as z:
        expected = references | {"report.json", "START.html", "SHA256SUMS"}
        assert Counter(z.namelist()) == Counter(tool.NAME + "/" + k for k in expected)
        checks = {name: digest for digest, name in (line.split("  ") for line in
                  (folder / "SHA256SUMS").read_text().splitlines())}
        assert checks.keys() == expected - {"SHA256SUMS"}
        for key, digest in checks.items():
            data = z.read(tool.NAME + "/" + key)
            assert data == (folder / key).read_bytes() and sha256(data).hexdigest() == digest
    page = (folder / "START.html").read_text()
    for url in re.findall('href="([^"]+)"', page):
        assert f'id="{url[1:]}"' in page if url.startswith("#") else url in expected
    assert len(re.findall("<article ", page)) == 36
    assert not any(n.endswith((".wasm", ".node", ".py", ".svg", ".tgz")) for n in references)
