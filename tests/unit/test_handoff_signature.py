"""The institution-only verifier must not change earlier delivery tools."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

import pytest

TOOLS = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_delivery_signature.py"))


def test_legacy_outputs_preserved():
    manifest = TOOLS["manifest"]()
    assert sha256(TOOLS["_page"](manifest)).hexdigest() == (
        "a2db35bc81f24778baef6a7126e9f3d135f9c7b3c3ab877d36529a8090c2a72a")
    assert sha256(TOOLS["_terminal"](manifest, False)).hexdigest() == (
        "f9ded36d23de7027630dc475951dd954e99e981a8455b4028e98ed3a96e7239d")


def test_institution_verifier_ties_visible_names_and_policy_to_manifest():
    manifest = json.loads(TOOLS["manifest"]())
    manifest["artifacts"] = [r for r in manifest["artifacts"] if r["audience"] == "institution"]
    raw = json.dumps(manifest).encode()
    page = TOOLS["_page"](raw, institution_only=True).decode()
    assert '<input id="audience" type="hidden" value="institution">' in page
    assert "audience.value='institution';" in page and "reset(); input.focus();" in page
    visible = page.partition("<script>")[0]
    assert "전산 담당자" in visible and "학생" not in visible and "교수자" not in visible
    assert "<select" not in visible and 'id="sample-good"' not in visible
    assert all(f'<code>{r["name"]}</code>' in visible for r in manifest["artifacts"])
    assert b64encode(raw).decode() in page and "connect-src 'none'" in page
    for tag in ("script", "style"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page


def test_institution_verifier_rejects_samples_mixed_roles_and_markup():
    raw = TOOLS["manifest"]()
    with pytest.raises(ValueError):
        TOOLS["_page"](raw, institution_only=True)
    manifest = json.loads(raw)
    manifest["artifacts"] = [r for r in manifest["artifacts"] if r["audience"] == "institution"]
    with pytest.raises(ValueError):
        TOOLS["_page"](json.dumps(manifest).encode(), {}, institution_only=True)
    manifest["artifacts"][-1]["name"] = "bad</code>.zip"
    with pytest.raises(ValueError):
        TOOLS["_page"](json.dumps(manifest).encode(), institution_only=True)
