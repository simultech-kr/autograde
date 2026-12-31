"""Offline controls for the command generator, without executing the generated commands."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
from pathlib import Path
import re
import subprocess
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("The station guide uses Bash", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import classroom_station_guide as guide
finally:
    sys.path.pop(0)


PIN = sha256(b"synthetic").hexdigest()


@pytest.mark.parametrize("edition,cpu,run", product(("standard", "google"), ("amd64", "arm64"), ("01", "02", "03")))
def test_copy_blocks(edition, cpu, run):
    data = guide.commands(PIN, edition, cpu, run)
    for step in ("prepare", "engine", "classroom"):
        code = data[step + "-code"]
        subprocess.run(["bash", "-n"], input=code.encode(), env={}, check=True)
        assert PIN in code and "sha256sum -c -" in code
        assert f"qa54-{edition}-{cpu}-{run}" in code
        assert f"Autograde-Server-R10.49.54-{edition}-ubuntu-{cpu}.zip" in code
        assert ("--install" in code) == (step == "engine")
        assert ("--rehearse" in code) == (step == "classroom")
        assert not any(token in code for token in ("sudo", "rm ", "curl", "wget", "https:", "http:"))
    assert data["destination"] == f"~/qa54-{edition}-{cpu}-{run}/result/RESULT.html"


@pytest.mark.parametrize("bad", [
    ("00", "google", "amd64", "01"), (PIN, "Google", "amd64", "01"),
    (PIN, "standard", "$CPU", "01"), (PIN, "google", "arm64", "01;exit"),
])
def test_refuse_unreviewed_fields(bad):
    with pytest.raises(ValueError):
        guide.commands(*bad)


def test_document_requires_no_external_dependencies():
    text = guide.render(PIN).decode()
    for tag in ("script", "style"):
        elements = re.findall(f"<{tag}>(.*?)</{tag}>", text, re.S)
        assert len(elements) == 1
        pin = b64encode(sha256(elements[0].encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in text
    assert "default-src 'none'" in text and "connect-src" not in text
    assert 'href="http' not in text and ' src="' not in text
    assert text.count("data-copy=") == 3 and text.count("<nav ") == 1
