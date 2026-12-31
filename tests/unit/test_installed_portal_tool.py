"""Checks independent of a school account, production data or a local service."""
from base64 import b64decode
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_installed_portal as builder
from scripts.installed_portal import baseline, main, scan, view


ARGS = ["--installation", "/srv/server", "--edition", "standard", "--output", "/opt/new"]


@pytest.mark.parametrize("args", [[], ARGS[:-2], ARGS + ARGS[2:4], ARGS + ARGS[-2:],
                                  ARGS + ARGS[:2], ARGS + ["--other"], ARGS[:3] + ["test"] + ARGS[4:],
                                  ["--inst", *ARGS[1:]], ["--out", *ARGS[1:]]])
def test_invalid_option_does_not_echo_path(args, capsys):
    with pytest.raises(SystemExit) as ex:
        main.options(args)
    assert ex.value.code == 2
    assert "/srv/server" not in capsys.readouterr().err


def test_paths_are_only_resolved_lexically(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root, edition, output = main.options(["--installation", "old/../tree", "--edition", "google", "--output", "new"])
    assert (root, edition, output) == (Path.cwd() / "old/../tree", "google", Path.cwd() / "new")


def test_refuse_unknown_reference_and_modified_archive(tmp_path):
    with pytest.raises(ValueError, match="기준 파일"):
        builder.package(b"{}")
    source = tmp_path / ("Autograde-Portal-Evidence-" + scan.RELEASE)
    source.mkdir()
    (source / (source.name + ".zip")).write_bytes(b"untrusted archive")
    with pytest.raises(ValueError, match="원본 검토 자료"):
        baseline.build(tmp_path)


@pytest.mark.parametrize("path", ["../p", ".venv/x", "source/../p", "source/f\\oo", "source/f\n", "source//f"])
def test_reject_bad_baseline_path(path):
    with pytest.raises(ValueError):
        baseline._component("source", "fixture", "1", "a" * 64, {path: (1, "a" * 64)})


def example():
    return dict(release=scan.RELEASE, edition="google", target="ubuntu-arm64",
                reference_sha256=scan.REFERENCE, checked_utc="2026-12-27T00:00:00+00:00",
                passed=True, unexpected=dict(npm=0, python=0, source=0),
                absent_optional=['x <unsafe>'], review=[dict(status="matched", group="웹 패키지",
                title="<case>", version="", id="x", sha256="a" * 64)],
                components=[dict(name='</bdi><script>bad()', version="a < 2", group="npm",
                files=1, native=0, notices=0, failed=0, issues=[])])


def test_offline_export_preserves_report_bytes_without_loading_another_file():
    report = example()
    page = view.render(report).decode()
    assert "<script>bad()" not in page and "<unsafe>" not in page and "<case>" not in page
    assert "&lt;case&gt;" in page and "&lt;script&gt;" in page
    assert "connect-src 'none'" in page and 'href="report.json"' not in page
    link, = re.findall(r'href="data:application/json;base64,([^"]+)"', page)
    assert b64decode(link, validate=True) == view.serialized(report)
    assert json.loads(b64decode(link)) == report
    report["unexpected"]["source"] = 1
    assert "전체 판정 보류" in view.render(report).decode()


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Recipient platform")
def test_report_never_replaces_an_existing_directory_or_publishes_partial_data(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "source"
    root.mkdir()
    dest = root.parent / "out"
    monkeypatch.setattr(scan, "inspect", lambda *args: example())
    with monkeypatch.context() as m:
        m.setattr(view, "render", lambda _: (_ for _ in ()).throw(OSError()))
        with pytest.raises(OSError):
            main.check(root, "standard", dest, b"")
    assert list(root.parent.iterdir()) == [root]
    dest.mkdir()
    for output in (dest, root / "inside"):
        with pytest.raises(ValueError):
            main.check(root, "standard", output, b"")
    assert not list(dest.iterdir()) and not list(root.iterdir())


@pytest.mark.skipif(not os.getenv("AUTOGRADE_SOURCE_TEST_KITS"), reason="Pinned .50 media required")
def test_build_and_read_all_six_independent_profiles(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    dest = tmp_path.resolve() / "tool"
    hashes = builder.build(media, dest)
    app = dest / builder.TOOL
    with ZipFile(dest / builder.ARCHIVE) as outer:
        assert set(outer.namelist()) == {builder.TOOL, "SHA256SUMS", "README.md"}
        assert app.read_bytes() == outer.read(builder.TOOL)
    assert hashes[builder.TOOL] == sha256(app.read_bytes()).hexdigest()
    with ZipFile(app) as installed:
        raw = installed.read("reference.json")
        data = json.loads(raw)
    assert sha256(raw).hexdigest() == scan.REFERENCE
    assert app.read_bytes() == builder.package(raw)
    assert len(data["review"]) == 50
    assert set(data["profiles"]) == {edition + "/" + os_name for edition in ("standard", "google")
                                    for os_name in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")}
    for key, ids in data["profiles"].items():
        rows = [data["components"][i] for i in ids]
        assert len({r["origin_sha256"] for r in rows}) == len(rows)
        fallback = [r["name"] for r in rows if r.get("fallback")]
        assert set(fallback) == baseline.FALLBACK
        active = [c for c in rows if not c.get("fallback")]
        google = key.startswith("google/")
        assert sum(len(r["files"]) for r in active) == (14176 if google else 13808)
        assert len(active) == (89 if google else 81)
        assert scan._tree(rows).keys() == {"source", ".venv"}
        checks = [dict(origin_sha256=r["origin_sha256"], failed=0) for r in active]
        cases = list(scan._review(data, key, checks, fallback))
        counts = Counter(c["status"] for c in cases)
        direct = 27 + int(key.endswith("ubuntu-arm64")) + int(google)
        assert counts == dict(parent_matched=6, absent_optional=2, test_only=5,
                              matched=direct, other_profile=37-direct)
        assert next(c for c in cases if c["title"] == "pyasn1-modules")["status"] == (
            "matched" if google else "other_profile")
        semver, = [c for c in rows if c["group"] == "semver"]
        assert semver["version"] == "7.8.6" and semver["notices"] == 1
        assert len(semver["files"]) == 3
    result = subprocess.run([sys.executable, "-IB", app, *ARGS], capture_output=True, timeout=10)
    assert result.returncode == 2 and b"-ISB" in result.stderr
    assert b"/srv/server" not in result.stderr
