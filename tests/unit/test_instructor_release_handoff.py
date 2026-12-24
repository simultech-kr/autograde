"""Audience bounds and streaming checks using synthetic Mac release files only."""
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
from zipfile import ZipFile

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac release builder uses POSIX file checks")
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
TEACHER = "Autograde-Class-Mac-arm64.zip"
GUIDE = "START.html"
STUDENT = "Autograde-Python-02-signal.zip"
REVIEW = "Autograde-Class-Mac-Review-R10.16.zip"


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return runpy.run_path(str(SCRIPTS / "instructor_release_handoff.py"))


@pytest.fixture
def files(tmp_path):
    items = {TEACHER: "instructor", GUIDE: "instructor", REVIEW: "institution"}
    items.update({f"Autograde-Python-{slug}.zip": "student"
                  for slug in ("01-studio", "02-signal", "03-route", "04-votes")})
    result = {}
    for i, (name, role) in enumerate(items.items()):
        path = tmp_path.resolve() / name
        path.write_bytes(f"synthetic-{i}-bytes".encode())
        result[name] = (role, path)
    return result


def test_same_unsigned_manifest_embedded_in_both_offline_verifiers(tool, files):
    generated = tool["verifier_files"](files)
    assert generated == tool["verifier_files"](dict(reversed(files.items())))
    assert set(generated) == {"delivery.json", "VERIFY.html", "Autograde-Verify.pyz"}
    raw = generated["delivery.json"]
    doc = json.loads(raw)
    assert doc["production_approved"] is False
    assert len(doc["artifacts"]) == 7
    assert {row["name"] for row in doc["artifacts"]} == files.keys()
    for row in doc["artifacts"]:
        role, path = files[row["name"]]
        data = path.read_bytes()
        assert row == dict(name=path.name, audience=role, release="R10.16", size=len(data),
                           sha256=sha256(data).hexdigest())
        assert all(data not in contents and str(path.parent).encode() not in contents
                   for contents in generated.values())
    with ZipFile(io.BytesIO(generated["Autograde-Verify.pyz"])) as cli:
        assert set(cli.namelist()) == {"__main__.py", "verifier.py"}
        assert b64encode(raw) in cli.read("__main__.py")
        assert b"practice=False" in cli.read("__main__.py")
    page = generated["VERIFY.html"]
    assert b64encode(raw) in page and b"unsafe-inline" not in page and b"connect-src 'none'" in page
    assert b"autograde-evaluation-v1@" in page and b"autograde-practice-v1@" not in page
    assert "R10.16" in page.decode() and "START.html" in page.decode() and "기관용 검토 ZIP" in page.decode()
    assert "Ubuntu 학생용 ZIP" not in page.decode() and "기관 설치 평가판" not in page.decode()
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page


@pytest.mark.parametrize("case", ["renamed", "missing", "extra", "misrouted", "malformed",
                                  "empty", "swapped", "relative", "symlink", "parent", "hardlink", "dir"])
def test_invalid_handoffs_are_rejected(tool, files, case):
    role, path = files[GUIDE]
    if case == "renamed":
        files["start.html"] = files.pop(GUIDE)
    elif case == "missing":
        files.pop(REVIEW)
    elif case == "extra":
        files["unknown.zip"] = files[STUDENT]
    elif case == "misrouted":
        files[GUIDE] = ("student", path)
    elif case == "malformed":
        files[GUIDE] = (role,)
    elif case == "empty":
        path.write_bytes(b"")
    elif case == "swapped":
        files[GUIDE] = (role, files[TEACHER][1])
    elif case == "relative":
        files[GUIDE] = (role, Path(GUIDE))
    elif case == "symlink":
        path.unlink()
        path.symlink_to(files[STUDENT][1])
    elif case == "parent":
        alias = path.parent / "alias"
        alias.symlink_to(path.parent, target_is_directory=True)
        files[GUIDE] = (role, alias / GUIDE)
    elif case == "hardlink":
        os.link(path, path.with_name("copy"))
    elif case == "dir":
        path.unlink()
        path.mkdir()
    with pytest.raises(ValueError):
        tool["verifier_files"](files)


