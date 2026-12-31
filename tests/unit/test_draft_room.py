"""R10.49.41 field kits share dependencies with .40, never its server or records."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_draft_room as room, build_publication_room as issued, build_transfer_room as previous
from scripts.classroom_draft_policy import DRAFT

ROOT = Path(room.__file__).resolve().parents[1]
PRIOR = [ROOT / "scripts/distribution_inputs/classroom-4940" / name for name in ("trial40", "repeat40")]
VERIFY = runpy.run_path(str(ROOT / "tests/isolated/check_transfer_media.py"))


def payload(html, key):
    return json.loads(html.split(f'id="{key}">'.encode())[1].split(b"</script>")[0])


@pytest.mark.parametrize("direct", [True, False])
def test_commissioning_screen_pins_the_same_kit_in_both_entry_points(tmp_path, direct):
    command = issued.command(direct=direct, release=room.RELEASE)
    path = tmp_path / "check.py"
    path.write_bytes(command)
    app = runpy.run_path(str(path))
    assert room.VERSION == app["VERSION"] == "R10.49.41"
    assert app["KITS"] == room.KITS
    assert app["BUNDLES"] == issued.room.BUNDLES
    assert b"autograde-test-41-" in command and b"R10.49.40" not in command
    assert not set(room.KITS.values()).intersection(previous.KITS.values())
    page = issued.operator_page(direct_hash="e" * 64 if direct else None, release=room.RELEASE)
    assert ((room.NAME + ".zip").encode() in page) == direct
    assert b"@@" not in page and b"default-src 'none'" in page
    assert b'id="field"' in page and b'id="field-open"' in page
    assert b'id="field-open"' not in issued.operator_page(release=previous.RELEASE)
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in page
    guide = room.RELEASE.guide("room").decode()
    assert all(label in guide for label in ("점검표 열기", "임시본 불러오기", "자동 저장 켜기", "START.html#field"))


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_packaged_verifiers_pin_edition_and_machine(arch):
    field = issued.field
    guide = room.RELEASE.guide(arch)
    bundles = issued.room.BUNDLES[arch]
    assert all(pin.encode() in guide for pin in [*DRAFT.values(), *bundles.values()])
    assert b"field-41" in guide and b"R10.49.40" not in guide
    with ZipFile(BytesIO(field.preparation(41, arch=arch))) as pyz:
        for filename in ("classroom.py", "__main__.py"):
            src = pyz.read(filename)
            assert field.pack._literal(src, "SERVERS") == DRAFT
            assert field.pack._literal(src, "RUNNER") == issued.RUNNER
            assert previous.VERSION.encode() not in src
        assert field.pack._literal(pyz.read("__main__.py"), "BUNDLES") == bundles
        assert f'require(arch == "{arch}"'.encode() in pyz.read("classroom.py")
        cfg = payload(pyz.read("START.html"), "config")
        assert cfg["servers"] == DRAFT and cfg["tool"] == issued.RUNNER
        assert cfg["transfers"] == bundles and cfg["ubuntu_bundle"] == f"ubuntu-{arch}.zip"


def test_bootstrap_report_cannot_claim_old_results_or_take_baselines():
    page = room.measurement_page([])
    assert payload(page, "examples") == []
    assert payload(page, "config")["servers"] == DRAFT
    assert b'<details id="instructions" hidden>' in page and previous.VERSION.encode() not in page
    with pytest.raises(ValueError):
        room.measurement_page([], PRIOR)
    with pytest.raises(ValueError, match="승인"):
        room.measurement_page(PRIOR)


@pytest.mark.parametrize("kwargs", [{}, {"bootstrap": True, "records": PRIOR},
                                    {"bootstrap": True, "baseline": PRIOR}, {"baseline": PRIOR}])
def test_bootstrap_must_be_explicit_and_exclusive(tmp_path, kwargs):
    output = tmp_path / "handoff"
    with pytest.raises(ValueError, match="--"):
        room.handoff(tmp_path / "unused", tmp_path / "unused", output, **kwargs)
    assert not output.exists()


def test_reject_changed_original_and_existing_destination(tmp_path):
    directory = tmp_path.resolve()
    changed = directory / "unverified.zip"
    changed.write_bytes(b"keep")
    target = directory / "new"
    with pytest.raises(ValueError, match="없는 배포"):
        room.handoff(changed, directory, changed, bootstrap=True)
    with pytest.raises(ValueError, match=previous.NAME):
        room.handoff(changed, directory, target, bootstrap=True)
    assert not target.exists() and changed.read_bytes() == b"keep"


@pytest.mark.parametrize("release", [room.RELEASE, previous.RELEASE])
def test_delivery_comparison_allows_only_top_level_notes_and_operator_pages(release):
    compare = VERIFY["compare"]
    root = release.name + "/"
    for key in ("__main__.py", root + "check-lab.py", root + "arm64/START.html",
                root + "offline/google/ubuntu-amd64.zip", root + "arm64/" + release.name + "-arm64.zip"):
        initial = {key: "pin", root + "RESULTS.html": "empty"}
        final = {key: "pin", root + "RESULTS.html": "measured"}
        assert compare(initial, final, release=release) == [root + "RESULTS.html"]
        for bad in ({**final, key: "modified"}, {**final, "extra": "new"}, {}):
            with pytest.raises(ValueError, match="변경"):
                compare(initial, bad, release=release)


def test_rebuild_and_verify_architecture_specific_payloads(tmp_path):
    """Run --verify-only on the real locks and four packs without a server or daemon."""
    source = ROOT.parent / "output" / previous.NAME / (previous.NAME + ".zip")
    server = ROOT.parent / "output/Autograde-Python-Institution-R10.49.41/server"
    if not source.is_file() or not server.is_dir():
        pytest.skip("Requires the original Ubuntu .40 dependency ZIP and .41 institution archives")
    output = tmp_path.resolve() / "staged"
    digest = room.handoff(source, server, output, bootstrap=True)
    delivery = output / (room.NAME + ".zip")
    assert digest in (output / "START.html").read_text(encoding="utf-8")
    components = {}
    fingerprints = VERIFY["check"](delivery, digest, release=room.RELEASE, components=components)
    assert len(fingerprints) == 16 and set(components) == {"amd64", "arm64"}
    with ZipFile(delivery) as media:
        for cpu, pins in components.items():
            assert pins["QA3.pyz"] == issued.RUNNER
            assert pins["grader.pyz"] == issued.field.prep.grader.GRADERS[cpu]
            folder = tmp_path.resolve() / cpu
            folder.mkdir()
            with ZipFile(BytesIO(media.read(f"{room.NAME}/{cpu}/{room.NAME}-{cpu}.zip"))) as kit:
                kit.extractall(folder)
            for edition, wheels in (("standard", 17), ("google", 25)):
                assert pins[f"server/{edition}.tar.gz"] == DRAFT[edition]
                bundle = folder / f"{edition}-pack.zip"
                bundle.write_bytes(media.read(f"{room.NAME}/offline/{edition}/ubuntu-{cpu}.zip"))
                cmd = [sys.executable, "-ISB", str(folder / "prepare.pyz"), "--edition", edition,
                       "--bundle", str(bundle), "--verify-only"]
                result = subprocess.run(cmd, check=True, capture_output=True, timeout=120)
                assert json.loads(result.stdout) == dict(
                    target=f"ubuntu-{cpu}", edition=edition, release=room.VERSION, mode="verify-only",
                    sha256=issued.room.BUNDLES[cpu][edition], wheels=wheels, npm_tarballs=68,
                    production_approved=False,
                )
            cmd[cmd.index("--edition") + 1] = "standard"
            denied = subprocess.run(cmd, capture_output=True, timeout=120)
            assert denied.returncode == 1 and "SHA-256 불일치".encode() in denied.stderr
