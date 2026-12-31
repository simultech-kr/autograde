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
OPENING = "Autograde-Python-Opening-R10.49.21.zip"
OPENING_REVIEW = "Autograde-Python-Review-R10.49.21.zip"
READINESS = "Autograde-Python-Readiness-R10.49.22.zip"
READINESS_REVIEW = "Autograde-Python-Review-R10.49.22.zip"
DELIVERY_KIT = "Autograde-Python-Delivery-R10.49.23.zip"
DELIVERY_REVIEW = "Autograde-Python-Review-R10.49.23.zip"
COURSE_PAIRS = {
    OPENING: ("R10.49.21", OPENING_REVIEW),
    READINESS: ("R10.49.22", READINESS_REVIEW),
    DELIVERY_KIT: ("R10.49.23", DELIVERY_REVIEW),
}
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
def opening(tool, tmp_path, monkeypatch):
    paths = []
    for name, data in ((OPENING, b"synthetic opening kit"), (OPENING_REVIEW, b"synthetic review kit")):
        path = tmp_path.resolve() / name
        path.write_bytes(data)
        monkeypatch.setitem(tool["OPENING_PINS"], name, (len(data), sha256(data).hexdigest()))
        paths.append(path)
    return paths


@pytest.fixture
def readiness(tool, tmp_path, monkeypatch):
    paths = []
    for name, data in ((READINESS, b"synthetic readiness kit"), (READINESS_REVIEW, b"synthetic new review")):
        path = tmp_path.resolve() / name
        path.write_bytes(data)
        monkeypatch.setitem(tool["READINESS_PINS"], name, (len(data), sha256(data).hexdigest()))
        paths.append(path)
    return paths


@pytest.fixture
def delivery(tool, tmp_path, monkeypatch):
    paths = []
    for name, data in ((DELIVERY_KIT, b"synthetic new release"), (DELIVERY_REVIEW, b"matching review")):
        path = tmp_path.resolve() / name
        path.write_bytes(data)
        monkeypatch.setitem(tool["DELIVERY_PINS"], name, (len(data), sha256(data).hexdigest()))
        paths.append(path)
    return paths


@pytest.fixture(params=["opening", "readiness", "delivery"])
def course_pair(request):
    return request.getfixturevalue(request.param)


def test_opening_pair_is_a_separate_reviewed_set(tool):
    assert tool["OPENING_RELEASE"] == "R10.49.21"
    assert list(tool["OPENING_PINS"]) == [OPENING, OPENING_REVIEW]
    assert tool["OPENING_PINS"][OPENING] == (
        19680832, "fd109f1b153a849c0b296a6c70ca7a6a6c4756e0bb8b9050e5d74e688695abd8")
    assert tool["OPENING_PINS"][OPENING_REVIEW] == (
        525289, "3e4a448d69a1d8de41a24f27447827225665b29fe590a8afc4c31ed86e606591")


def test_readiness_pair_is_a_separate_reviewed_set(tool):
    assert tool["READINESS_RELEASE"] == "R10.49.22"
    assert list(tool["READINESS_PINS"]) == [READINESS, READINESS_REVIEW]
    assert tool["READINESS_PINS"][READINESS] == (
        19695512, "6f7af5d03b2aeccee961cabd8d683ace742adf619686d9a5d550a96a6d59f0b4")
    assert tool["READINESS_PINS"][READINESS_REVIEW] == (
        525283, "ed91e551f6f8157355ba679af00bc5760b68c2f71fe22a86e7939575b8c0b0b3")


def test_course_verifiers_embed_and_display_both_institution_files_in_order(tool, course_pair):
    kit, review = course_pair
    release, expected = COURSE_PAIRS[kit.name]
    assert review.name == expected
    other = [name for k, (_, v) in COURSE_PAIRS.items() if k != kit.name for name in (k, v)]
    out = kit.parent / "verification"
    assert tool["build"](out, course_pair[::-1]) == tool["build"](out.parent / "repeat", course_pair)
    raw = (out / "delivery.json").read_bytes()
    assert json.loads(raw) == dict(schema="autograde.delivery.v1", production_approved=False, artifacts=[
        dict(name=path.name, audience="institution", release=release,
             size=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest()) for path in course_pair])
    with ZipFile(out / "Autograde-Verify.pyz") as z:
        assert b64encode(raw) in z.read("__main__.py")
        assert b"practice=False" in z.read("__main__.py")
        assert b"from institution_pair import main" in z.read("__main__.py")
        assert "institution_pair.py" in z.namelist()
    page = (out / "VERIFY.html").read_bytes()
    assert page.index(kit.name.encode()) < page.index(review.name.encode())
    for text in (f"{release} Python 수업 기관 설치 파일 확인", "두 ZIP을 모두 확인", "ZIP을 하나씩 확인",
                 '<input id="audience" type="hidden" value="institution">', "audience.value='institution';"):
        assert text.encode() in page
    for text in ("<option", EVALUATION, REVIEW, RECOVERY, *other, "unsafe-inline"):
        assert text.encode() not in page
    assert b64encode(raw) in page and b"connect-src 'none'" in page
    script, = re.findall(b"<script>(.*?)</script>", page, re.S)
    assert b"script-src 'sha256-" + b64encode(sha256(script).digest()) + b"'" in page


