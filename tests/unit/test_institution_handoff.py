"""Institution-only receipt tools. No real delivery files or signer keys required."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import pytest
from test_build_delivery_signature import keygen


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_institution_handoff.py"
EVALUATION = "Autograde-Institution-Evaluation-R10.10.zip"
REVIEW = "Autograde-Installation-Review-R10.10.zip"
RECOVERY = "Autograde-Python-Recovery-R10.11.zip"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution tooling targets macOS and Ubuntu")


@pytest.fixture
def tool():
    return runpy.run_path(str(SCRIPT))


@pytest.fixture
def originals(tool, tmp_path, monkeypatch):
    paths = []
    for name, content in ((EVALUATION, b"synthetic teacher and grading files"), (REVIEW, b"synthetic inventory")):
        path = tmp_path.resolve() / name
        path.write_bytes(content)
        monkeypatch.setitem(tool["PINS"], name, (len(content), sha256(content).hexdigest()))
        paths.append(path)
    return paths


@pytest.fixture
def recovery(tool, tmp_path, monkeypatch):
    path = tmp_path.resolve() / RECOVERY
    content = b"synthetic recovery trial"
    path.write_bytes(content)
    monkeypatch.setitem(tool["RECOVERY_PINS"], RECOVERY, (len(content), sha256(content).hexdigest()))
    return path


def test_recovery_pin_is_one_exact_unmodified_archive(tool):
    assert tool["RECOVERY_RELEASE"] == "R10.11"
    assert tool["RECOVERY_PINS"] == {
        RECOVERY: (103849761, "195bef1dea7c961b099d26e7222f32d9f5218d07af77043c9cfb98afe12e0142"),
    }


def test_recovery_verifiers_only_accept_the_single_institution_artifact(tool, recovery):
    out = recovery.parent / "verification"
    assert tool["build"](out, [recovery]) == tool["build"](recovery.parent / "repeat", [recovery])
    raw = (out / "delivery.json").read_bytes()
    assert json.loads(raw) == dict(schema="autograde.delivery.v1", production_approved=False, artifacts=[
        dict(name=RECOVERY, audience="institution", release="R10.11",
             size=recovery.stat().st_size, sha256=sha256(recovery.read_bytes()).hexdigest())])
    with ZipFile(out / "Autograde-Verify.pyz") as z:
        assert b64encode(raw) in z.read("__main__.py")
        assert b"practice=False" in z.read("__main__.py")
    page = (out / "VERIFY.html").read_bytes()
    for text in ("전산 담당자 전용", "R10.11 복원 시험 파일 확인", RECOVERY,
                 '<input id="audience" type="hidden" value="institution">', "audience.value='institution';"):
        assert text.encode() in page
    for text in ("<option", "두 ZIP", "하나씩", EVALUATION, REVIEW, "unsafe-inline"):
        assert text.encode() not in page
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    script, = re.findall(b"<script>(.*?)</script>", page, re.S)
    assert b"script-src 'sha256-" + b64encode(sha256(script).digest()) + b"'" in page


@pytest.mark.parametrize("problem", ("duplicate", "mixed", "extra", "rename", "same-size", "size", "link"))
def test_recovery_cannot_relabel_or_supplement_the_reviewed_zip(tool, originals, recovery, problem):
    artifacts = [recovery]
    if problem == "duplicate":
        artifacts.append(recovery)
    elif problem == "mixed":
        artifacts.append(originals[0])
    elif problem == "extra":
        artifacts.extend(originals)
    elif problem == "rename":
        artifacts[0] = recovery.rename(recovery.with_name("Autograde-Python-Recovery-R10.10.zip"))
    elif problem == "same-size":
        recovery.write_bytes(recovery.read_bytes()[:-1] + b"x")
    elif problem == "size":
        recovery.write_bytes(b"unexpected")
    elif problem == "link":
        source = recovery.rename(recovery.with_name("other.zip"))
        recovery.symlink_to(source)
    output = recovery.parent / "invalid"
    with pytest.raises(ValueError):
        tool["build"](output, artifacts)
    assert not output.exists()


def test_pinned_pair_matches_the_two_reviewed_institution_files(tool):
    assert tool["RELEASE"] == "R10.10"
    assert tool["PINS"] == {
        EVALUATION: (103805344, "1bc1e39aea090e223607fbdee947ffe29ea041cbfa7802fc1799f8d3f418df14"),
        REVIEW: (9156374, "db1c12c47c5b7fb5785f46436d826fad09a20d9d155d0b05f003f53ff0ff90a7"),
    }
    assert tool["PREVIOUS_PINS"] == {
        "Autograde-Institution-Evaluation-R10.8.zip": (
            103767224, "2e7292300493d0ce52fa04fec733f66459617754a5b8421a4cbe0181057291a2"),
        "Autograde-Installation-Review-R10.8.zip": (
            9141737, "1a17a889d944daff3db166039193e36c51bd4ba18d7f54f24bf80fcad5d0d381"),
    }
    assert tool["R104_PINS"] == {
        "Autograde-Institution-Evaluation-R10.4.zip": (
            103753063, "88e1504c256ed0cb674fc18800252daadf1d3e232496ac5cdbe0955abee0d647"),
        "Autograde-Installation-Review-R10.4.zip": (
            9136721, "ffb747811425f38fcf00fa2fa8502e62eec41709b4654c1a9561391da01c89a8"),
    }


@pytest.mark.parametrize("label,pins", [("R10.4", "R104_PINS"), ("R10.8", "PREVIOUS_PINS")])
def test_previous_pair_stays_distinct_and_mixed_releases_are_rejected(tool, originals, monkeypatch, label, pins):
    previous = []
    for name, current in zip(tool[pins], originals, strict=True):
        path = current.with_name(name)
        data = b"previous" + current.read_bytes()
        path.write_bytes(data)
        monkeypatch.setitem(tool[pins], name, (len(data), sha256(data).hexdigest()))
        previous.append(path)
    output = originals[0].parent / "verification"
    for pair in ((originals[0], previous[1]), (previous[0], originals[1])):
        with pytest.raises(ValueError, match="같은 버전"):
            tool["build"](output, pair)
        assert not output.exists()
    tool["build"](output, previous[::-1])
    receipt = json.loads((output / "delivery.json").read_bytes())
    assert receipt["production_approved"] is False
    assert [row["name"] for row in receipt["artifacts"]] == [path.name for path in previous]
    assert all(row["release"] == label for row in receipt["artifacts"])
    page = (output / "VERIFY.html").read_text()
    assert f"{label} 기관 설치 파일 확인" in page and "R10.10" not in page
    assert all(path.name in page for path in previous)


def test_both_verifiers_embed_only_the_same_unsigned_institution_manifest(tool, originals):
    first, second = (originals[0].parent / label for label in ("first", "second"))
    assert tool["build"](first, originals) == tool["build"](second, originals[::-1])
    files = {p.name: p.read_bytes() for p in first.iterdir()}
    assert set(files) == {"VERIFY.html", "Autograde-Verify.pyz", "delivery.json", "SHA256SUMS"}
    assert files["SHA256SUMS"] == b"".join(
        f"{sha256(payload).hexdigest()}  {name}\n".encode()
        for name, payload in sorted(files.items()) if name != "SHA256SUMS")
    raw = files["delivery.json"]
    assert json.loads(raw) == dict(schema="autograde.delivery.v1", production_approved=False, artifacts=[
        dict(name=p.name, audience="institution", release="R10.10",
             sha256=sha256(p.read_bytes()).hexdigest(), size=p.stat().st_size) for p in originals])
    for path in originals:
        assert all(path.read_bytes() not in data for data in files.values())
    with ZipFile(first / "Autograde-Verify.pyz") as tool_zip:
        assert b64encode(raw) in tool_zip.read("__main__.py")
        assert b"practice=False" in tool_zip.read("__main__.py")
    page = files["VERIFY.html"]
    assert b64encode(raw) in page and b"connect-src 'none'" in page and b"unsafe-inline" not in page
    assert b'<input id="audience" type="hidden" value="institution">' in page and b"<option" not in page
    assert b"audience.value='institution';" in page and b"reset(); input.focus();" in page
    assert "전산 담당자 전용" in page.decode() and REVIEW in page.decode() and EVALUATION in page.decode()
    assert b"autograde-evaluation-v1@" in page and b"autograde-practice-v1@" not in page
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page
    with pytest.raises(ValueError):
        tool["build"](first, originals)
    assert files == {p.name: p.read_bytes() for p in first.iterdir()}


@pytest.mark.parametrize("change", [
    "missing", "duplicate", "renamed", "extra", "case", "student", "symlink", "hardlink",
    "size", "same-size", "swapped", "unreviewed",
])
def test_unapproved_or_changed_inputs_produce_no_files(tool, originals, change, monkeypatch):
    one, two = originals
    if change == "missing":
        originals.pop()
    elif change == "duplicate":
        originals.append(one)
    elif change in ("renamed", "case", "student"):
        name = {"case": one.name.lower(), "student": "Autograde-Python-Lab.zip", "renamed": "extra.zip"}[change]
        originals[0] = one.rename(one.with_name(name))
    elif change == "extra":
        originals.append(one.with_name("extra.zip"))
    elif change in ("symlink", "hardlink"):
        target = one.rename(one.with_name("alias"))
        if change == "symlink":
            one.symlink_to(target)
        else:
            one.hardlink_to(target)
    elif change == "size":
        two.write_bytes(two.read_bytes() + b"x")
    elif change == "same-size":
        two.write_bytes(two.read_bytes()[:-1] + b"x")
    elif change == "swapped":
        a, b = one.read_bytes(), two.read_bytes()
        one.write_bytes(b)
        two.write_bytes(a)
    else:
        monkeypatch.setitem(tool["PINS"], EVALUATION, None)
    output = one.parent / "rejected"
    with pytest.raises(ValueError):
        tool["build"](output, originals)
    assert not output.exists()


def test_large_zip_authenticates_every_slice_and_the_trailing_byte(tool, originals, monkeypatch):
    archive = originals[0]
    chunk = b"a" * (8 << 20)
    digest = sha256()
    with archive.open("wb") as stream:
        for part in [chunk] * 4 + [b"b"]:
            stream.write(part)
            digest.update(part)
    monkeypatch.setitem(tool["PINS"], EVALUATION, (archive.stat().st_size, digest.hexdigest()))
    items = json.loads(tool["_manifest"](originals))["artifacts"]
    assert items[0]["chunks"] == [sha256(chunk).hexdigest()] * 4 + [sha256(b"b").hexdigest()]
    assert "chunks" not in items[1]
    with archive.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        stream.write(b"c")
    with pytest.raises(ValueError):
        tool["_manifest"](originals)


@pytest.mark.skipif(not Path("/usr/bin/ssh-keygen").is_file(), reason="OpenSSH required")
@pytest.mark.parametrize("from_delivery_root", [False, True])
@pytest.mark.parametrize("release", ["R10.10", "R10.11"])
def test_terminal_accepts_synthetic_external_signature_only_for_institution(
        tool, originals, recovery, from_delivery_root, release):
    if release == "R10.11":
        originals = [recovery]
    output = originals[0].parent / "verification"
    tool["build"](output, originals)
    # Disposable key covers only the fixture bytes above. Remove the key before verification.
    with tempfile.TemporaryDirectory() as home:
        keygen(home, "-q", "-t", "ed25519", "-C", "synthetic", "-N", "", "-f", "key")
        pin = keygen(home, "-lf", "key.pub", "-E", "sha256").decode().split()[1]
        proof = keygen(home, "-Y", "sign", "-f", "key", "-n", tool["DELIVERY"]["EVALUATION"],
                       "-O", "hashalg=sha512", data=(output / "delivery.json").read_bytes())
        (output / "signer.pub").write_bytes((Path(home) / "key.pub").read_bytes())
    (output / "delivery.json.sig").write_bytes(proof)

    def verify(path, audience):
        # Operators verify ZIPs from the delivery root. The verifier rejects ".." in input paths.
        cwd = output.parent if from_delivery_root else output
        tools = output.relative_to(cwd)
        return subprocess.run([sys.executable, "-ISB", tools / "Autograde-Verify.pyz", "--artifact", path,
                               "--signature", tools / "delivery.json.sig", "--fingerprint", pin,
                               "--public-key", tools / "signer.pub", "--audience", audience],
                              cwd=cwd, capture_output=True, timeout=10)

    for path in originals:
        result = verify(path.name if from_delivery_root else path, "institution")
        assert result.returncode == 0 and release.encode() in result.stdout
        if not from_delivery_root:
            assert verify(Path("..") / path.name, "institution").returncode == 1
        assert verify(path, "student").returncode == 1
        assert verify(path, "instructor").returncode == 1
        path.write_bytes(path.read_bytes()[:-1] + b"x")
        assert verify(path, "institution").returncode == 1
