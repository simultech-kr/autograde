"""Institution-side offline cache checks using small synthetic files only."""
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if os.name != "posix":
    pytest.skip("Mac and Ubuntu installation hosts", allow_module_level=True)

from scripts import portal_offline as app


def kit(monkeypatch, change=None, edition="standard"):
    entries, packages = {}, {}
    for i in range(68 + app.PYTHON[edition]):
        body = f"package-{i}".encode()
        pin = sha256(body).hexdigest()
        name = f"npm/@org/pkg{i}/v1.tgz" if i < 68 else f"wheels/pkg{i}-1-py3-none-any.whl"
        entries["data/" + pin] = body
        packages[pin] = dict(member=name, size=len(body))
    first, second, *_, wheel = packages.values()
    key = next(iter(entries))
    if change == "body":
        entries[key] = entries[key][::-1]
    elif change == "size":
        first["size"] += 1
    elif change == "alias":
        first["member"] = second["member"]
    elif change == "wheel":
        wheel["member"] = "wheels/../a.whl"
    elif change == "extra":
        entries["undeclared"] = b"extra"
    elif change == "missing":
        del entries[key]
    elif change == "count":
        del entries[key], packages[key[5:]]
    meta = json.dumps(dict(release=app.VERSION, edition=edition, target="macos-arm64",
                           installer_sha256="a" * 64, sums_sha256="0" * 64, packages=packages)).encode()
    pin = sha256(meta).hexdigest()
    monkeypatch.setattr(app, "INDEX", pin)
    entries["meta.json"] = meta + (b" " if change == "metadata" else b"")
    entries["__main__.py"] = Path(app.__file__).read_bytes().replace(b"@INDEX_SHA256@", pin.encode())
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        for name, data in entries.items():
            info = ZipInfo(name)
            info.external_attr = (stat.S_IFLNK if change == "link" and name == key else stat.S_IFREG | 0o600) << 16
            archive.writestr(info, data)
        if change == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate"):
                archive.writestr(info, data)
    return raw


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_empty_cache_uses_content_keys_and_wheels_only(tmp_path, monkeypatch, edition):
    with ZipFile(kit(monkeypatch, edition=edition)) as archive:
        meta = app.unpack(archive)
        assert not list(tmp_path.iterdir()) and app.unpack(archive, tmp_path) == meta
    key = sha512(b"package-0").hexdigest()
    assert (tmp_path / "npm/_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]).read_bytes() == b"package-0"
    assert len(list(tmp_path.glob("wheels/*.whl"))) == meta["python"] == app.PYTHON[edition]
    assert sum(p.is_file() for p in (tmp_path / "npm").rglob("*")) == meta["npm"] == 68


@pytest.mark.parametrize("change", ["duplicate", "extra", "metadata", "body", "alias", "size",
                                    "wheel", "missing", "link", "count"])
def test_verification_alone_checks_the_whole_bundle(monkeypatch, change):
    with ZipFile(kit(monkeypatch, change)) as archive, pytest.raises(app.Stop, match="kit"):
        app.unpack(archive)


@pytest.mark.parametrize("name", ["wheels/a/b.whl", "wheels/.whl", "/wheels/a.whl", "npm/../file.tgz",
                                  "npm/pkg//a.tgz", "npm/pkg/a.zip", "npm/pkg\\dir/a.tgz"])
def test_unsafe_package_names(name):
    with pytest.raises(app.Stop, match="kit"):
        app.cache_path(name, b"")


@pytest.mark.parametrize("issue", [None, "missing", "changed", "link", "hardlink", "sums"])
def test_prepared_tree_must_match_the_pinned_manifest(tmp_path, issue):
    root = tmp_path.resolve()
    prepared, scratch = root / "prepared", root / "scratch"
    names = ["source/key", "START-HERE.md"] + [f"source/file-{i}" for i in range(498)]
    raw = "".join(f"{sha256(b'original').hexdigest()}  {name}\n" for name in names).encode()
    app.write(prepared / "SHA256SUMS", raw)
    prepared.chmod(0o700)
    meta = dict(edition="standard", sums_sha256=sha256(raw).hexdigest())
    path = prepared / names[0]
    if issue is None:
        for name in names:
            app.write(prepared / name, b"original")
        app.write(prepared / "source/unlisted.py", b"ignore")
        copied = app.snapshot(prepared, scratch, meta)
        assert (copied / "key").read_bytes() == b"original"
        assert not (copied / "unlisted.py").exists() and not (scratch / "START-HERE.md").exists()
        return
    app.write(path, b"original")
    if issue == "sums":
        (prepared / "SHA256SUMS").write_bytes(raw[::-1])
    elif issue == "missing":
        path.unlink()
    elif issue == "changed":
        path.write_bytes(b"modified")
    elif issue == "link":
        path.symlink_to(path.rename(root / "outside"))
    else:
        os.link(path, root / "alias")
    with pytest.raises((app.Stop, OSError)):
        app.snapshot(prepared, scratch, meta)
    assert not scratch.exists()


def test_offline_environment_uses_no_host_registry_or_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    for name in ("PIP_INDEX_URL", "npm_config_registry", "NODE_OPTIONS", "DOCKER_CONTEXT", "PYTHONPATH"):
        monkeypatch.setenv(name, "private-test")
    folder = tmp_path / "class 1"
    env = app.environment(folder, None)
    assert "private-test" not in env.values() and "DOCKER_HOST" not in env
    assert env["PIP_NO_INDEX"] == "1" and env["PIP_FIND_LINKS"] == (folder / "wheels").as_uri()
    assert env["npm_config_offline"] == "true" and env["npm_config_cache"] == str(folder / "npm")
    assert env["HOME"] == env["TMPDIR"] == str(folder)
    monkeypatch.setenv("PATH", ".:/bin")
    with pytest.raises(app.Stop, match="tools"):
        app.environment(folder, None)


@pytest.mark.parametrize("endpoint", ["ssh://remote.invalid", "tcp://remote.invalid:1234", "unix:///dev/null"])
def test_refuse_nonlocal_or_missing_socket(monkeypatch, endpoint):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", endpoint)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: pytest.fail("unexpected Docker call"))
    with pytest.raises(app.Stop, match="docker"):
        app.local_socket()


@pytest.mark.parametrize("changes", [{"platform": "ubuntu"}, {"google_client_enabled": True},
                                     {"deployment": "cloud"}, {"http_server": "builtin-pilot"},
                                     {"instructor_assignment_languages": "c+cpp"}])
def test_preflight_rejects_a_different_profile(tmp_path, changes):
    check_profile(tmp_path, changes)


@pytest.mark.parametrize("collision", ["prepared", "cache", "kit", "profile"])
def test_install_does_not_share_the_input_or_scratch_path(collision):
    # Keep this shorter than the control socket limit so only the collision matters.
    with TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp).resolve() / collision
        assert len(os.fsencode(root / "run/control.sock")) < 100
        check_profile(Path(tmp), dict(install_dir=str(root)))


