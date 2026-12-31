"""A proxy proposal must never touch a deployment or accept changed inputs."""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from scripts import build_practice_update, build_shared_ip_update
from scripts.deploy import deployment_config as renderer
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401


@pytest.fixture
def env(tmp_path):
    folder = tmp_path.resolve()
    old, kit = folder / "prior", folder / "update"
    build_practice_update.install_tool(old)
    build_shared_ip_update.install_tool(kit)
    root = _install(old, previous=False)
    return root, kit, folder / "proposal.conf"


def test_issued_update_keeps_the_same_reviewer_and_proxy(env):
    _, kit, _ = env
    reviewer = (kit / "proxy-review.py").read_bytes()
    portal = (kit / "proxy/config/nginx-autograde-portal.conf.example").read_bytes()
    assert hashlib.sha256(reviewer).hexdigest() == "4a1024f6172d6b2de00ad237a81b7f3c0601d5dfebb8d924317e136fab51ec90"
    assert hashlib.sha256(portal).hexdigest() == "2bd48e1512a6a762312d1e7c332bf4eecd31b69ddf31d9e3120ccfd646831d10"


@pytest.mark.parametrize("bad", [
    "new-proxy", "old-proxy", "journal", "alias", "link", "outside-link", "stale", "in-root", "in-kit",
])
def test_proposal_rejects_untrusted_inputs_and_destinations(env, bad):
    root, kit, dest = env
    live = root / "config/nginx.conf"
    saved = live.read_bytes()
    if bad in {"new-proxy", "old-proxy"}:
        template = kit / "proxy" / ("previous-portal.conf.example" if bad == "old-proxy"
                                    else "config/nginx-autograde-portal.conf.example")
        template.write_bytes(template.read_bytes() + b"# altered\n")
    if bad == "journal":
        (root / "run").mkdir()
        (root / "run/upgrade.json").write_text("{}")
    if bad == "alias":
        original = root.parent / "original"
        live.rename(original)
        live.symlink_to(original)
    if bad == "link":
        os.link(live, root.parent / "original")
    if bad == "outside-link":
        dest.symlink_to(root.parent / "not-created")
    if bad == "stale":
        dest.write_text("keep")
    if bad == "in-root":
        dest = root / "candidate"
    if bad == "in-kit":
        dest = kit / "candidate"
    _review(kit, root, candidate=dest, error=True)
    assert live.read_bytes() == saved and not (root.parent / "not-created").exists()
    if bad == "outside-link":
        assert dest.is_symlink()
    elif bad == "stale":
        assert dest.read_text() == "keep"
    else:
        assert not os.path.lexists(dest)


@pytest.mark.skipif(not shutil.which("nginx") or not shutil.which("openssl"), reason="Local nginx and openssl required")
def test_native_nginx_accepts_separate_proposal_without_reloading(env):
    root, kit, dest = env
    profile = root / "deployment.json"
    certificate, key = root / "student.crt", root / "student.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-keyout", key, "-out", certificate],
                   check=True, capture_output=True, timeout=20)
    config = json.loads(profile.read_text())
    config.update(tls_certificate=str(certificate), tls_key=str(key))
    profile.write_text(json.dumps(renderer.validate_profile(config)))
    before, _ = renderer._render_nginx(renderer.load_profile(profile), root.parent / "prior/proxy", root)
    live = root / "config/nginx.conf"
    live.write_text(before)
    result = _review(kit, root, candidate=dest)
    assert hashlib.sha256(dest.read_bytes()).hexdigest() == result["candidate_sha256"]
    for directory in renderer.RUNTIME_DIRECTORIES:
        (root / directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    # -t checks the staged proposal only, with a disposable prefix and certificate.
    subprocess.run(["nginx", "-t", "-p", str(root) + "/", "-c", str(dest), "-e", "stderr"],
                   check=True, capture_output=True, timeout=10)
    assert live.read_text() == before and "portal_drafts" not in before
    assert "zone=portal_drafts" in dest.read_text()
