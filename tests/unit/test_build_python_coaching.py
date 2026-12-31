"""Validate the offline instructor lesson without editing its reviewed inputs."""
from base64 import b64decode, b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
import re
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_coaching as coaching
finally:
    sys.path.pop(0)

SOLUTION = Path("src/autograde/workshops/python_bicycle/instructor/solution.py")


def test_reproducible_build_and_read_only_verification(tmp_path):
    first, second = tmp_path / "교수자.html", tmp_path / "second.html"
    digest = coaching.build(first)
    assert coaching.build(second) == coaching.build(first, check=True) == digest
    assert first.read_bytes() == second.read_bytes() == coaching.render()
    assert sha256(first.read_bytes()).hexdigest() == digest
    altered = b"!" + first.read_bytes()[1:]
    first.write_bytes(altered)
    with pytest.raises(ValueError):
        coaching.build(first, check=True)
    with pytest.raises(FileExistsError):
        coaching.build(first)
    assert first.read_bytes() == altered


def test_all_reviewed_screens_and_reference_are_embedded_offline():
    page = coaching.render().decode()
    assert "@@" not in page
    manifest = (coaching.EVIDENCE / "SHA256SUMS").read_bytes()
    assert sha256(manifest).hexdigest() == coaching.SHOTS
    shots = dict(line.split("  ") for line in manifest.decode().splitlines())
    # The narrow-screen photo is swapped in from data-mobile, not an external URL.
    sources = re.findall(r'\s(?:src|data-mobile)="([^"]+)"', page)
    assert len(sources) == len(shots) == 8
    assert all(value.startswith("data:image/png;base64,") for value in sources)
    images = [b64decode(value.split(",", 1)[1], validate=True) for value in sources]
    assert {sha256(raw).hexdigest() for raw in images} == set(shots)
    for raw in images:
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        assert raw == (coaching.EVIDENCE / shots[sha256(raw).hexdigest()]).read_bytes()
    solution = (coaching.ROOT / SOLUTION).read_bytes()
    assert sha256(solution).hexdigest() == coaching.REFERENCE
    assert page.count(escape(solution.decode().rstrip())) == 1
    assert not re.search(r"https?://|\bfetch\s*\(|\bXMLHttpRequest\b", page)


def test_csp_allows_only_embedded_images_and_exact_inline_blocks():
    page = coaching.render().decode()
    policy, = re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', page)
    assert page.index(policy) < min(page.index("<style>"), page.index("<script>"))
    expected = {"default-src 'none'", "img-src data:", "base-uri 'none'", "form-action 'none'"}
    for tag in ("style", "script"):
        block, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        expected.add(f"{tag}-src 'sha256-{digest}'")
    assert set(policy.split("; ")) == expected


@pytest.mark.parametrize("name", ["SHA256SUMS", "mismatch.png", "reason-dark.png", "solution.py"])
def test_tampered_evidence_cannot_create_a_lesson(tmp_path, monkeypatch, name):
    root = tmp_path.resolve()
    evidence = root / "evidence"
    shutil.copytree(coaching.EVIDENCE, evidence)
    for relative in (SOLUTION, Path("scripts/python_coaching.html")):
        (root / relative).parent.mkdir(parents=True)
        shutil.copyfile(coaching.ROOT / relative, root / relative)
    monkeypatch.setattr(coaching, "ROOT", root)
    monkeypatch.setattr(coaching, "EVIDENCE", evidence)
    target = root / SOLUTION if name == "solution.py" else evidence / name
    target.write_bytes(target.read_bytes() + b"!")
    output = root / "lesson.html"
    with pytest.raises(ValueError, match=re.escape(name)):
        coaching.build(output)
    assert not output.exists()
