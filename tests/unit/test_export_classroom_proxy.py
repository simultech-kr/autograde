"""The standalone review helper must never update the active proxy or read keys."""
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/deploy/export_classroom_proxy.py"
proxy = SimpleNamespace(**runpy.run_path(str(SCRIPT)))
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Runs on the POSIX installation host")


@pytest.fixture
def site(tmp_path):
    parent = tmp_path.resolve()
    source, root = parent / "source", parent / "school install"
    for name in proxy.PINS:
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, source / name)
    manifest = source / proxy.MANIFEST
    manifest.write_text(json.dumps(proxy.PINS))
    (root / "config").mkdir(parents=True)
    for name in ("pilot.csv", "config/nginx.conf", "config/nginx-next.locations.conf"):
        (root / name).write_text("school-owned")
    profile = root / "deployment.json"
    data = dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                installation_id="classroom", install_dir=str(root), allowed_cidrs=["192.168.0.0/24"],
                web_url="https://classroom.example:20010", api_url="https://ide.example:20000",
                runner_image="registry.example/school/python@sha256:" + "a" * 64,
                tls_certificate=str(root / "private/fullchain.pem"), tls_key=str(root / "private/private.key"),
                http_server="uvicorn-asgi", instructor_assignment_languages="python")
    profile.write_text(json.dumps(data))
    return SimpleNamespace(source=source, root=root, output=parent / "review", profile=profile,
                           manifest=manifest, data=data)


def _snapshot(folder):
    return {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in folder.rglob("*") if path.is_file()}


def test_standalone_export_exact_pair_and_no_other_changes(site):
    # A copy outside the checkout must run without repository imports or installed packages.
    cli = site.output.parent / "review.py"
    shutil.copyfile(SCRIPT, cli)
    before = _snapshot(site.output.parent)
    result = subprocess.run([sys.executable, "-IB", cli, "--source", site.source,
                             "--profile", site.profile, "--output", site.output],
                            cwd=site.output.parent, capture_output=True, text=True)
    assert result.returncode == 0 and not result.stderr
    assert "nginx -t" in result.stdout and "include" in result.stdout
    assert "private.key" not in result.stdout and "classroom.example" not in result.stdout
    assert stat.S_IMODE(site.output.stat().st_mode) == 0o700
    assert {p.name for p in site.output.iterdir()} == {"nginx.conf", "nginx-next.locations.conf"}
    expected = runpy.run_path(str(ROOT / proxy.RENDERER))["render_installation"](
        site.data, site.source, site.root)
    for path in site.output.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.read_text() == expected["config/" + path.name]
    conf = (site.output / "nginx.conf").read_text()
    assert f'include "{site.root}/config/nginx-next.locations.conf";' in conf
    for route in ("register", "enroll", "activate", "logout"):
        assert f"location = /student/api/{route} " in conf
        assert f"limit_req zone=portal_{route} " in conf
    assert "zone=portal_course:" in conf and "zone=portal_api_reads:" in conf
    assert "zone=portal_drafts:2m rate=32r/s;" in conf and 'location @practice_draft_busy {' in conf
    assert "location ~ ^/courses/[a-z0-9_-]+/claims$" in conf
    # Both virtual hosts must keep their own network ACL. Method restrictions
    # in individual locations also contain "deny all" but are independent.
    hosts = conf.split("server {\n")[1:]
    assert len(hosts) == 2
    for host in hosts:
        assert host.count("    allow 192.168.0.0/24;\n    deny all;\n") == 1
    after = _snapshot(site.output.parent)
    assert {k: v for k, v in after.items() if k.parent != site.output} == before


def test_issued_shared_ip_proxy_keeps_its_original_signup_policy(site):
    previous = ROOT / "scripts/classroom_releases/r10.49.42" / proxy.PORTAL
    site.manifest.write_text(json.dumps(proxy.R48_PINS))
    shutil.copyfile(previous, site.source / proxy.PORTAL)
    before = _snapshot(site.root)
    proxy.export(site.source, site.profile, site.output)
    conf = (site.output / "nginx.conf").read_text()
    assert "portal_drafts" in conf and "portal_enroll" in conf
    assert "portal_register" not in conf and "portal_activate" not in conf
    assert _snapshot(site.root) == before


def test_issued_gradebook_proxy_can_be_compared_without_upgrading_the_site(site):
    previous = ROOT / "scripts/classroom_releases/r10.49.37" / proxy.PORTAL
    site.manifest.write_text(json.dumps(proxy.R41_PINS))
    shutil.copyfile(previous, site.source / proxy.PORTAL)
    before = _snapshot(site.root)
    proxy.export(site.source, site.profile, site.output)
    conf = (site.output / "nginx.conf").read_text()
    assert "portal_drafts" not in conf and "portal_course_reads" in conf
    assert _snapshot(site.root) == before