def test_course_requires_both_reviewed_files_and_rejects_other_sets(tool, course_pair, originals, recovery, monkeypatch):
    kit, review = course_pair
    out = kit.parent / "rejected"
    for paths in ([kit], [review], [kit, kit], [kit, review, recovery], [kit, originals[1]], [originals[0], review]):
        with pytest.raises(ValueError, match="같은 버전"):
            tool["build"](out, paths)
        assert not out.exists()
    pins = tool["PYTHON_PAIRS"][COURSE_PAIRS[kit.name][0]]
    monkeypatch.setitem(pins, review.name, None)
    with pytest.raises(ValueError, match="검토가 끝나지 않은"):
        tool["build"](out, course_pair)
    assert not out.exists()


def test_course_pairs_cannot_combine_different_release_installers_and_reviews(tool, opening, readiness):
    out = opening[0].parent / "rejected"
    for first, second in ((opening, readiness), (readiness, opening)):
        for pair in ([first[0], second[1]], [first[0], second[0]], [first[1], second[1]]):
            with pytest.raises(ValueError, match="같은 버전"):
                tool["build"](out, pair)
            assert not out.exists()


@pytest.mark.parametrize("index", [0, 1])
def test_course_rejects_either_zip_with_same_size_modified_bytes(tool, course_pair, index):
    path = course_pair[index]
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    out = path.parent / "rejected"
    with pytest.raises(ValueError, match="SHA-256"):
        tool["build"](out, course_pair)
    assert not out.exists()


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
@pytest.mark.parametrize("release", ["R10.10", "R10.11", "R10.49.21", "R10.49.22"])
def test_terminal_accepts_synthetic_external_signature_only_for_institution(
        tool, originals, recovery, opening, readiness, from_delivery_root, release):
    if release == "R10.11":
        originals = [recovery]
    elif release == "R10.49.21":
        originals = opening
    elif release == "R10.49.22":
        originals = readiness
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


@pytest.mark.skipif(not Path("/usr/bin/ssh-keygen").is_file(), reason="OpenSSH required")
def test_pair_receipt_requires_two_checked_artifacts_and_does_not_overwrite(tool, course_pair):
    root = course_pair[0].parent
    output = root / "verification"
    tool["build"](output, course_pair)
    manifest = (output / "delivery.json").read_bytes()
    with tempfile.TemporaryDirectory() as home:
        keygen(home, "-q", "-t", "ed25519", "-C", "synthetic", "-N", "", "-f", "key")
        pin = keygen(home, "-lf", "key.pub", "-E", "sha256").decode().split()[1]
        (root / "signer.pub").write_bytes((Path(home) / "key.pub").read_bytes())
        for name, namespace in (("proof", "EVALUATION"), ("demo", "PRACTICE")):
            (root / name).write_bytes(keygen(home, "-Y", "sign", "-f", "key", "-n",
                                             tool["DELIVERY"][namespace], "-O", "hashalg=sha512", data=manifest))

    def check(*, fingerprint=pin, signature="proof", output_name="receipt.json", extra=()):
        return subprocess.run([sys.executable, "-ISB", "verification/Autograde-Verify.pyz", "pair",
                               "--directory", ".", "--signature", signature, "--public-key", "signer.pub",
                               "--fingerprint", fingerprint, "--receipt", output_name, *extra],
                              cwd=root, capture_output=True, timeout=15).returncode

    receipt = root / "receipt.json"
    assert check(signature="demo") == check(fingerprint="SHA256:" + "0" * 43) == 1
    assert check(extra=["--fingerprint", pin]) == 2
    assert check(output_name="test.txt") == 1
    assert not receipt.exists()
    for path in course_pair:
        saved = path.read_bytes()
        path.unlink()
        assert check() == 1 and not receipt.exists()
        path.write_bytes(saved[:-1] + b"x")
        assert check() == 1 and not receipt.exists()
        path.write_bytes(saved)
    receipt.symlink_to(root / "should-not-exist")
    assert check() == 1 and not (root / "should-not-exist").exists()
    receipt.unlink()
    assert check() == 0
    data = receipt.read_bytes()
    result = json.loads(data)
    assert result["signature_verified"] and not result["production_approved"] and not result["receipt_signed"]
    assert result["artifacts"] == json.loads(manifest)["artifacts"]
    assert result["manifest_sha256"] == sha256(manifest).hexdigest()
    assert result["signature_sha256"] == sha256((root / "proof").read_bytes()).hexdigest()
    assert result["signer_fingerprint"] == pin and str(root).encode() not in data
    assert not (receipt.stat().st_mode & 0o077)
    assert check() == 1 and receipt.read_bytes() == data
