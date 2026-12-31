"""Check the school handover ZIP and exercise its prompts without issuing any orders."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional intake requires macOS or Ubuntu", allow_module_level=True)

from scripts import build_opening_desk as kit
from test_gradebook_site import _snapshot
from test_history_delivery import media  # noqa: F401

PLATFORM = "mac" if sys.platform == "darwin" else "ubuntu"
PIN = "SHA256:" + "C" * 43


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="school-intake-") as root:
        path = Path(root).resolve()
        source = path / kit.FOLDER
        proof = kit.build(media, source)
        assert proof == kit.build(media, source, check=True)
        assert proof["previous"] == kit.REVIEWED and proof["orders_created"] == 0
        assert not any(proof[k] for k in ("includes_server", "installed", "production_approved",
                                          "delivery_signature_checked"))
        with pytest.raises(ValueError):
            kit.build(media, source)
        archive = source.with_suffix(".zip")
        assert sha256(archive.read_bytes()).hexdigest() == proof["zip_sha256"]
        assert archive.stat().st_size == proof["zip_bytes"]
        with ZipFile(archive) as delivery:
            assert len(delivery.namelist()) == proof["tool_files"] == 12
            assert set(delivery.namelist()) == {kit.FOLDER + "/" + key for key in proof["entries"]}
            delivery.extractall(path / "교직원 도구")
        unpacked = path / "교직원 도구" / kit.FOLDER
        snapshot = _snapshot(unpacked)
        yield unpacked, proof
        assert _snapshot(unpacked) == snapshot
        assert kit.build(media, source, check=True) == proof
    assert not os.path.lexists(root)


def test_inventory_preserves_reviewed_tools_and_adds_only_offline_intake_and_guidance(desk, media):
    folder, proof = desk
    old = media / kit.previous.FOLDER
    names = {f.relative_to(old).as_posix() for f in old.rglob("*") if f.is_file()}
    entries = proof["entries"]
    assert set(entries) == names | {"prepare.html", "Receive.py", "intake/Offline-Intake.pyz"}
    assert entries["intake/Offline-Intake.pyz"] == kit.entry.PIN
    for name, digest in entries.items():
        raw = (folder / name).read_bytes()
        assert sha256(raw).hexdigest() == digest
        if name in names - {"START.html", "site/START.html", "SHA256SUMS"}:
            assert raw == (old / name).read_bytes()
    assert proof["sums_sha256"] == entries["SHA256SUMS"]
    assert (folder / "SHA256SUMS").read_text() == "".join(
        f"{digest}  {name}\n" for name, digest in sorted(entries.items()) if name != "SHA256SUMS")


@pytest.mark.parametrize("name", ["START.html", "prepare.html", "site/START.html"])
def test_all_three_offline_pages_pin_their_embedded_scripts_and_styles(desk, name):
    folder, _ = desk
    page = (folder / name).read_text()
    assert not re.search(r"@[A-Z_]+@", page)
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    assert "default-src 'none'" in policy
    for tag in ("script", "style"):
        body, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy


@pytest.mark.parametrize("module,key", [(kit, "REVIEWED"), (kit.entry, "PIN")])
def test_unreviewed_inputs_never_create_output(module, key, monkeypatch, media, tmp_path):
    monkeypatch.setattr(module, key, "0" * 64)
    with pytest.raises(ValueError):
        kit.build(media, tmp_path.resolve() / kit.FOLDER)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("changed", ["previous", "Receive.py", "intake/Offline-Intake.pyz", "site/START.html"])
def test_terminal_refuses_previous_manifest_and_changed_tools_before_first_prompt(desk, media, tmp_path, changed):
    folder, proof = desk
    pin = proof["sums_sha256"]
    if changed == "previous":
        pin = sha256((media / kit.previous.FOLDER / "SHA256SUMS").read_bytes()).hexdigest()
    else:
        folder = shutil.copytree(folder, tmp_path.resolve() / kit.FOLDER)
        (folder / changed).write_bytes(b"changed")
    proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", kit.entry.offline_command("google", PLATFORM)],
                          cwd=folder, input=pin + "\n", text=True, capture_output=True, timeout=10)
    assert proc.returncode == 1 and "전달 폴더" not in proc.stdout and "Traceback" not in proc.stderr


def _prompt(folder, *answers):
    proc = subprocess.run([sys.executable, "-ISB", "Receive.py", "standard", PLATFORM], cwd=folder,
                          input="\n".join(map(str, answers)) + "\n", capture_output=True, text=True, timeout=15)
    assert PIN not in proc.stdout + proc.stderr and "Traceback" not in proc.stderr
    return proc


def test_incomplete_order_cannot_advance_even_when_yes_is_queued(desk, tmp_path):
    folder, _ = desk
    root = tmp_path.resolve()
    source = root / "incomplete"
    source.mkdir()
    proc = _prompt(folder, source, PIN, "yes", root / "unused")
    assert proc.returncode == 1 and "yes >" not in proc.stdout
    assert "공급사 공개키 지문" in proc.stdout and not list(source.iterdir())
    assert list(root.iterdir()) == [source]


@pytest.mark.parametrize("action", ["cancel", "existing", "inside", "tool", "alias", "new"])
def test_release_prompt_requires_explicit_confirmation_and_fresh_external_destination(desk, tmp_path, action):
    # A tiny stand-in isolates the prompt contract, independent of the signature tests.
    folder, _ = desk
    root = tmp_path.resolve()
    tool = root / "설치 안내"
    (tool / "intake").mkdir(parents=True)
    shutil.copyfile(folder / "Receive.py", tool / "Receive.py")
    (tool / "intake/Offline-Intake.pyz").write_text(
        "import sys\n"
        "assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode\n"
        "assert sys.argv[2:4] == ['--expect', 'standard'] and sys.stdin.read() == ''\n"
        "print('invoked-' + sys.argv[1])\n"
    )
    order = root / "수령 폴더"
    order.mkdir()
    existing = root / "작업"
    existing.mkdir()
    (existing / "keep").write_text("untouched")
    (root / "alias").symlink_to(existing, target_is_directory=True)
    destination = {"existing": existing, "inside": order / "new", "tool": tool / "new",
                   "alias": root / "alias" / "new"}.get(action, root / "새 설치 준비")
    before = _snapshot(root)
    proc = _prompt(tool, order, PIN, "y" if action == "cancel" else "yes", destination)
    assert proc.stdout.count("invoked-check") == 1
    assert proc.stdout.count("invoked-prepare") == (1 if action == "new" else 0)
    assert (proc.returncode == 0) == (action in ("cancel", "new"))
    assert str(root) not in proc.stdout + proc.stderr
    assert _snapshot(root) == before
