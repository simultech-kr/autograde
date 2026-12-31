"""Checks for the combined institutional edition, without a server or Docker."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import re
from zipfile import ZipFile

import pytest

from scripts import build_server_delivery as delivery, build_python_institution as kit

INDEX = delivery.ROOT / "docs/testing/assets/compact52/SHA256SUMS"


def test_setup_and_operator_have_independent_pins(monkeypatch):
    commands = delivery.commands()
    assert set(commands) == {"Autograde-Setup.pyz", "Autograde-Operate.pyz", "README.md", "OPERATE.md"}
    assert b"START.html" in commands["README.md"] and b"OPERATE.html" in commands["OPERATE.md"]
    monkeypatch.setattr(delivery.operations, "tool", lambda _: commands["Autograde-Setup.pyz"])
    with pytest.raises(ValueError):
        delivery.commands()


@pytest.mark.parametrize("kind", ["mixed", "bad_index", "symlink", "unlisted", "changed"])
def test_output_not_published_on_input_error(kind, tmp_path):
    root = tmp_path.resolve()
    kits, out = root / "kits", root / "delivery"
    kits.mkdir()
    name = kits / "Autograde-Compact-standard-ubuntu-amd64.zip"
    (kits / "SHA256SUMS").write_bytes(b"bad" if kind == "bad_index" else INDEX.read_bytes())
    if kind == "symlink":
        name.symlink_to(INDEX)
    elif kind == "changed":
        name.write_bytes(b"not the original")
    if kind == "mixed":
        (kits / "SHA256SUMS").write_bytes((INDEX.parents[1] / "compact51/SHA256SUMS").read_bytes())
    with pytest.raises((ValueError, OSError)):
        delivery.build(kits, out, target="ubuntu-amd64", edition="other" if kind == "unlisted" else "standard")
    assert not out.exists() and list(root.iterdir()) == [kits]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_correct_installation_and_verified_notices_shipped(tmp_path, edition):
    root = tmp_path.resolve()
    device = "ubuntu-arm64"
    release = delivery.release
    name = f"Autograde-Compact-{edition}-{device}.zip"
    manifest = dict(edition=edition, target=device, release=release.VERSION, review_count=34,
                    files={"server.tar.gz": {"sha256": release.ARCHIVES[edition]}}, wheel_sha256=release.WHEEL)
    def make(manifest):
        data = delivery.archive({"NOTICES.txt": b"original notices", "review.json": b"{}",
                                 "manifest.json": json.dumps(manifest).encode()})
        (root / name).write_bytes(data)
        return delivery.assemble(root, {name: sha256(data).hexdigest()}, {}, edition, device)
    raw, info = make(manifest)
    assert sha256(raw).hexdigest() == info["sha256"]
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.read(name) == (root / name).read_bytes()
        assert archive.read("NOTICES.txt") == b"original notices"
        form = archive.read("START.html").decode()
        assert re.findall(r'<option value="([^"]+)" selected>', form) == [device, edition]
        assert "OPERATE.html" in form
        assert 'href="OPERATE.md"' in archive.read("OPERATE.html").decode()
    for change in (dict(target="macos-arm64"), dict(wheel_sha256="0"*64), dict(release="R10.49.51")):
        with pytest.raises(ValueError):
            make(manifest | change)


def test_package_guide_changes_only_the_exported_snapshot(tmp_path):
    root = tmp_path.resolve()
    (root / "web").mkdir()
    names = ("README.md", "web/README.md")
    for name in names:
        (root / name).write_text("development links only")
    original = {name: kit.sha(root / name) for name in names}
    final = kit.installation_readmes(root, original)
    assert all(final[n] != original[n] and final[n] == kit.sha(root / n) for n in names)
    assert json.loads((root / kit.deploy.EXPORT_MANIFEST).read_bytes()) == final
    for n in names:
        links = re.findall(r"\]\(([^)]+)\)", (root / n).read_text(encoding="utf-8"))
        assert links and all(((root / n).parent / link).resolve() in [root / m for m in names] for link in links)
    with pytest.raises(ValueError):
        kit.installation_readmes(root, original)
