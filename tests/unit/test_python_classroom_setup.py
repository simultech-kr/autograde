"""Use only pinned inputs for the local handoff. Test shell commands in fresh temporary folders."""
from pathlib import Path
import hashlib
import html
import os
import re
import shutil
import subprocess
import zipfile

import pytest

from scripts import pack_python_classroom as setup


def test_guide_handles_markup_as_inert_text():
    guide = "# Heading" + "\n## Title <a>\n\n1. **bold**\n2. `hello` <script>\n" * 6
    view = setup.instructions(guide)
    assert view.count("<summary>") == 6 and view.count("<li>") == 12
    assert "<script>" not in view and "<a>" not in view
    assert "<strong>bold</strong>" in view and "<code>hello</code>" in view
    with pytest.raises(ValueError):
        setup.instructions("# unknown")


@pytest.mark.parametrize("problem", ("wrong", "symlink", "hardlink"))
def test_reject_unreviewed_or_aliased_inputs(tmp_path, problem):
    source = tmp_path / 'input'
    source.write_bytes(b'expected')
    trusted = hashlib.sha256(source.read_bytes()).hexdigest()
    location = tmp_path / 'other'
    if problem == 'wrong':
        location.write_bytes(b'wrong')
    elif problem == 'symlink':
        location.symlink_to(source)
    else:
        location.hardlink_to(source)
    with pytest.raises(ValueError):
        setup.pin(location.absolute(), trusted)


@pytest.fixture
def kit():
    path = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", setup.ROOT.parent / "output")) / (
        "Autograde-Python-Institution-" + setup.PRACTICE.version)
    if not path.exists():
        pytest.skip("Requires both institutional candidate archives")
    return path


def test_repeat_delivery_matches_and_refuses_to_overwrite(kit, tmp_path):
    a = tmp_path.resolve() / (setup.NAME + ".zip")
    b = a.parent / "repeat" / a.name
    b.parent.mkdir()
    identity = setup.pack(kit, a)
    assert identity == setup.pack(kit, b)
    with pytest.raises(ValueError):
        setup.pack(kit, a)
    assert a.read_bytes() == b.read_bytes()
    with zipfile.ZipFile(a) as z:
        assert len(z.namelist()) == 11
        assert all(name.startswith(setup.NAME + '/') for name in z.namelist())
        assert z.read(setup.NAME+'/Python-Class.html') == setup.tour.document().encode()
        start = z.read(setup.NAME+'/START.html').decode()
        assert 'installation/Autograde-Institution-Python/START-HERE.md' in start
        assert '선택한 파일 하나만 빈 폴더에 풉니다' not in start
        assert '과제' in start and '학생 본인 확인' in start
        assert '$(cd .. && pwd -P)/server' in z.read(setup.NAME+'/recovery/RECOVER.md').decode()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_new_install_commands_select_one_real_edition_and_stop_on_corruption(kit, tmp_path, edition):
    if not shutil.which("bash") or not (shutil.which("sha256sum") or shutil.which("shasum")):
        pytest.skip("POSIX toolchain required")
    archive = tmp_path.resolve() / (setup.NAME + ".zip")
    setup.pack(kit, archive)
    work = tmp_path / "새 수업"
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    base = work / setup.NAME
    page = (base / "START.html").read_text(encoding='utf8')
    template = html.unescape(re.search(r'<pre id="command"[^>]+>(.*?)</pre>', page, re.S).group(1))
    assert template == setup.PREPARE
    command = setup.PREPARE.replace("standard", edition)
    def prepare():
        return subprocess.run(['bash', '--noprofile', '--norc', '-c', command], cwd=base,
                              capture_output=True, env={'PATH': os.environ['PATH']}, timeout=30)
    for invalid in ([], ["personal"], ["standard", "google"]):
        assert subprocess.run(["bash", "prepare.sh", *invalid], cwd=base, capture_output=True).returncode == 2
        assert not (base / "installation").exists()
    original = base / 'server' / (edition+'.tar.gz')
    contents = original.read_bytes()
    original.write_bytes(contents[:-1])
    assert prepare().returncode and not (base / 'installation').exists()
    original.write_bytes(contents)
    result = prepare()
    assert result.returncode == 0
    start = base / 'installation/Autograde-Institution-Python/START-HERE.md'
    assert Path(result.stdout.decode().strip().splitlines()[-1]).resolve() == start.resolve()
    text = start.read_text()
    assert ('**표준판**' in text) == (edition == 'standard')
    start.write_text("existing")
    assert prepare().returncode and start.read_text() == 'existing'
