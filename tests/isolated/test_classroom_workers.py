"""Check the disposable HTTPS profile without launching browsers, Nginx or a container runtime."""
import os

import pytest

import classroom_https
from autograde.platform_http import create_server


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Deployment profiles need POSIX install paths")
IMAGE = "example.invalid/workshop@sha256:" + "a" * 64


def _render(folder, count):
    return classroom_https._deploy(
        folder.resolve(), IMAGE, (24001, 24002, 24003), (25001, 25002),
        native=True, http_server="builtin-pilot", worker_count=count)


@pytest.mark.parametrize("count", [1, 4, 8, 16])
def test_disposable_worker_count_roundtrips_through_pilot_config(tmp_path, count):
    factory, loaded = _render(tmp_path, count)
    assert factory is create_server and loaded == count
    assert f"bundle_worker_count,{count}" in (tmp_path / "pilot.csv").read_text().splitlines()


@pytest.mark.parametrize("count", [0, 17])
def test_disposable_workers_follow_institution_limits(tmp_path, count):
    with pytest.raises(ValueError, match="worker_count"):
        _render(tmp_path, count)
    assert not (tmp_path / "pilot.csv").exists()


def test_wrong_rendered_pool_size_cannot_certify_a_different_capacity(tmp_path, monkeypatch):
    original = classroom_https.render_installation

    def render_default(profile, *args):
        return original({**profile, "worker_count": 4}, *args)

    monkeypatch.setattr(classroom_https, "render_installation", render_default)
    with pytest.raises(AssertionError, match="worker count"):
        _render(tmp_path, 8)
