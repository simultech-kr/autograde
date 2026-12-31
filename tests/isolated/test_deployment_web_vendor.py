"""R10.49.19 offline web-component startup checks on a disposable filesystem.

Use the existing --candidate-archive and --candidate-sha256 options with the
standard R10.49.19 kit and a short private --basetemp (control.sock <=100 bytes).
The independently pinned standard Mac dependency ZIP is read in memory. No npm
or JavaScript executes. Next build marker files are synthetic. The deployment
checks, contained patch, lockfile and the four upstream Next files are real.
Both launch paths are stopped *before* touching a port or launching a process.
"""
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
KIT_PIN = "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68"
BUNDLE = ROOT.parent / "output/Autograde-Python-R10.49.18/operations/offline/standard/macos-arm64.zip"
BUNDLE_PIN = "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792"
NEXT_PIN = "954cc114e2e4f57464f6d2f6640ec9b7a8e493ad4373c692b2d37d135da2806a"
NPM = "npm/next/next-16.4.6.tgz"
COMPONENT = "dist/compiled/semver"
PARTS = ("index.js", "package.json", "LICENSE")
NEXT_FILES = {"package.json", *(f"{COMPONENT}/{name}" for name in PARTS)}
KIT_FILES = {
    "web/package-lock.json", "scripts/next_semver_rebuild.py", "scripts/deploy/deploy.py",
    "scripts/deploy/web_vendor/provenance.json",
    *(f"scripts/deploy/web_vendor/semver/{name}" for name in PARTS),
}
BUILD = ("node_modules/next/dist/bin/next", ".next/BUILD_ID", ".next/server/app/page.js",
         ".next/server/app/student/page.js", ".next/server/app/healthz/route.js",
         ".next/static/css/site.css", ".next/static/chunks/portal.js")
pytestmark = pytest.mark.integration


def pinned(path, pin, limit):
    assert path.is_file() and path.resolve() == path and 0 < path.stat().st_size <= limit
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == pin, f"Unexpected input bytes for {path.name}"
    return raw


def selected(raw, prefix, names):
    result = {}
    allowed = {prefix + key: key for key in names}
    with tarfile.open(mode="r|gz", fileobj=BytesIO(raw)) as tar:
        for member in tar:
            if member.name not in allowed:
                continue
            key = allowed[member.name]
            assert key not in result and member.isfile() and not member.issparse() and 0 < member.size < 1 << 20
            result[key] = tar.extractfile(member).read()
    assert result.keys() == names
    return result


@pytest.fixture(scope="module")
def material(pytestconfig):
    kit = pytestconfig.getoption("--candidate-archive")
    pin = pytestconfig.getoption("--candidate-sha256")
    if not kit or pin != KIT_PIN:
        pytest.skip("Supply the trusted R10.49.19 standard kit and SHA-256 for offline component acceptance")
    if sys.platform not in ("darwin", "linux") or os.getuid() == 0:
        pytest.skip("Requires a non-root macOS or Ubuntu installation user")
    if not BUNDLE.exists():
        pytest.skip("Requires the R10.49.18 standard macos-arm64 offline dependency ZIP")
    blob = pinned(Path(kit), KIT_PIN, 16 << 20)
    files = selected(blob, "Autograde-Institution-Python/source/", KIT_FILES)
    with ZipFile(BytesIO(pinned(BUNDLE, BUNDLE_PIN, 128 << 20))) as z:
        assert z.namelist().count(NPM) == 1 and 0 < z.getinfo(NPM).file_size < 45 << 20
        npm = z.read(NPM)
    assert sha256(npm).hexdigest() == NEXT_PIN
    originals = selected(npm, "package/", NEXT_FILES)
    assert json.loads(originals["package.json"])["version"] == "16.4.6"
    print(f"R10.49.19 standard kit {KIT_PIN}, original dependency ZIP {BUNDLE_PIN}, Next 16.4.6 {NEXT_PIN}")
    return files, originals


def write(folder, files):
    for key, data in files.items():
        path = folder / key
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data)


class PastWebCheck(Exception):
    """Positive control reached the next step. Do not perform it."""


