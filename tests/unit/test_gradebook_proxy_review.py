"""Real kit CLI with synthetic deployments matching each supported proxy generation."""
from hashlib import sha256
import stat

import pytest

from scripts import build_classroom_update, gradebook_proxy_review
from scripts.deploy import deployment_config
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401


@pytest.fixture
def kit(tmp_path):
    release = tmp_path.resolve() / "update"
    build_classroom_update.install_tool(release, target=37)
    for name, pin in gradebook_proxy_review.PINS.items():
        assert sha256((release / "proxy" / name).read_bytes()).hexdigest() == pin
    return release


def _before(kit, generation, platform="ubuntu"):
    # Derive .32/33 from the independently pinned .36 template in the preceding
    # updater. The .37 CLI must recognize actual previous renderer output.
    previous = kit.parent / "older-kit"
    build_classroom_update.install_tool(previous, target=36)
    return _install(previous, platform, previous=generation == 32)


@pytest.mark.parametrize("platform", ["macos", "ubuntu"])
@pytest.mark.parametrize("generation", [32, 36])
def test_previous_file_sets_and_expected_change_list(kit, platform, generation):
    root = _before(kit, generation, platform)
    result = _review(kit, root)
    changes = ["gradebook-xlsx"] + (["faculty-rate-limit"] if generation == 32 else [])
    assert result["status"] == "review-needed" and result["changes"] == changes
    current = (root / "config/nginx.conf").read_text()
    candidate = root.parent / "candidate.conf"
    result = _review(kit, root, candidate=candidate)
    assert result["changes"] == changes and result["next_include_matches"]
    assert result["candidate_sha256"] == sha256(candidate.read_bytes()).hexdigest()
    assert stat.S_IMODE(candidate.stat().st_mode) == 0o600 and candidate.stat().st_nlink == 1
    new, _ = deployment_config._render_nginx(
        deployment_config.load_profile(root / "deployment.json"), kit / "proxy", root)
    assert new == candidate.read_text()
    assert new.count(r"|gradebook\.xlsx") == 1
    if generation == 36:
        assert new.replace(r"|gradebook\.xlsx", "") == current
    candidate.write_bytes(b"do-not-replace")
    _review(kit, root, candidate=candidate, error=True)
    assert candidate.read_bytes() == b"do-not-replace"
    (root / "config/nginx.conf").write_text(new)
    updated = _review(kit, root)
    assert updated["status"] == "separate-ready" and updated["changes"] == []


@pytest.mark.parametrize("name", ["nginx.conf", "nginx-next.locations.conf"])
@pytest.mark.parametrize("generation", [32, 36, 37])
def test_custom_files_do_not_produce_a_candidate(kit, name, generation):
    root = _before(kit, generation) if generation != 37 else _install(kit, previous=False)
    path = root / "config" / name
    path.write_bytes(path.read_bytes() + b"# PRIVATE-MARKER\n")
    result = _review(kit, root)
    assert result["status"] == "custom-config" and result["changes"] == []
    assert result["next_include_matches"] is (name == "nginx.conf")
    candidate = kit.parent / "candidate.conf"
    _review(kit, root, candidate=candidate, error=True)
    assert not candidate.exists()


@pytest.mark.parametrize("name", list(gradebook_proxy_review.PINS))
def test_altered_inputs_do_not_run_or_publish(kit, name):
    root = _before(kit, 36)
    candidate = kit.parent / "candidate.conf"
    (kit / "proxy" / name).write_bytes(b'raise RuntimeError("PRIVATE-MARKER")')
    _review(kit, root, candidate=candidate, error=True)
    assert not candidate.exists()


@pytest.mark.parametrize("case", ["in-flight", "alias", "site", "kit", "current"])
def test_never_overwrite_or_issue_unnecessary_candidate(kit, case):
    root = _install(kit, previous=False) if case == "current" else _before(kit, 36)
    dest = kit.parent / "candidate.conf"
    if case == "in-flight":
        (root / "run").mkdir()
        (root / "run/upgrade.json").write_bytes(b"{}")
    elif case == "alias":
        alias = kit.parent / "alias"
        alias.symlink_to(root, target_is_directory=True)
        dest = alias / dest.name
    elif case in ("site", "kit"):
        dest = (root if case == "site" else kit) / dest.name
    _review(kit, root, candidate=dest, error=True)
    assert not dest.exists()
