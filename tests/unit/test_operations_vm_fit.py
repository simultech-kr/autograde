"""Synthetic fixtures for the installed menu checks. No VM or network required."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts.portal_update import (account_release, board_release, field_release, fit_release,
                                   refresh_release, session_release, start_release)


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def installed(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_menu_fit_assets as fit

    for folder in ("source/src/autograde", ".venv/lib/python3.12/site-packages/autograde"):
        package = tmp_path / folder
        package.mkdir(parents=True)
        (package / "web_tokens.css").write_bytes(b"--menu-header-height")
        (package / "instructor_browser.py").write_bytes(b"--menu-header-height ResizeObserver scrollTop")
    build = tmp_path / "source/web/.next"
    static = build / "static"
    static.mkdir(parents=True)
    (static / "fit.css").write_bytes(
        b".ag-task-menu{max-height:840px;--menu-header-height:1px;padding-block:8px;scrollbar-gutter:stable}"
        b"[data-compact] .location_context__hash{white-space:nowrap;text-overflow:ellipsis}")
    for route, component in (("page", "InstructorDashboard"), ("classroom/page", "ClassroomDashboard"),
                             ("student/page", "StudentPortal")):
        reference = build / f"server/app/{route}_client-reference-manifest.js"
        reference.parent.mkdir(parents=True, exist_ok=True)
        script = f"static/{component}.js"
        (build / script).write_bytes(b"contextLabel:student,a.materialsVisit===id,materialsVisit:id"
                                     if component == "StudentPortal" else b"--menu-header-height ResizeObserver scrollTop")
        metadata = {
            "entryCSSFiles": {"/host/src/app/layout": [{"path": "static/fit.css"}]},
            "clientModules": {f"/host/{component}.tsx": {"chunks": ["123", script]}},
        }
        reference.write_text(f'globalThis.__RSC_MANIFEST["/{route}"]={json.dumps(metadata)};')
    fit.require_fit_assets(fit.check_fit_assets(tmp_path))
    return fit, static


@pytest.mark.parametrize("name", ["StudentPortal.js", "InstructorDashboard.js", "ClassroomDashboard.js", "fit.css"])
def test_stale_unreferenced_assets_do_not_hide_missing_route_code(installed, tmp_path, name):
    fit, static = installed
    original = static / name
    original.rename(static / ("old-" + name))
    original.write_bytes(b"previous version")
    with pytest.raises(ValueError, match="Missing menu fit marker"):
        fit.check_fit_assets(tmp_path)


def test_reject_old_installed_python_and_misplaced_bundle(installed, tmp_path):
    fit, static = installed
    installed_css = tmp_path / ".venv/lib/python3.12/site-packages/autograde/web_tokens.css"
    installed_css.write_bytes(b"--menu-header-height:old")
    with pytest.raises(ValueError, match="differs from release"):
        fit.check_fit_assets(tmp_path)
    with pytest.raises(ValueError, match="asset path"):
        fit._bundle(static.parent, ["static/../fit.css"], ".css")


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Compact guest uses POSIX")
@pytest.mark.parametrize("number,release", [(54, fit_release), (55, account_release),
                                             (56, start_release), (57, session_release),
                                             (58, board_release), (59, refresh_release), (60, field_release)])
def test_fit_compact_guest_gets_pinned_index_and_verified_checker(monkeypatch, number, release):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_compact_ubuntu as compact

    index = (ROOT / f"docs/testing/assets/compact{number}/SHA256SUMS").read_bytes()
    assert sha256(index).hexdigest() == release.SUMS_PIN
    assert compact.RELEASES[release.SUMS_PIN] == release.VERSION
    stream = BytesIO()
    compact.payload(stream, b"test-kit", b"test-node")
    with tarfile.open(fileobj=stream) as archive:
        for row in archive.extractfile("INPUTS").read().decode().splitlines():
            pin, path = row.split("  ")
            assert sha256(archive.extractfile(path).read()).hexdigest() == pin
        assert archive.extractfile("check_menu_fit_assets.py").read() == (
            ROOT / "tests/isolated/check_menu_fit_assets.py").read_bytes()
        assert archive.extractfile("check_compact_seat.py").read() == (
            ROOT / "tests/isolated/check_compact_seat.py").read_bytes()
        compile(archive.extractfile("install.py").read(), "install.py", "exec")
        probe = archive.extractfile("field_probe.py").read()
        assert probe == compact.FIELD_PROBE.encode()
        compile(probe, "field_probe.py", "exec")


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Compact guest uses POSIX")
@pytest.mark.parametrize("release", [refresh_release, field_release])
@pytest.mark.parametrize("mismatch", [None, "node", "wrapper", "payload", "index", "compact-index"])
def test_refresh_server_kit_checks_outer_and_inner_pins_before_docker(monkeypatch, tmp_path, mismatch, release):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_compact_ubuntu as compact

    raw_index = b"synthetic delivery index"
    index_pin = sha256(raw_index).hexdigest()
    assert compact.RELEASES[release.DELIVERY_PIN] == release.VERSION
    monkeypatch.setitem(compact.RELEASES, index_pin, release.VERSION)
    monkeypatch.setattr(release, "DELIVERY_PIN", index_pin)
    node = b"node"
    monkeypatch.setitem(compact.NODE, "amd64", sha256(node).hexdigest())
    payloads, inner = {}, []
    tmp_path = tmp_path.resolve()
    for edition in ("standard", "google"):
        name = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
        wrapper = f"Autograde-Server-{release.VERSION}-{edition}-ubuntu-amd64.zip"
        body = payloads[edition] = edition.encode()
        inner.append(f"{sha256(body).hexdigest()}  {name}\n")
        with ZipFile(tmp_path / wrapper, "w") as kit:
            kit.writestr(name, b"stale" if mismatch == "payload" and edition == "google" else body)
        monkeypatch.setitem(release.DELIVERIES, wrapper, sha256((tmp_path / wrapper).read_bytes()).hexdigest())
    if mismatch == "wrapper":
        (tmp_path / wrapper).write_bytes(b"bad zip")
    (tmp_path / "SHA256SUMS").write_bytes(raw_index + (b"!" if mismatch == "index" else b""))
    (tmp_path / "node.tgz").write_bytes(b"bad" if mismatch == "node" else node)
    expected = "".join(inner).encode()
    monkeypatch.setattr(release, "SUMS_PIN", sha256(expected).hexdigest())
    if mismatch == "compact-index":
        expected += b"!"
    read = compact.read
    monkeypatch.setattr(compact, "read", lambda path, limit:
                        expected if path.parent.name == f"compact{release.VERSION[-2:]}" else read(path, limit))
    options = SimpleNamespace(kits=tmp_path, architecture="amd64", node=tmp_path / "node.tgz")
    if mismatch:
        with pytest.raises(ValueError, match="original|checksum|Node|compact index"):
            compact.inputs(options)
    else:
        assert compact.inputs(options) == (payloads, node, release.VERSION)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Compact guest uses POSIX")
@pytest.mark.parametrize("field,bad", [
    ("installed_modules", 4), ("matched_report", 1), ("rehearsal_page", False),
    ("status_transitions", 2), ("rejected", None), ("rejected", "backup_digest_mismatch"),
    ("shared_seat_route", 1), ("shared_seat_route", False), ("recovery", None),
])
def test_field_guest_requires_real_comparison_and_stale_history_refusal(monkeypatch, field, bad):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_compact_ubuntu as compact

    report = dict(shared_seat_route=True, recovery=dict(
        installed_modules=5, status_transitions=3, rehearsal_page=True, matched_report=True,
        rejected="restore_would_revive_data",
    ))
    compact.verify_field(report)
    target = report if field in report else report["recovery"]
    target[field] = bad
    with pytest.raises(ValueError, match="recovery"):
        compact.verify_field(report)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Compact guest uses POSIX")
def test_amd64_offline_field_record_matches_the_released_server_and_wheel(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_compact_ubuntu as compact

    assets = ROOT / "docs/testing/assets"
    data = json.loads((assets / "ubuntu-field60/amd64-offline.json").read_bytes())
    catalog = (assets / "compact60/SHA256SUMS").read_bytes()
    assert sha256(catalog).hexdigest() == field_release.SUMS_PIN
    assert data["ok"] is True and data["release"] == field_release.VERSION
    assert data["architecture"] == "amd64" and data["ubuntu_image"] == compact.BASE
    assert data["node_sha256"] == compact.NODE["amd64"]
    assert data["install_network"] is data["started"] is data["production_approved"] is False
    assert set(data["editions"]) == {"standard", "google"}
    for edition, row in data["editions"].items():
        name = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
        assert f"{row['kit_sha256']}  {name}" in catalog.decode().splitlines()
        assert row["server_sha256"] == field_release.ARCHIVES[edition]
        assert row["wheel_sha256"] == field_release.WHEEL
        assert row["ok"] is True and row["release"] == data["release"] and row["edition"] == edition
        assert row["machine"] == "x86_64" and row["ubuntu"] == "24.04"
        assert row["native_imports"] is row["pip_check"] is True
        assert row["score_refresh"]["timer_cases"] == 72
        assert row["operations_board"]["teacher"] == 403 and row["operations_board"]["administrator"] == 200
        compact.require_fit_assets(row["fit_assets"])
        compact.verify_field(row)
