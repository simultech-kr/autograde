"""Checks on the operator tools and the actual new-install .45 handoff."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

import pytest

from scripts import pack_quiz_restore as kit


@pytest.fixture(scope="module")
def server():
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", kit.ROOT.parent / "output"))
    pair = root / "Autograde-Python-Institution-R10.49.45"
    if not pair.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires the reviewed .45 server pair")
    return pair


@pytest.fixture(scope="module")
def handoff(server, tmp_path_factory):
    work = tmp_path_factory.mktemp("setup45").resolve()
    target = work / (kit.NAME + ".zip")
    digest = kit.pack(server, target)
    assert digest == "95e808fb8a8f614522083663e511dd24a0838a7edf2ceae966771a04b5f1901b"
    repeat = work / "repeat" / target.name
    repeat.parent.mkdir()
    assert kit.pack(server, repeat) == digest
    with pytest.raises(ValueError):
        kit.pack(server, target)
    assert sha256(target.read_bytes()).hexdigest() == digest
    return target


def test_rehearsal_viewer_and_operator_commands():
    js = kit.support("check.js")
    page = kit.dashboard()
    assert b"sha256-" + b64encode(sha256(js).digest()) in page
    assert page.count(js) == 1 and b"default-src 'none'" in page
    assert all(marker not in page for marker in (b"__JS__", b"__STYLE__", b"__PIN__"))
    md = kit.pin(kit.ROOT / "docs/operations/python-quiz-recovery-operator.md", kit.OPERATOR)
    instructions = kit.runbook(md)
    assert instructions.count(b'class="level2"') == 5
    assert instructions.count(b'<pre class="bash" tabindex="0">') == 9
    assert b"assignment_history_compared=true" in instructions
    with pytest.raises(ValueError):
        kit.runbook(md.replace(b"rehearse-restore", b"restore"))


def test_handoff_inventory_and_separation(handoff):
    with ZipFile(handoff) as z:
        assert all(i.external_attr >> 16 == 0o100600 for i in z.infolist())
        assert all(n.startswith(kit.NAME + "/") for n in z.namelist())
        contents = {n.removeprefix(kit.NAME + "/"): z.read(n) for n in z.namelist()}
        assert len(contents) == len(z.namelist())
    sums = contents.pop("SHA256SUMS")
    assert set(contents) == set(kit.SERVER) | {
        "START.html", "Python-Class.html", "BACKUP.html", "BACKUP.md", "CHECK.html",
        "prepare.sh", "recovery/RECOVER.md", *("recovery/" + name for name in kit.RECOVERY),
    }
    assert sums == "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                           for name, raw in sorted(contents.items())).encode()
    assert contents["CHECK.html"] == kit.dashboard()
    assert contents["BACKUP.html"] == kit.runbook(contents["BACKUP.md"])
    for name in ("BACKUP.html", "CHECK.html", "Python-Class.html"):
        assert f'href="{name}"'.encode() in contents["START.html"]
    assert b"R10.49.45" in contents["START.html"]
    assert b"R10.49.44" in contents["Python-Class.html"]
    assert b"R10.49.45" in contents["Python-Class.html"]


def test_bad_source_cannot_create_a_kit(server, tmp_path):
    pair = tmp_path.resolve() / "pair"
    pair.mkdir()
    target = pair.parent / (kit.NAME + ".zip")
    guide = pair / "README.md"
    guide.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Unreviewed"):
        kit.pack(pair, target)
    assert not target.exists()
    if os.name == "posix":
        guide.unlink()
        guide.symlink_to((server / "README.md").resolve())
        with pytest.raises(ValueError, match="Expected one local"):
            kit.pack(pair, target)
        assert not target.exists()


def prepare(folder, edition):
    return subprocess.run(["bash", "prepare.sh", edition], cwd=folder, capture_output=True, timeout=45)


@pytest.mark.skipif(os.name != "posix" or not shutil.which("bash"), reason="Requires bash")
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_prepare_extracts_once_and_refuses_swapped_edition(handoff, tmp_path, edition):
    with ZipFile(handoff) as z:
        z.extractall(tmp_path / "파이썬 수업")
    work = tmp_path / "파이썬 수업" / kit.NAME
    assert prepare(work, "unknown").returncode == 2
    result = prepare(work, edition)
    assert result.returncode == 0, result.stderr
    installed = work / "installation/Autograde-Institution-Python"
    assert (installed / "START-HERE.md").is_file()
    sentinel = installed / "keep.txt"
    sentinel.write_bytes(b"keep")
    assert prepare(work, edition).returncode != 0
    assert sentinel.read_bytes() == b"keep"
    (work / "installation").rename(work / "saved")
    name = "server/" + edition + ".tar.gz"
    other = "google" if edition == "standard" else "standard"
    archive = (work / "server" / (other + ".tar.gz")).read_bytes()
    (work / name).write_bytes(archive)
    sums = work / "SHA256SUMS"
    sums.write_text(sums.read_text().replace(kit.SERVER[name], sha256(archive).hexdigest()))
    assert prepare(work, edition).returncode != 0
    assert not (work / "installation").exists()