@pytest.mark.parametrize("legacy", [proxy.PREVIOUS_PINS, proxy.R89_PINS])
def test_rejects_mixed_reviewed_generations_before_rendering(site, legacy):
    site.manifest.write_text(json.dumps({**proxy.PINS, proxy.PORTAL: legacy[proxy.PORTAL]}))
    with pytest.raises(ValueError, match="reviewed set"):
        proxy.export(site.source, site.profile, site.output)
    assert not site.output.exists()


@pytest.mark.parametrize("legacy", [proxy.PREVIOUS_PINS, proxy.R89_PINS, proxy.R28_PINS, proxy.R41_PINS, proxy.R48_PINS])
def test_reviewed_previous_manifest_cannot_authorize_changed_portal_bytes(site, legacy):
    site.manifest.write_text(json.dumps(legacy))
    with pytest.raises(ValueError, match="Unexpected renderer or template"):
        proxy.export(site.source, site.profile, site.output)
    assert not site.output.exists()


def test_credential_files_and_active_proxy_are_never_opened(site, monkeypatch):
    originals = os.open
    calls = []

    def watch(path, *args, **kwargs):
        calls.append(str(path))
        return originals(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", watch)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("No commands allowed"))
    proxy.export(site.source, site.profile, site.output)
    assert str(site.profile) in calls
    assert all(name not in calls for name in (
        site.data["tls_key"], site.data["tls_certificate"], str(site.root / "pilot.csv"),
        str(site.root / "config/nginx.conf"), str(site.root / "config/nginx-next.locations.conf")))


@pytest.mark.parametrize("target", ["existing", "dangling", "source", "install", "source-link", "install-link",
                                     "output-parent-link", "profile-link", "template-link", "hard-link"])
def test_refuses_destination_and_input_aliases(site, target):
    candidate, output, profile = site.source, site.output, site.profile
    alias = site.output.parent / "alias"
    if target == "existing":
        output.mkdir()
        (output / "nginx.conf").write_text("do not overwrite")
    elif target == "dangling":
        output.symlink_to(alias)
    elif target in ("source", "install"):
        output = (candidate if target == "source" else site.root) / "config/review"
    elif target == "source-link":
        alias.symlink_to(candidate)
        candidate = alias
    elif target == "install-link":
        alias.symlink_to(site.root)
        site.profile.write_text(json.dumps(dict(site.data, install_dir=str(alias))))
    elif target == "output-parent-link":
        alias.symlink_to(site.root / "config")
        output = alias / "review"
    elif target == "profile-link":
        alias.symlink_to(profile)
        profile = alias
    else:
        path = candidate / "config/nginx-autograde-portal.conf.example"
        if target == "hard-link":
            os.link(path, alias)
        else:
            path.rename(alias)
            path.symlink_to(alias)
    before = _snapshot(site.output.parent)
    with pytest.raises((OSError, ValueError)):
        proxy.export(candidate, profile, output)
    assert _snapshot(site.output.parent) == before
    if target not in ("existing", "dangling"):
        assert not output.exists()


@pytest.mark.parametrize("name", [*proxy.PINS, "duplicate", "missing", "invalid_profile"])
def test_malformed_or_rehashed_inputs_produce_no_output(site, name):
    if name == "duplicate":
        site.manifest.write_text('{"a": 1, "a": 2,' + site.manifest.read_text()[1:])
    elif name == "missing":
        site.manifest.unlink()
    elif name == "invalid_profile":
        site.profile.write_text(json.dumps(dict(site.data, allowed_cidrs=["0.0.0.0/0"])))
    else:
        import hashlib
        path = site.source / name
        path.write_bytes(b'raise AssertionError("unverified code")\n')
        # Even an attacker-provided manifest matching changed bytes is insufficient.
        with pytest.raises(ValueError):
            proxy.export(site.source, site.profile, site.output)
        site.manifest.write_text(json.dumps({**proxy.PINS, name: hashlib.sha256(path.read_bytes()).hexdigest()}))
    with pytest.raises((ValueError, OSError)):
        proxy.export(site.source, site.profile, site.output)
    assert not site.output.exists()


def test_partial_write_discards_only_new_pair(site, monkeypatch):
    original = os.open

    def denied(path, flags, *args, **kwargs):
        if path == "nginx-next.locations.conf" and flags & os.O_WRONLY:
            raise OSError("disk full")
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", denied)
    with pytest.raises(OSError):
        proxy.export(site.source, site.profile, site.output)
    assert not site.output.exists() and (site.root / "config/nginx.conf").read_text() == "school-owned"
