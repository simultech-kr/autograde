"""Exercise the school wizard against local media and synthetic receipt fields."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from scripts.service_school import distribution as intake, lab_page as page


@pytest.fixture(scope="module")
def media():
    supplied = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(supplied or intake.previous.ROOT.parent / "output").resolve()
    if not supplied and not (path / page.template.SOURCE_ZIP).exists():
        pytest.skip("Supply the archived school wizard")
    return path


@pytest.fixture(scope="module")
def html(media):
    return page.render(media).decode()


def test_offline_first_install_only(html, media):
    assert page.render(media) == html.encode()
    assert re.findall('href="(.*?)"', html) == ["../START.html"]
    assert "default-src 'none'" in html and "base-uri 'none'" in html and "form-action 'none'" in html
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    for term in (intake.PREVIOUS, intake.previous.PIN, "recover-upgrade", "kit_sha256", "source_release",
                 "localStorage", "sessionStorage", "fetch(", "XMLHttpRequest"):
        assert term not in html
    assert "verified/status.json" in html and "verified/classroom/receipt.json" in html
    assert "autograde.classroom-practice.v1" in html and "autograde.classroom-review.v2" in html
    assert all(t in html for t in ("연습 ZIP 수신", "중단된 채점 확인", "백업과 복구", "별도 시험 경로", "실물 PC"))


def test_only_current_pins(html):
    line, = re.findall(r"^const cfg = (.+);$", html, re.M)
    config = json.loads(line)
    assert config == dict(images=intake.kit.school_grader.IMAGES, receiver=intake.PIN,
                          lab=page.tools.LAB_PIN, seat=page.tools.SEAT_PIN,
                          manifests={"standard": "5086fdcfd69b1efb", "google": "b647343cccb41c05"})
    assert 'const version = "81c570880dc0";' in html


@pytest.mark.parametrize("origin, name", [(intake, "PIN"), (page.tools, "LAB_PIN"), (page.tools, "SEAT_PIN")])
def test_refuse_mixed_programs(media, monkeypatch, origin, name):
    monkeypatch.setattr(origin, name, "f" * 64)
    with pytest.raises(ValueError):
        page.render(media)


def test_refuse_changed_template(media, tmp_path):
    archive = page.template.SOURCE_ZIP
    (tmp_path / archive).write_bytes((media / archive).read_bytes() + b"extra")
    with pytest.raises(ValueError):
        page.render(tmp_path.resolve())


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js required for the offline reader")
def test_status_and_receipt_pairing(html):
    # Run the real file callbacks in alternating order without a browser, network,
    # installer, or clock-dependent samples. Replace only the browser file inputs.
    script, = re.findall(r"<script>(.*?)</script>", html, re.S)
    script = script.split("function clearServer() {")[0] + """
    Date.now = () => Date.parse("2026-01-03T08:02:00Z");
    const prepare = {}, matched = {dataset:{}}, readers = {};
    const document = {getElementById: id => ({prepare,matched}[id])};
    input = (id,title,read,clear) => {readers[id] = raw => {clear(); read(raw);};};
    orderInputs();
    const results = JSON.parse(require("fs").readFileSync(0,"utf8")).map(([a,b]) => {
      status = receipt = edition = null;
      match();
      try {
        readers[a[0]](a[1]);
        if (!prepare.disabled) return "partial";
        readers[b[0]](b[1]);
        return prepare.disabled ? null : [edition,receipt.target];
      } catch { return null; }
    });
    process.stdout.write(JSON.stringify(results));
    })();
    """
    status = dict(schema="autograde.dispatch-status.v1", dispatch_sha256="a"*64, request_sha256="b"*64,
                  state="active", issued_at="2026-01-03T08:00:00Z")
    cases, expected = [], []

    def pair(snapshot, report, accepted=False):
        files = [["statusIn", intake.receipt.encode(snapshot).decode()],
                 ["receiptIn", intake.receipt.encode(report).decode()]]
        cases.extend([files, files[::-1]])
        expected.extend([[report["edition"], report["target"]] if accepted else None] * 2)

    for edition, target in product(("standard", "google"), ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")):
        count = 507 if edition == "standard" else 508
        receipt = dict(schema="autograde.school-receipt.v1", release="81c570880dc0", ok=True,
                       recipient_matched=True, action="prepare", verified_signatures=3, verified_files=11,
                       dispatch_sha256=status["dispatch_sha256"], receiver_sha256=intake.PIN,
                       issued_at="2026-01-02T00:00:00Z", edition=edition, target=target,
                       runner_image=intake.kit.school_grader.IMAGES[target.split("-")[1]],
                       prepared_server_files=count, **intake.receipt.FLAGS)
        pair(status, receipt, True)
        for delta in (dict(state="cancelled"), dict(state="replaced"), dict(dispatch_sha256="e"*64),
                      dict(issued_at="2026-01-01T23:54:59Z"), dict(issued_at="2026-01-03T08:07:01Z"),
                      dict(request_sha256=""), dict(state=True)):
            pair(dict(status, **delta), receipt)
        for delta in (dict(action="check"), dict(prepared_server_files=count-2), dict(verified_signatures=4),
                      dict(receiver_sha256=intake.previous.PIN), dict(release=intake.PREVIOUS),
                      dict(runner_image="unknown"), dict(recipient_matched=False), dict(verified_files=10),
                      dict(production_approved=True), dict(redistribution_approved=True), dict(installed=0)):
            pair(status, dict(receipt, **delta))
    run = subprocess.run(["node", "-e", script], input=json.dumps(cases), text=True,
                         capture_output=True, check=True, timeout=10)
    assert json.loads(run.stdout) == expected
