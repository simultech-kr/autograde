"""Guard the integrity, edition selection and no-overwrite contract of the R10.49.20 handoff."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from itertools import product
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_learner_setup_4920 as bundle
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX operator archive")


def test_browser_and_staging_templates_retain_original_csp_and_new_pins():
    pins = {bundle.SERVER: bundle.SERVER_PIN, "Autograde-Classroom-Check.pyz": bundle.CHECK,
            "Autograde-Ubuntu.pyz": bundle.UBUNTU, "Feedback-Check.pyz": bundle.FEEDBACK}
    result = bundle.templates(pins)
    installer = result["setup.py"]
    page = result["START.html"]
    for tag in (b"script", b"style"):
        text, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.S)
        assert b"sha256-" + b64encode(sha256(text).digest()) in page
    assert bundle.SETUP.encode() in page and bundle.SERVER.encode() in page
    for pin in (*pins.values(), *bundle.old.setup.OFFLINE.values()):
        assert installer.count(pin.encode()) == 1
    for pin in bundle.old.CHECKS.values():
        assert pin.encode() not in installer
    assert sha256(bundle.ubuntu.archive(bundle.RELEASE)).hexdigest() == bundle.UBUNTU


@pytest.mark.parametrize("edition,target,offline", product(
    ("standard", "google"), ("macos-arm64", "ubuntu-amd64"), (True, False)))
def test_operator_selects_exactly_one_edition_and_host(tmp_path, edition, target, offline):
    guides = bundle.guides()
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("README.md", guides["README.md"])
        guide = bundle.old.setup.installation_guide(z, tmp_path, edition=edition, target=target, offline=offline).decode()
    assert f"\nedition={edition}\n" in guide and "tar -xzf" not in guide
    assert f"--target {target}" + (" --offline" if offline else "") + "\n" in guide
    assert guide.count("--stage-install ") == 1
    assert bundle.update.TRANSITIONS[20] in guide and bundle.update.TRANSITIONS[20].encode() in guides["UPDATE.md"]
    assert "R10.49.19" in guide and bundle.RELEASE in guide and "main.py" in guide
    for name in ("standard", "google"):
        assert f"R10.49.18-{name}".encode() in guides["OFFLINE.md"]
        assert f"R10.49.20-{name}".encode() in guides["OFFLINE.md"]


def test_builder_refuses_existing_targets_and_unauthenticated_server(tmp_path):
    root = tmp_path.resolve()
    received = root / bundle.SERVER
    received.write_bytes(b"corrupt")
    with pytest.raises(FileExistsError):
        bundle.build(root, received, operations=root)
    assert received.read_bytes() == b"corrupt"
    with pytest.raises(ValueError):
        bundle.build(root, root / bundle.SETUP, internal=received)
    assert not (root / bundle.SETUP).exists()

