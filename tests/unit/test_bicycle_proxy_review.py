"""Exercise the actual isolated update CLI using only synthetic Nginx settings."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from scripts import bicycle_proxy_review, build_classroom_update
from scripts.deploy import deployment_config


pytestmark = pytest.mark.skipif(
    sys.version_info[:2] != (3, 12) or not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="The packaged proxy review CLI requires Python 3.12 and a non-root POSIX owner.",
)

PORTAL = "config/nginx-autograde-portal.conf.example"
NEXT = "config/nginx-autograde-next.locations.conf.example"
# SHA-256 of the actual R10.49.32 standard and Google server template. R10.49.33
# shipped the same template. Test the input to the renderer, not the CLI's
# transformation of the already rendered output.
ORIGINAL = "0a20e929d70929ec6510ce1b1c7b3bd4fbfe2f097435bcd1f61b3006776009f3"


@pytest.fixture
def kit(tmp_path):
    directory = tmp_path.resolve() / "kit"
    build_classroom_update.install_tool(directory, target=36)
    assert (directory / "proxy-review.py").is_file()
    for key, pin in bicycle_proxy_review.PINS.items():
        assert sha256((directory / "proxy" / key).read_bytes()).hexdigest() == pin
    return directory


def _previous_template(kit):
    source = kit.parent / "previous"
    (source / "config").mkdir(parents=True)
    data = (kit / "proxy" / PORTAL).read_bytes()
    start = data.index(b"# Roster activation")
    end = data.index(b"limit_req_zone $binary_remote_addr zone=portal_api:")
    data = (data[:start] + data[end:]).replace(b"zone=portal_faculty burst=20", b"zone=portal_web burst=20")
    assert sha256(data).hexdigest() == ORIGINAL
    (source / PORTAL).write_bytes(data)
    (source / NEXT).write_bytes((kit / "proxy" / NEXT).read_bytes())
    return source


def _install(kit, platform="ubuntu", *, previous=True):
    root = kit.parent / "private-school"
    (root / "config").mkdir(parents=True)
    raw = dict(schema="autograde.deployment.v1", deployment="institution", platform=platform,
               installation_id="private-school", install_dir=str(root), http_server="uvicorn-asgi",
               instructor_assignment_languages="python", allowed_cidrs=["192.0.2.64/26"],
               web_url="https://campus.private.invalid", api_url="https://api.private.invalid",
               tls_certificate="/private/school-certificate.pem", tls_key="/private/school-key.pem",
               runner_image="registry.private.invalid/grade@sha256:" + "a" * 64)
    if platform == "macos":
        raw.update(web_url="https://campus.private.invalid:20010",
                   api_url="https://campus.private.invalid:20000", google_client_enabled=True)
    profile = deployment_config.validate_profile(raw)
    (root / "deployment.json").write_text(json.dumps(profile), encoding="utf-8")
    source = _previous_template(kit) if previous else kit / "proxy"
    current, include = deployment_config._render_nginx(profile, source, root)
    (root / "config/nginx.conf").write_text(current, encoding="utf-8")
    (root / "config/nginx-next.locations.conf").write_text(include, encoding="utf-8")
    # A stale deployment or working directory must never supply executable code.
    (root / "deployment_config.py").write_text('raise RuntimeError("PRIVATE-MARKER")', encoding="utf-8")
    return root


def _snapshot(folder):
    result = {}
    for path in folder.rglob("*"):
        info = path.lstat()
        content = path.read_bytes() if stat.S_ISREG(info.st_mode) else None
        result[path.relative_to(folder)] = (info.st_ino, info.st_mtime_ns, info.st_mode, content)
    return result


def _review(kit, root, *, candidate=None, error=False):
    before = _snapshot(kit), _snapshot(root)
    cmd = [sys.executable, "-ISB", kit / "proxy-review.py", "--root", root]
    if candidate is not None:
        cmd.extend(["--candidate", candidate])
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=10,
                          env={**os.environ, "PATH": "", "PYTHONPATH": str(root)})
    assert before == (_snapshot(kit), _snapshot(root))
    for private in ("private-school", "private.invalid", "192.0.2.64", "school-key.pem",
                    "school-certificate.pem", "PRIVATE-MARKER", str(kit.parent), "proxy_pass"):
        assert private not in proc.stdout + proc.stderr
    assert proc.returncode == (1 if error else 0), proc.stderr
    if error:
        assert not proc.stdout
        reply = json.loads(proc.stderr)
        assert reply["ok"] is False and reply["message"]
        return
    assert not proc.stderr
    reply = json.loads(proc.stdout)
    assert reply["ok"] is True
    result = reply["result"]
    assert result["current_sha256"] == sha256((root / "config/nginx.conf").read_bytes()).hexdigest()
    assert result["candidate_written"] is (candidate is not None)
    for field in ("installed_files_changed", "service_checked", "reloaded"):
        assert result[field] is False
    return result


@pytest.mark.parametrize("platform", ["macos", "ubuntu"])
def test_old_settings_generate_private_exclusive_36_candidate_without_changes(kit, platform):
    root = _install(kit, platform)
    previous = _review(kit, root)
    assert previous["status"] == "review-needed" and previous["next_include_matches"]
    candidate = kit.parent / "candidate.conf"
    result = _review(kit, root, candidate=candidate)
    expected, _ = deployment_config._render_nginx(
        deployment_config.load_profile(root / "deployment.json"), kit / "proxy", root)
    assert candidate.read_bytes() == expected.encode()
    assert expected.count("limit_req zone=portal_faculty burst=20 nodelay;") == 13
    assert expected.count("limit_req_zone $binary_remote_addr zone=portal_faculty:2m rate=10r/s;") == 1
    assert result["candidate_sha256"] == sha256(candidate.read_bytes()).hexdigest()
    assert stat.S_IMODE(candidate.stat().st_mode) == 0o600 and candidate.stat().st_nlink == 1
    candidate.write_bytes(b"PRIVATE-MARKER")
    _review(kit, root, candidate=candidate, error=True)
    assert candidate.read_bytes() == b"PRIVATE-MARKER"


@pytest.mark.parametrize("platform", ["macos", "ubuntu"])
def test_current_generated_pair_reports_file_match_only(kit, platform):
    root = _install(kit, platform, previous=False)
    result = _review(kit, root)
    assert result["status"] == "separate-ready" and result["next_include_matches"]
    candidate = kit.parent / "candidate.conf"
    _review(kit, root, candidate=candidate, error=True)
    assert not candidate.exists()


@pytest.mark.parametrize("previous", [True, False])
@pytest.mark.parametrize("name", ["nginx.conf", "nginx-next.locations.conf"])
def test_custom_site_or_include_never_produces_a_candidate(kit, previous, name):
    root = _install(kit, previous=previous)
    path = root / "config" / name
    path.write_bytes(path.read_bytes() + b"# PRIVATE-MARKER\n")
    result = _review(kit, root)
    assert result["status"] == "custom-config"
    assert result["next_include_matches"] is (name == "nginx.conf")
    candidate = kit.parent / "candidate.conf"
    _review(kit, root, candidate=candidate, error=True)
    assert not candidate.exists()


def test_output_paths_cannot_enter_installation_or_kit_or_follow_aliases(kit):
    root = _install(kit)
    alias = kit.parent / "alias"
    alias.symlink_to(root, target_is_directory=True)
    dangling = kit.parent / "candidate"
    dangling.symlink_to(kit.parent / "missing")
    for dest in (root / "new", kit / "new", alias / "new", dangling, Path("relative.conf")):
        _review(kit, root, candidate=dest, error=True)
    assert dangling.is_symlink() and not dangling.exists()
    _review(kit, alias, error=True)


@pytest.mark.parametrize("problem", [
    "cloud", "wrong-profile", "pilot", "mixed", "malformed", "journal", "missing", "symlink", "hardlink",
    "oversize", "renderer", "template",
])
def test_scope_input_integrity_and_redacted_errors(kit, problem):
    root = _install(kit)
    profile = root / "deployment.json"
    config = root / "config/nginx.conf"
    if problem in ("cloud", "wrong-profile", "pilot", "mixed"):
        data = json.loads(profile.read_bytes())
        if problem == "cloud":
            data.update(deployment="cloud", ssh_target="private-school")
        elif problem == "pilot":
            data["http_server"] = "builtin-pilot"
        elif problem == "mixed":
            data["instructor_assignment_languages"] = "c+cpp+python"
        else:
            data["install_dir"] = str(kit.parent / "another")
        deployment_config.validate_profile(data)
        profile.write_text(json.dumps(data), encoding="utf-8")
    elif problem == "malformed":
        profile.write_bytes(b'{"PRIVATE-MARKER":1,"PRIVATE-MARKER":2}')
    elif problem == "journal":
        (root / "run").mkdir()
        (root / "run/upgrade.json").write_bytes(b"{}")
    elif problem == "missing":
        config.unlink()
    elif problem == "symlink":
        outside = config.rename(kit.parent / "outside")
        config.symlink_to(outside)
    elif problem == "hardlink":
        (kit.parent / "outside").hardlink_to(config)
    elif problem == "oversize":
        config.write_bytes(b"x" * (2**20 + 1))
    else:
        ref = kit / "proxy" / ("deployment_config.py" if problem == "renderer" else PORTAL)
        ref.write_bytes(b'raise RuntimeError("PRIVATE-MARKER")')
    candidate = kit.parent / "candidate.conf"
    _review(kit, root, candidate=candidate, error=True)
    assert not candidate.exists()
