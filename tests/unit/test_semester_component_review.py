"""The Mac notice handout must contain only the verified report, page, checks and original texts."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import importlib.util
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("notices", ROOT / "scripts/build_semester_component_review.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()
        self.rows = []

    def handle_starttag(self, tag, attrs):
        params = dict(attrs)
        assert "src" not in params
        if tag == "a":
            self.paths.add(params["href"])
        if tag == "details":
            self.rows.append(params["data-scope"].split())


@pytest.fixture
def approved():
    base = ROOT / "build/python-class-demo"
    review = base / "semester-institution-r1020/delivery/institution/Autograde-Class-Mac-Review-R10.20.zip"
    comparison = base / "python-handoff-041/checks/component-continuity.json"
    if not review.is_file() or not comparison.is_file():
        pytest.skip("Requires the approved offline Mac reports")
    return review, comparison


@pytest.mark.parametrize("mode", ["report", "archive", "output"])
def test_reject_wrong_hash_before_reading_zip(tmp_path, monkeypatch, mode):
    root = tmp_path.resolve()
    candidate = root / (builder.NAME + ".zip")
    review = root / "review"
    report = root / "comparison"
    review.write_bytes(b"unknown archive")
    report.write_bytes(b"{}")
    monkeypatch.setattr(builder, "REVIEW_SIZE", review.stat().st_size)
    monkeypatch.setattr(builder, "REPORT_SIZE", report.stat().st_size)
    monkeypatch.setattr(builder, "ZipFile", lambda *args: pytest.fail("unverified input opened"))
    if mode == "archive":
        monkeypatch.setattr(builder, "REPORT_PIN", sha256(report.read_bytes()).hexdigest())
        monkeypatch.setattr(builder, "_validate", lambda _: None)
    if mode == "output":
        candidate.write_bytes(b"keep")
    with pytest.raises(ValueError, match="검토|hash mismatch|경로"):
        builder.build(review, report, candidate)
    assert candidate.read_bytes() == b"keep" if mode == "output" else not candidate.exists()


@pytest.mark.parametrize("altered", ["missing", "hash", "null", "duplicate"])
def test_each_notice_is_individually_required(altered):
    stream = io.BytesIO()
    name = "notices/browser/x.txt"
    raw = b"notice" if altered != "null" else b"notice\0"
    with ZipFile(stream, "w") as package:
        if altered != "missing":
            package.writestr(builder.REVIEW + name, raw)
        if altered == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate"):
                package.writestr(builder.REVIEW + name, raw)
    pin = sha256(raw).hexdigest() if altered != "hash" else "1" * 64
    with pytest.raises(ValueError, match="원문"):
        list(builder._entries(stream, {name: pin}))


def test_disallow_external_and_parent_paths_and_approval_flags(approved):
    _, comparison = approved
    report = json.loads(comparison.read_bytes())
    for key in ("production_approved", "license_review_complete", "publisher_signed", "notarized"):
        with pytest.raises(ValueError):
            builder._validate(report | {key: True})
    for name in ("https://some.invalid/a.txt", "notices/../x.txt", "notices/x.html"):
        altered = json.loads(comparison.read_bytes())
        old = altered["components"][0]["links"][0][1]
        altered["components"][0]["links"][0][1] = name
        altered["notices"][name] = altered["notices"].pop(old)
        with pytest.raises(ValueError):
            builder._validate(altered)


def test_real_review_is_complete_reproducible_and_restricted_to_text(approved, tmp_path):
    source, report = approved
    out = tmp_path.resolve() / (builder.NAME + ".zip")
    result = builder.build(source, report, out)
    assert result == dict(sha256="43ace579e92c88b5eb60e3927c1243d8705ab6c23fbbee29d4d489ac3296f73b",
                          size=3771188, notices=682, files=685, production_approved=False)
    expected = json.loads(report.read_bytes())["notices"]
    with ZipFile(out) as package:
        prefix = builder.NAME + "/"
        assert all(n.startswith(prefix) for n in package.namelist())
        files = {n.removeprefix(prefix): package.read(n) for n in package.namelist()}
        assert len(files) == len(package.namelist()) == 685
    sums = files.pop("SHA256SUMS").decode().splitlines()
    assert sums == [f"{sha256(blob).hexdigest()}  {name}" for name, blob in sorted(files.items())]
    assert files.pop(builder.REPORT_NAME) == report.read_bytes()
    html = files.pop("START.html").decode()
    assert {name: sha256(data).hexdigest() for name, data in files.items()} == expected
    page = Links()
    page.feed(html)
    assert page.paths == set(expected) | {"#top", "SHA256SUMS", builder.REPORT_NAME}
    for category, count in (("priority", 26), ("own", 5), ("unassigned", 10), ("all", 1423)):
        assert sum(category in scopes for scopes in page.rows) == count
    assert "default-src 'none'" in html and "배포 승인 전" in html
    for tag in ("style", "script"):
        body, = re.findall(fr"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
