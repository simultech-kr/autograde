"""Run the standalone .38 reviewer for stock and customized institutional sites."""
from hashlib import sha256
from pathlib import Path
import stat
import tarfile

import pytest

from scripts import build_classroom_update, publication_proxy_review
from scripts.deploy import deployment_config
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401
from test_gradebook_proxy_review import _before


@pytest.fixture
def kit(tmp_path):
    folder = tmp_path.resolve() / "new-kit"
    build_classroom_update.install_tool(folder, target=38)
    assert (folder / "proxy-review.py").read_bytes() == publication_proxy_review.program()
    for name, pin in publication_proxy_review.PINS.items():
        assert sha256((folder / "proxy" / name).read_bytes()).hexdigest() == pin
    return folder


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_actual_38_server_uses_the_same_renderer_and_templates(kit, edition):
    server = Path(__file__).resolve().parents[3] / "output/Autograde-Python-Institution-R10.49.38/server"
    if not server.is_dir():
        pytest.skip("Needs the two reviewed R10.49.38 institution archives")
    archive = server / (edition + ".tar.gz")
    assert sha256(archive.read_bytes()).hexdigest() == build_classroom_update.TARGETS[38][edition]
    with tarfile.open(archive, "r:gz") as members:
        for name in publication_proxy_review.PINS:
            relative = "scripts/deploy/" + name if name == "deployment_config.py" else name
            source = members.extractfile("Autograde-Institution-Python/source/" + relative)
            assert source.read() == (kit / "proxy" / name).read_bytes()


@pytest.mark.parametrize("platform,edition", [("ubuntu", "standard"), ("macos", "google")])
@pytest.mark.parametrize("generation", [32, 36, 37, 38])
def test_post_uses_web_default_and_preserves_editions(kit, platform, edition, generation):
    if generation < 37:
        root = _before(kit, generation, platform)
    else:
        previous = kit
        if generation == 37:
            previous = kit.parent / "previous"
            build_classroom_update.install_tool(previous, target=37)
        root = _install(previous, platform, previous=False)
    latest, include = deployment_config._render_nginx(
        deployment_config.load_profile(root / "deployment.json"), kit / "proxy", root)
    assert "semester-results" not in include
    assert latest.count(r"|gradebook\.xlsx") == 1
    web = latest.split("\nserver {\n")[1]
    catch_all = web.split("    location / {\n")[1]
    assert "proxy_pass http://127.0.0.1:18081;" in catch_all
    assert "access_log off;" in catch_all
    result = _review(kit, root)
    assert result["semester_post_route"] == "web-default" and result["profile_edition"] == edition
    assert result["next_include_matches"]
    dest = kit.parent / "proposed.conf"
    if generation >= 37:
        assert result["status"] == "separate-ready" and result["changes"] == []
        assert (root / "config/nginx.conf").read_text() == latest
        _review(kit, root, candidate=dest, error=True)
        assert not dest.exists()
    else:
        assert result["status"] == "review-needed"
        assert result["changes"] == ["gradebook-xlsx"] + (["faculty-rate-limit"] if generation == 32 else [])
        proposed = _review(kit, root, candidate=dest)
        assert proposed["candidate_sha256"] == sha256(dest.read_bytes()).hexdigest()
        assert dest.read_text() == latest and stat.S_IMODE(dest.stat().st_mode) == 0o600
        _review(kit, root, candidate=dest, error=True)
        assert dest.read_text() == latest


@pytest.mark.parametrize("name", ["nginx.conf", "nginx-next.locations.conf"])
def test_unknown_locations_never_report_verified_route_or_issue_candidate(kit, name):
    root = _install(kit, previous=False)
    config = root / "config" / name
    config.write_bytes(config.read_bytes() + b"# PRIVATE-MARKER\n")
    report = _review(kit, root)
    assert report["status"] == "custom-config" and report["semester_post_route"] == "manual-review"
    assert "/instructor/semester-results/gradebook" in report["message"]
    dest = kit.parent / "new.conf"
    _review(kit, root, candidate=dest, error=True)
    assert not dest.exists()


@pytest.mark.parametrize("name", list(publication_proxy_review.PINS))
def test_modified_reference_refused(kit, name):
    root = _before(kit, 36)
    (kit / "proxy" / name).write_bytes(b'raise RuntimeError("PRIVATE-MARKER")')
    dest = kit.parent / "new.conf"
    _review(kit, root, candidate=dest, error=True)
    assert not dest.exists()
