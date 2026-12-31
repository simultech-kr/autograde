"""Receipt validation and provenance of the local Ubuntu handover page. No VM needed."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu release tools", allow_module_level=True)

from scripts import ubuntu_board_restore as page
from scripts.portal_installer import transfer_review
from scripts.ubuntu_boot.reboot_check import encode
from scripts.ubuntu_release import BOARD, COURSE, DEFAULT, resolve


@pytest.fixture(scope="module")
def media():
    root = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not root:
        pytest.skip("Reviewed Ubuntu operations ZIP required")
    return Path(root).resolve(strict=True)


@pytest.fixture(scope="module")
def html(media):
    return page.render(media).decode()


def test_pinned_kit_and_single_offline_page(media, html):
    assert "@@" not in html and BOARD in html and DEFAULT not in html and COURSE not in html
    assert "default-src 'none'" in html and "form-action 'none'" in html and "base-uri 'none'" in html
    for name in ("style", "script"):
        body, = re.findall(f"<{name}>(.*?)</{name}>", html, re.S)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{name}-src 'sha256-{digest}'" in html
    assert not re.search(r'(?:href|src)="(?!#)', html)
    for anchor in re.findall(r'href="#([^"]+)"', html):
        assert html.count(f'id="{anchor}"') == 1
    for risk in ("localStorage", "sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest", "fetch(",
                 "document.cookie", "innerHTML", "eval(", "clipboard.", "file.name"):
        assert risk not in html
    profile = resolve(BOARD)
    assert profile.operations in html
    with ZipFile(media / (profile.kit + ".zip")) as archive:
        tool = archive.read(profile.kit + "/Autograde-Transfer.pyz")
        assert sha256(tool).hexdigest() in html
        manual = archive.read(profile.kit + "/TRANSFER.md").decode()
    for phase in ("source", "target", "restored"):
        assert f"check_move {phase}" in manual and f"check_move {phase}" in html
        for name in ("step", "file", "pin"):
            assert html.count(f'id="{name}-{phase}"') == 1


def test_integrated_intake_selects_only_the_restore_setup(html):
    text = unescape(html)
    assert "--for-restore" not in html and 'cd "$setup/source"' not in text
    assert 'autograde-new/classroom-setup/classroom.local' in text
    assert 'autograde-new/classroom-setup/Autograde-Institution-Python/source' in text
    assert "Autograde-Restore-Setup-" in text and ".pyz inspect --archive " in text
    assert '--directory classroom-setup --source-report "$source_report" --source-sha256 "$source_sha"' in text
    assert "result.google_client_ready=true" in text and "운영 승인서" in text
    assert "이미 복원 대기 중이면" in text
    methods = ("check-google", "start", "status", "proxy-start", "check")
    last = text.index('check_move restored')
    for method in methods:
        last = text.index(f'python3.12 -ESB "$cli" {method} --profile "$profile"', last + 1)
    assert "설치 재시도" in text and text.index('check_move target') < text.index('restore --profile') < text.index('check_move restored')


@pytest.mark.parametrize("release", [DEFAULT, COURSE, "latest", BOARD + "0"])
def test_wrong_release_rejected_before_io(tmp_path, release):
    with pytest.raises(ValueError):
        page.render(tmp_path, release)


@pytest.mark.parametrize("issue", ["missing", "changed", "symbolic_link", "alias", "old"])
def test_reject_unapproved_kit_before_writing(media, tmp_path, issue):
    folder = tmp_path.resolve()
    path = folder / (resolve(BOARD).kit + ".zip")
    source = media / path.name
    if issue == "changed":
        path.write_bytes(source.read_bytes() + b"1")
    elif issue == "symbolic_link":
        path.symlink_to(source)
    elif issue == "alias":
        shutil.copyfile(source, path)
        os.link(path, folder / "duplicate")
    elif issue == "old":
        shutil.copyfile(media / (resolve(COURSE).kit + ".zip"), path)
    target = folder / f"Autograde-Ubuntu-Restore-{BOARD}.html"
    with pytest.raises((ValueError, OSError)):
        page.publish(folder, target, verify=False)
    assert not target.exists()


def test_cli_checks_and_never_replaces(media, tmp_path, html):
    folder = tmp_path.resolve()
    dest = folder / f"Autograde-Ubuntu-Restore-{BOARD}.html"

    def run(*args):
        return subprocess.run([sys.executable, "-ISB", page.__file__, "--media", media, "--release", BOARD, *args],
                              capture_output=True, timeout=15).returncode

    assert run("--release", BOARD, "--output", dest) == 2
    assert run("--output", folder / "wrong.html") != 0
    assert run("--output", dest) == run("--verify", dest) == 0
    assert dest.read_text() == html and run("--output", dest) != 0
    dest.write_bytes(b"existing draft")
    assert run("--verify", dest) != 0 and run("--output", dest) != 0
    assert dest.read_bytes() == b"existing draft"


def records(edition, cpu):
    for phase in ("source", "target", "restored"):
        host = "a" if phase == "source" else "b"
        yield dict(
            version=2,
            publications=dict.fromkeys(transfer_review.GROUPS, "9" * 64),
            transfer=dict(
                schema=1, phase=phase, machine=host * 64, origin="a" * 64, production_approved=False,
                installation=dict(release=BOARD, edition=edition, cpu=cpu, configuration="3" * 64, rubrics=True),
                archive="4" * 64, source_check="5" * 64, content="6" * 64,
                counts=dict(receipts=24, results=23, published=19)))


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_cli_records_and_rejected_variants(html, edition, cpu):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js required for the pure JavaScript verifier")
    values = list(records(edition, cpu))
    for prev, now in zip(values, values[1:]):
        transfer_review.check.link(now["transfer"]["phase"], prev["transfer"], now["transfer"])
        transfer_review.compare(prev["publications"], now["publications"])
    script = html.split("<script>")[1].split("function progress()")[0]
    data = "[" + ",".join(encode(row).decode() for row in values) + "]"
    script += "const trial=" + data + ";\n" + """