def test_streamed_hash_covers_last_byte_without_whole_file_read(tool, files, monkeypatch):
    block = b"x" * (8 << 20)
    digest = sha256()
    for name in (TEACHER, REVIEW):
        with files[name][1].open("wb") as stream:
            for _ in range(4):
                stream.write(block)
    for _ in range(4):
        digest.update(block)
    before = digest.hexdigest()
    with files[TEACHER][1].open("ab") as stream:
        stream.write(b"y")
    digest.update(b"y")
    monkeypatch.setattr(Path, "read_bytes", lambda _: pytest.fail("unbounded read"))
    items = {row["name"]: row for row in json.loads(tool["_manifest"](files))["artifacts"]}
    assert items[REVIEW]["sha256"] == before and "chunks" not in items[REVIEW]
    assert items[TEACHER]["sha256"] == digest.hexdigest()
    assert items[TEACHER]["chunks"] == [sha256(block).hexdigest()] * 4 + [sha256(b"y").hexdigest()]


def test_replacing_file_mid_read_is_rejected(tool, files, monkeypatch):
    old = files[TEACHER][1]
    new = old.with_name("replacement")
    new.write_bytes(old.read_bytes())
    original = tool["_entry"].__globals__["sha256"]

    class ReplacingHash:
        def __init__(self):
            self.digest = original()

        def update(self, data):
            new.replace(old)
            self.digest.update(data)

        def hexdigest(self):
            return self.digest.hexdigest()

    monkeypatch.setitem(tool["_entry"].__globals__, "sha256", ReplacingHash)
    with pytest.raises(ValueError):
        tool["verifier_files"](files)


@pytest.mark.skipif(not Path("/usr/bin/ssh-keygen").is_file(), reason="OpenSSH required")
def test_cli_requires_matching_ephemeral_signature_fingerprint_role_and_bytes(tool, files):
    result = tool["verifier_files"](files)
    root = files[TEACHER][1].parent
    env = dict(HOME=str(root), PATH="/usr/bin:/bin", SSH_ASKPASS_REQUIRE="never", LC_ALL="C")

    def keygen(*args, data=None):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=root, env=env, input=data,
                              check=True, timeout=15, capture_output=True).stdout

    keygen("-q", "-t", "ed25519", "-C", "synthetic", "-N", "", "-f", "ephemeral")
    fp = keygen("-lf", "ephemeral.pub", "-E", "sha256").decode().split()[1]
    proof = keygen("-Y", "sign", "-f", "ephemeral", "-n", tool["delivery"].EVALUATION,
                   "-O", "hashalg=sha512", data=result["delivery.json"])
    (root / "test.sig").write_bytes(proof)
    (root / "check.pyz").write_bytes(result["Autograde-Verify.pyz"])

    def run(name, role, pin=fp):
        return subprocess.run([sys.executable, "-ISB", "check.pyz", "--artifact", name, "--audience", role,
                               "--signature", "test.sig", "--public-key", "ephemeral.pub", "--fingerprint", pin],
                              cwd=root, env=env, capture_output=True, timeout=15)

    for name in (TEACHER, GUIDE, STUDENT, REVIEW):
        ok = run(name, files[name][0])
        assert ok.returncode == 0 and b"R10.16" in ok.stdout
    assert run(GUIDE, "student").returncode == 1
    assert run(TEACHER, "instructor", "SHA256:" + "A" * 43).returncode == 1
    target = files[STUDENT][1]
    target.write_bytes(b"Z" + target.read_bytes()[1:])
    assert run(STUDENT, "student").returncode == 1
    (root / "test.sig").write_bytes(b"")
    assert run(TEACHER, "instructor").returncode == 1
