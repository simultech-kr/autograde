"""Unsigned classroom verifier tests. Sign only synthetic bytes under disposable keys."""
from base64 import b64encode
from hashlib import sha256
import io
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


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
STUDENT = "Autograde-Python-Lab.zip"
TEACHER = "Autograde-Python-Class.zip"
REVIEW = "Autograde-Python-Class-Review-R10.12.zip"


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return runpy.run_path(str(SCRIPTS / "python_class_handoff.py"))


@pytest.fixture
def artifacts():
    topics = ("01-studio", "02-signal", "03-route", "04-votes")
    payloads = {f"Autograde-Python-{name}.zip": ("student", f"synthetic topic {name}".encode()) for name in topics}
    payloads.update({TEACHER: ("instructor", b"synthetic teacher source"),
                     STUDENT: ("student", b"synthetic lab page"), REVIEW: ("institution", b"synthetic report")})
    return payloads


def test_classroom_verifiers_have_one_unsigned_manifest_and_strict_csp(tool, artifacts):
    files = tool["verifier_files"](artifacts)
    assert files == tool["verifier_files"](dict(reversed(artifacts.items())))
    assert set(files) == {"VERIFY.html", "delivery.json", "Autograde-Verify.pyz", "SHA256SUMS"}
    assert files["SHA256SUMS"] == b"".join(
        f"{sha256(data).hexdigest()}  {name}\n".encode()
        for name, data in sorted(files.items()) if name != "SHA256SUMS")
    raw = files["delivery.json"]
    document = json.loads(raw)
    assert document["production_approved"] is False
    assert len(document["artifacts"]) == 7
    assert {row["name"]: row["audience"] for row in document["artifacts"]} == {
        name: role for name, (role, _) in artifacts.items()}
    for row in document["artifacts"]:
        role, data = artifacts[row["name"]]
        assert row["release"] == "R10.12" and row["sha256"] == sha256(data).hexdigest()
        assert tool["delivery"].CLI["_select"](raw, row["name"], role) == row
        assert all(data not in content for content in files.values())
    with ZipFile(io.BytesIO(files["Autograde-Verify.pyz"])) as terminal:
        assert set(terminal.namelist()) == {"__main__.py", "verifier.py"}
        assert b64encode(raw) in terminal.read("__main__.py")
        assert b"practice=False" in terminal.read("__main__.py")
    page = files["VERIFY.html"]
    assert b64encode(raw) in page and b"unsafe-inline" not in page and b"connect-src 'none'" in page
    assert b"autograde-evaluation-v1@" in page and b"autograde-practice-v1@" not in page
    assert "학생용 실습 ZIP" in page.decode() and "기관용 검토 ZIP" in page.decode()
    assert "Ubuntu 학생용 ZIP" not in page.decode() and "기관 설치 평가판" not in page.decode()
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page


@pytest.mark.parametrize("previous_release", ["R10.7", "R10.9"])
def test_historical_manifest_requires_matched_review_and_explicit_release(tool, artifacts, previous_release):
    assert tool["RELEASE"] == "R10.12" and set(tool["RELEASES"]) == {"R10.7", "R10.9", "R10.12"}
    current = tool["verifier_files"](artifacts)
    assert current == tool["verifier_files"](artifacts, release="R10.12")
    with pytest.raises(ValueError):
        tool["verifier_files"](artifacts, release=previous_release)
    artifacts[f"Autograde-Python-Class-Review-{previous_release}.zip"] = artifacts.pop(REVIEW)
    previous = tool["verifier_files"](artifacts, release=previous_release)
    document = json.loads(previous["delivery.json"])
    assert document["production_approved"] is False
    assert {r["release"] for r in document["artifacts"]} == {previous_release}
    assert {r["name"] for r in document["artifacts"]} == set(artifacts)
    assert all(previous[name] != current[name] for name in previous)
    for release in ("R10.12", "R10.8", "../other", ""):
        with pytest.raises(ValueError):
            tool["verifier_files"](artifacts, release=release)


@pytest.mark.parametrize("change", ["extra", "missing", "renamed", "case", "other-role", "unknown-role",
                                     "wrong-structure", "empty", "not-bytes"])
def test_incomplete_or_unreviewed_input_does_not_generate_verifiers(tool, artifacts, change):
    if change == "extra":
        artifacts["unreviewed.zip"] = ("student", b"data")
    elif change == "missing":
        artifacts.pop(REVIEW)
    elif change in ("renamed", "case"):
        artifacts[STUDENT.lower() if change == "case" else "Other-Archive.zip"] = artifacts.pop(STUDENT)
    elif change in ("other-role", "unknown-role"):
        artifacts[TEACHER] = ("student" if change == "other-role" else "unrestricted", b"answer")
    elif change == "wrong-structure":
        artifacts[STUDENT] = ("student",)
    else:
        artifacts[STUDENT] = ("student", b"" if change == "empty" else "path.zip")
    with pytest.raises(ValueError):
        tool["verifier_files"](artifacts)


def test_large_artifacts_cover_each_block_including_one_trailing_byte(tool, artifacts):
    block = b"x" * (8 << 20)
    data = 4 * block
    artifacts[TEACHER] = ("instructor", data + b"y")
    artifacts[STUDENT] = ("student", data)
    entries = json.loads(tool["verifier_files"](artifacts)["delivery.json"])["artifacts"]
    rows = {item["name"]: item for item in entries}
    assert "chunks" not in rows[STUDENT]
    assert rows[TEACHER]["chunks"] == [sha256(block).hexdigest()] * 4 + [sha256(b"y").hexdigest()]


@pytest.mark.skipif(os.name != "posix" or not Path("/usr/bin/ssh-keygen").is_file(), reason="OpenSSH required")
def test_terminal_rejects_mismatch_using_an_ephemeral_synthetic_signer(tool, artifacts):
    files = tool["verifier_files"](artifacts)
    with tempfile.TemporaryDirectory(prefix="autograde-synthetic-") as directory:
        home = Path(directory).resolve()
        env = dict(HOME=str(home), LC_ALL="C", SSH_ASKPASS_REQUIRE="never", PATH="/usr/bin:/bin")

        def keygen(*args, data=None):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], input=data, env=env, cwd=home,
                                  capture_output=True, timeout=15, check=True).stdout

        keygen("-q", "-t", "ed25519", "-N", "", "-f", "test", "-C", "synthetic")
        pin = keygen("-lf", "test.pub", "-E", "sha256").decode().split()[1]
        proof = keygen("-Y", "sign", "-n", tool["delivery"].EVALUATION, "-f", "test",
                       "-O", "hashalg=sha512", data=files["delivery.json"])
        (home / "proof").write_bytes(proof)
        (home / "Autograde-Verify.pyz").write_bytes(files["Autograde-Verify.pyz"])

        def run(name, role):
            return subprocess.run([sys.executable, "-ISB", "Autograde-Verify.pyz", "--artifact", name,
                                   "--audience", role, "--signature", "proof", "--public-key", "test.pub",
                                   "--fingerprint", pin], env=env, cwd=home, capture_output=True, timeout=15)

        for name in (STUDENT, TEACHER, REVIEW):
            role, content = artifacts[name]
            (home / name).write_bytes(content)
            verified = run(name, role)
            assert verified.returncode == 0 and b"R10.12" in verified.stdout
            assert "정식 배포 승인은 별도" in verified.stdout.decode()
        assert run(TEACHER, "student").returncode == 1
        (home / STUDENT).write_bytes(b"X" + artifacts[STUDENT][1][1:])
        assert run(STUDENT, "student").returncode == 1
