"""The boot kit is separate from the installer and never registers a host service."""
from hashlib import sha256
import subprocess

import pytest

pytest.importorskip("pwd", reason="Debian/Ubuntu service owner tests require POSIX")

from scripts import build_ubuntu_boot as kit


def test_template_starts_only_the_non_root_owner_and_waits_for_readiness():
    raw = kit.files()
    assert set(raw) == {"portal_boot.py", kit.SERVICE, "README.md", "SHA256SUMS"}
    unit = raw[kit.SERVICE].decode().splitlines()
    command, = (line for line in unit if line.startswith("Exec"))
    assert command == "ExecStart=/usr/bin/python3.12 -ISB /usr/local/lib/autograde-boot/portal_boot.py run"
    user, = (line for line in unit if line.startswith("User="))
    assert user == "User=%i"
    assert set(("Type=notify", "NotifyAccess=main", "UMask=0077", "Restart=on-failure",
                "RestartPreventExitStatus=78", "KillMode=mixed", "NoNewPrivileges=yes", "WantedBy=multi-user.target",
                "After=network-online.target docker.service time-sync.target")) <= set(unit)
    code = raw["portal_boot.py"]
    compile(code, "portal_boot.py", "exec")
    assert len(kit.boot.MANIFESTS) == 4
    assert set(kit.boot.MANIFESTS.values()) == {(v, e) for v in kit.MEDIA for e in ("standard", "google")}
    for row in raw["SHA256SUMS"].decode().splitlines():
        digest, name = row.split("  ")
        assert sha256(raw[name]).hexdigest() == digest


@pytest.mark.parametrize("change", ["source", "service", "guide", "sums", "file", "directory", "link"])
def test_packager_keeps_originals_and_rechecks_contents(root, monkeypatch, change):
    monkeypatch.setattr(kit, "releases", lambda _: None)
    pin = kit.publish(root.parent, root, verify=False)
    assert kit.publish(root.parent, root, verify=True) == pin
    files = ["portal_boot.py", kit.SERVICE, "README.md", "SHA256SUMS"]
    if change in ("source", "service", "guide", "sums"):
        target = root / files[["source", "service", "guide", "sums"].index(change)]
        old = target.read_bytes()
        target.write_bytes(bytes([old[0] ^ 1]) + old[1:])
    if change == "file":
        (root / "foreign").write_bytes(b"other")
    if change == "directory":
        (root / "foreign").mkdir()
    if change == "link":
        original = root / "README.md"
        copy = root.parent / "other"
        original.rename(copy)
        original.symlink_to(copy)
    previous = (root / "portal_boot.py").read_bytes()
    with pytest.raises((OSError, ValueError)):
        kit.publish(root.parent, root, verify=False)
    with pytest.raises((OSError, ValueError)):
        kit.publish(root.parent, root, verify=True)
    assert previous == (root / "portal_boot.py").read_bytes()


@pytest.fixture
def root(tmp_path):
    return tmp_path.resolve() / "test kit"


def test_guide_contains_parseable_commands_and_manual_rollback():
    guide = kit.files()["README.md"].decode()
    assert "systemctl disable --now" in guide
    assert "--proxy existing" in guide and "--proxy dedicated" in guide
    snippets = guide.split("```bash\n")[1:]
    assert len(snippets) >= 10
    for snippet in snippets:
        subprocess.run(["/bin/bash", "-n"], input=snippet.split("```")[0], text=True, check=True)


def test_portable_zip_uses_fixed_names_and_matches_the_folder(root, monkeypatch):
    from zipfile import ZipFile

    monkeypatch.setattr(kit, "releases", lambda _: None)
    bundle = root.with_suffix(".zip")
    pin = kit.publish(root.parent, root, verify=False, bundle=bundle)
    assert kit.publish(root.parent, root, verify=True, bundle=bundle) == pin
    data = kit.files()
    assert bundle.read_bytes() == kit.package(data)
    with ZipFile(bundle) as zip_file:
        assert zip_file.namelist() == ["Autograde-Ubuntu-Boot/" + name for name in sorted(data)]
        for key, body in data.items():
            assert zip_file.read("Autograde-Ubuntu-Boot/" + key) == body
    with pytest.raises(ValueError):
        kit.publish(root.parent, root.parent / "new", verify=False, bundle=bundle)
    assert not (root.parent / "new").exists()
    bundle.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.publish(root.parent, root, verify=True, bundle=bundle)