def check_profile(tmp_path, changes):
    base = tmp_path.resolve()
    args = SimpleNamespace(action="preflight", profile=base / "profile/input", kit=base / "kit/tool.pyz",
                           prepared=base / "prepared")
    data = dict(platform="macos", deployment="institution", http_server="uvicorn-asgi",
                instructor_assignment_languages="python", install_dir="/opt/ag-synthetic",
                web_url="https://portal.invalid", api_url="https://api.invalid")
    meta = dict(target="macos-arm64", edition="standard")
    deploy = SimpleNamespace(load_profile=lambda file: json.loads(file.read_bytes()))
    app.write(args.profile, json.dumps(data).encode())
    assert app.profile_for(args, base / "valid", None, meta, deploy) == data
    args.profile.write_text(json.dumps({**data, **changes}))
    with pytest.raises(app.Stop, match="profile"):
        app.profile_for(args, base / "cache", None, meta, deploy)


def test_documented_profile_supports_an_ordinary_parent_but_not_a_link_detour(tmp_path):
    base = tmp_path.resolve()
    (base / "source").mkdir()
    other = base / "other/source"
    other.mkdir(parents=True)
    (base / "linked").symlink_to(other)
    assert app.input_path(base / "source/../classroom.local") == base / "classroom.local"
    assert app.input_path(base / "linked/../classroom.local") != base / "classroom.local"


def test_corrupt_kit_reports_no_paths_or_private_values(tmp_path, monkeypatch):
    path = tmp_path / "private-test.pyz"
    path.write_bytes(kit(monkeypatch, "body").getvalue())
    proc = subprocess.run([sys.executable, "-ISB", path, "verify"], capture_output=True, timeout=15,
                          env=dict(TMPDIR=str(tmp_path), HOME=str(tmp_path), PIP_INDEX_URL="private-test"))
    if sys.version_info[:2] != (3, 12):
        assert proc.returncode == 2 and b"python3.12" in proc.stderr
        return
    assert proc.returncode == 1 and not proc.stderr and len(proc.stdout.splitlines()) == 1
    assert b"private-test" not in proc.stdout and os.fsencode(tmp_path) not in proc.stdout
    result = json.loads(proc.stdout)
    assert result["ok"] is False and result["code"] == "kit" and result["temporary_removed"] is True
    assert list(tmp_path.iterdir()) == [path]