const assert=require("node:assert/strict");
function invalid(phase,fn) {
    const fake=structuredClone(trial[phase]);
    fn(fake,fake.transfer);
    assert.throws(()=>validate(fake,phase));
}
for(const [index,doc] of trial.entries()){
    invalid(index,d=>d.version=1);
    invalid(index,d=>d.unknown="secret");
    invalid(index,(d,t)=>t.installation.release="old");
    invalid(index,(d,t)=>t.installation.cpu="new");
    invalid(index,(d,t)=>t.counts.receipts=false);
    invalid(index,(d,t)=>t.counts.results=-1);
    invalid(index,(d,t)=>t.counts.results=Number.MAX_SAFE_INTEGER+1);
    invalid(index,(d,t)=>t.production_approved=true);
    invalid(index,(d,t)=>t.origin="d".repeat(64));
    invalid(index,(d,t)=>t.phase="fake");
    if(index){
        for(const key of Object.keys(doc.publications))invalid(index,d=>d.publications[key]="7".repeat(64));
        for(const key of ["content","archive","source_check"])invalid(index,(d,t)=>t[key]="7".repeat(64));
        invalid(index,(d,t)=>t.counts.receipts++);
        invalid(index,(d,t)=>t.installation.rubrics=false);
        invalid(index,(d,t)=>t.installation.edition=t.installation.edition==="standard"?"google":"standard");
        invalid(index,(d,t)=>t.machine=t.origin);
    }
    if(index===2)invalid(index,(d,t)=>t.machine="d".repeat(64));
    validate(doc,index);
    accepted.push(doc);
}
"""
    result = subprocess.run([node, "--input-type=commonjs", "-"], input=script, capture_output=True,
                            text=True, timeout=10)
    assert result.returncode == 0, result.stderr[:360]