@pytest.fixture
def setup(material, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    if len(os.fsencode(root / "run/control.sock")) > 100:
        pytest.skip("Select a short, disposable --basetemp for the supervisor socket path check")
    scripts = ROOT / "scripts/deploy"
    monkeypatch.syspath_prepend(str(scripts))
    deploy, supervisor = import_module("deploy"), import_module("supervisor")
    assert Path(deploy.__file__).resolve() == scripts / "deploy.py"
    assert Path(supervisor.__file__).resolve() == scripts / "supervisor.py"

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network or process activity")

    def next_step(*args, **kwargs):
        raise PastWebCheck

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(deploy, "execute", forbidden)
    monkeypatch.setattr(deploy, "status", lambda root: {"running": False})
    monkeypatch.setattr(deploy, "_check_listener_ports", next_step)
    monkeypatch.setattr(supervisor, "installed_http_server", next_step)
    profile = {"platform": "macos" if sys.platform == "darwin" else "ubuntu"}
    files, originals = material
    source = root / "source"
    web = source / "web"
    nxt = web / "node_modules/next"
    target = nxt / COMPONENT
    write(source, files)
    write(nxt, originals)
    (root / "run").mkdir(mode=0o700)
    assert deploy.WEB_VENDOR_FILES <= files.keys()
    assert (source / deploy.WEB_TOOL).read_bytes() == (ROOT / deploy.WEB_TOOL).read_bytes()
    with pytest.raises(ValueError, match="semver"):
        deploy._web_component(source, verify=True)
    selected_paths = deploy._web_component(source, verify=False)
    assert set(selected_paths) == {target / name for name in PARTS}
    assert deploy._web_component(source, verify=True) == selected_paths
    for path in selected_paths:
        assert path.read_bytes() == (source / deploy.WEB_VENDOR / "semver" / path.name).read_bytes()
    assert (target / "index.js").read_bytes() != originals[COMPONENT + "/index.js"]
    write(web, {name: name.encode() for name in BUILD})
    state = dict(status="installed", binaries={"node": "forbidden"},
                 web_runtime_sha256=deploy.web_runtime_digest(root),
                 source_manifest={k: sha256(v).hexdigest() for k, v in files.items()})
    (root / "installation.json").write_text(json.dumps(state))
    deploy.verify_installed_web(root, state)
    return SimpleNamespace(root=root, source=source, web=web, nxt=nxt, target=target, originals=originals,
                           deploy=deploy, supervisor=supervisor, state=state, profile=profile)


def check_both(s, exc, pattern=None):
    with pytest.raises(exc, match=pattern):
        s.deploy.start(s.profile, s.root, s.state)
    with pytest.raises(exc, match=pattern):
        s.supervisor.serve(s.root)
    assert not os.path.lexists(s.root / "run/control.sock")
    assert not (s.root / "logs").exists()


def test_healthy_component_reaches_both_prelaunch_boundaries_without_starting(setup):
    s = setup
    check_both(s, PastWebCheck)
    paths = [s.web / name for name in BUILD] + [s.target / name for name in PARTS]
    spec = {p.relative_to(s.web).as_posix(): sha256(p.read_bytes()).hexdigest() for p in paths}
    assert sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest() == s.state["web_runtime_sha256"]


@pytest.mark.parametrize("file", PARTS)
@pytest.mark.parametrize("change", ["missing", "modified", "linked"])
def test_reject_bad_install(setup, file, change):
    s = setup
    path = s.target / file
    original = path.read_bytes()
    if change == "modified":
        path.write_bytes(original + b"\n")
    else:
        path.unlink()
        if change == "linked":
            copy = s.root / "copy"
            copy.write_bytes(original)
            path.symlink_to(copy)
    for check in (lambda: s.deploy._web_component(s.source, verify=True),
                  lambda: s.deploy.web_runtime_digest(s.root),
                  lambda: s.deploy.verify_installed_web(s.root, s.state)):
        with pytest.raises(ValueError, match="semver"):
            check()
    check_both(s, ValueError, "semver")
    if change == "missing":
        assert not path.exists()
    elif change == "linked":
        assert path.is_symlink()
    else:
        assert path.read_bytes() == original + b"\n"


def test_npm_ci_restore_does_not_silently_repair_a_built_server(setup):
    s = setup
    write(s.nxt, s.originals)
    check_both(s, ValueError, "semver")
    with pytest.raises(ValueError, match="semver"):
        s.deploy._web_component(s.source, verify=False)
    for key, data in s.originals.items():
        assert (s.nxt / key).read_bytes() == data


@pytest.mark.parametrize("key", ["scripts/deploy/web_vendor/provenance.json",
                                 "scripts/deploy/web_vendor/semver/index.js",
                                 "scripts/next_semver_rebuild.py", "web/package-lock.json"])
def test_reject_missing_source(setup, key):
    s = setup
    (s.source / key).unlink()
    check_both(s, ValueError, "semver")


@pytest.mark.parametrize("change", ["digest", "missing", "pins", "asset"])
def test_reject_invalid_fingerprint(setup, change):
    s = setup
    if change == "digest":
        s.state["web_runtime_sha256"] = "0" * 64
    elif change == "missing":
        del s.state["web_runtime_sha256"]
    elif change == "pins":
        del s.state["source_manifest"][s.deploy.WEB_TOOL]
    else:
        (s.web / BUILD[-1]).write_bytes(b"changed")
    (s.root / "installation.json").write_text(json.dumps(s.state))
    check_both(s, ValueError, "설치 기록|설치 시점")
