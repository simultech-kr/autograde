"""Exercise the school-side verifier without the real installation or student data."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import school_comparison as tool
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="The verifier requires POSIX descriptor operations")
SRC, PY, WEB = tool.SOURCE, tool.PYTHON, tool.WEB
MANIFEST = ".autograde-source-manifest.json"
METADATA = "demo-1.dist-info/METADATA"
BIN = ".bin/demo"
JS = "demo/cli.js"


def pin(raw):
    return sha256(raw).hexdigest()


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.fixture
def site(tmp_path):
    root = tmp_path.resolve() / "school"
    tables = {SRC: {}, PY: {}, WEB: {}}

    def install(section, key, owner, data):
        put(root / section / key, data)
        tables[section][key] = [owner, len(data), pin(data)]

    install(SRC, "server/app.py", "server", b"server")
    install(SRC, "web/package.json", "server", b"{}")
    manifest = {key: row[2] for key, row in tables[SRC].items()}
    install(SRC, MANIFEST, "server", json.dumps(manifest, indent=2).encode())
    tables[SRC][MANIFEST][2] = pin(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode())
    install(PY, METADATA, "demo", b"Name: demo")
    install(WEB, JS, "demo", b"command")
    for owner in tool.OPTIONAL:
        install(WEB, owner + "/package.json", owner, b"{}")
        install(WEB, owner + "/data", owner, b"wasm")
    (root / WEB / ".bin").mkdir()
    (root / WEB / BIN).symlink_to("../" + JS)
    rows = []
    for i in range(32):
        section = (SRC, PY, WEB)[i % 3]
        path = next(iter(tables[section]))
        owner, _, digest = tables[section][path]
        rows.append(dict(evidence=pin(str(i).encode()), owner=owner, root=section, entry=path, sha256=digest))
    return root, dict(roots=tables, bins={BIN: "../" + JS}, review=rows, scope="standard/macos-arm64",
                      release="R10.49.23", kit="a" * 64, transfer="b" * 64, report_sha256="c" * 64)


def test_clean_reordered_manifest_and_known_generated_files(site):
    root, ref = site
    manifest = root / SRC / MANIFEST
    data = json.loads(manifest.read_bytes())
    manifest.write_text(json.dumps(dict(reversed(data.items())), indent=2))
    for section, key in ((SRC, "server/__pycache__/app.pyc"), (SRC, "web/.next/cache"),
                         (WEB, ".package-lock.json"), (PY, "demo-1.dist-info/RECORD"), (PY, "pip/cli.py")):
        put(root / section / key, b"generated")
    report = tool.compare(root, ref)
    assert report["passed"] and report["groups"][WEB]["counts"]["bin_links"] == 1
    assert all(g["counts"]["matched"] == g["expected"] for g in report["groups"].values())
    assert not report["license_review_complete"] and not report["production_approved"]
    assert len(report["review"]) == 32 and all(r["review_required"] and r["container_verified"]
                                               for r in report["review"])
    assert all("container_verified" not in r for r in ref["review"])


def test_equally_sized_duplicate_manifest_key_is_not_a_reordering(site):
    root, ref = site
    path = root / SRC / MANIFEST
    original = json.loads(path.read_bytes())
    compact = json.dumps(original, sort_keys=True, separators=(",", ":")).encode()
    size = ref["roots"][SRC][MANIFEST][1] = len(compact) + 95
    duplicate = b'{"server/app.py":"' + b'0' * 64 + b'",' + compact[1:]
    assert len(duplicate) <= size and json.loads(duplicate) == original
    path.write_bytes(duplicate.ljust(size))
    assert tool.compare(root, ref)["groups"][SRC]["examples"] == [dict(file=MANIFEST, reason="changed")]


def test_render_limits_examples_and_escapes_trusted_names(site):
    root, ref = site
    for i in range(42):
        ref["roots"][SRC][f"server/<tag>{i}"] = ["server", 1, pin(b"x")]
    report = tool.compare(root, ref)
    group = report["groups"][SRC]
    assert group["counts"]["missing"] == 42 and len(group["examples"]) == 40
    page = tool.render(report)
    assert b"<tag>" not in page and b"&lt;tag&gt;" in page


@pytest.mark.parametrize("section,key,change", [(SRC, "server/app.py", "missing"), (WEB, JS, "changed"),
                                               (PY, METADATA, "hardlink"), (SRC, MANIFEST, "malformed"),
                                               (SRC, MANIFEST, "modified"), (PY, METADATA, "symlink")])
def test_damaged_files_only_invalidate_their_group(site, section, key, change):
    root, ref = site
    path = root / section / key
    before = path.read_bytes()
    path.unlink()
    other = root.parent / "external"
    if change in {"hardlink", "symlink"}:
        other.write_bytes(before)
        (path.symlink_to if change == "symlink" else path.hardlink_to)(other)
    elif change == "modified":
        path.write_bytes(before.replace(b"app.py", b"bad.py"))
    elif change != "missing":
        path.write_bytes(b"!" * len(before))
    report = tool.compare(root, ref)
    group = report["groups"][section]
    assert not report["passed"] and group["affected"] == [ref["roots"][section][key][0]]
    assert group["examples"] == [dict(file=key, reason="missing" if change == "missing" else "changed")]
    assert all(r["container_verified"] == (r["root"] != section) for r in report["review"])


def test_unknown_paths_are_never_read_descended_or_recorded(site, monkeypatch):
    root, ref = site
    secret = "private-student-321"
    content = b"private-solution"
    origin = root / SRC / "server"
    put(origin / (secret + ".py"), content)
    put(origin / secret / "answer.py", content)
    (origin / (secret + "-alias")).symlink_to(origin / secret)
    put(root / "student-records" / "notes", content)
    original_open = os.open

    def checked_open(name, *args, **kwargs):
        assert secret not in str(name)
        return original_open(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", checked_open)
    report = tool.compare(root, ref)
    assert not report["passed"]
    group = report["groups"][SRC]
    assert group["counts"]["unexpected"] == 3 and not group["examples"]
    output = root.parent / "results"
    tool.publish(root, output, report)
    for file in output.iterdir():
        raw = file.read_bytes()
        assert secret.encode() not in raw and content not in raw and bytes(root) not in raw


@pytest.mark.parametrize("path", ["server", "web/.next", "server/__pycache__"])
def test_links_at_expected_or_generated_directories_are_not_followed(site, path):
    root, ref = site
    folder = root / SRC / path
    outside = root.parent / "private"
    if folder.exists():
        folder.rename(outside)
    else:
        outside.mkdir()
    folder.symlink_to(outside, target_is_directory=True)
    report = tool.compare(root, ref)
    assert not report["passed"] and b"private" not in tool.render(report)


@pytest.mark.parametrize("subdir", [SRC, WEB, ".venv"])
def test_root_of_each_checked_tree_may_not_be_a_link(site, subdir):
    root, ref = site
    elsewhere = root.parent / "outside"
    (root / subdir).rename(elsewhere)
    (root / subdir).symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        tool.compare(root, ref)


@pytest.mark.parametrize("replacement", ["missing", "file", "wrong", "equivalent"])
def test_command_links_must_have_exact_target(site, replacement):
    root, ref = site
    binary = root / WEB / BIN
    binary.unlink()
    if replacement == "file":
        binary.write_bytes((root / WEB / JS).read_bytes())
    elif replacement != "missing":
        binary.symlink_to(".././" + JS if replacement == "equivalent" else "/private-student-file")
    report = tool.compare(root, ref)
    assert not report["passed"]
    reason = "missing" if replacement == "missing" else "changed"
    assert report["groups"][WEB]["examples"] == [dict(file=BIN, reason=reason)]
    assert "private-student-file" not in json.dumps(report)


@pytest.mark.parametrize("owner", tool.OPTIONAL)
def test_absent_optional_package_is_allowed_but_empty_or_partial_is_not(site, owner):
    root, ref = site
    package = root / WEB / owner
    shutil.rmtree(package)
    report = tool.compare(root, ref)
    assert report["passed"] and report["groups"][WEB]["optional_absent"] == [owner]
    assert report["groups"][WEB]["counts"]["optional_files_absent"] == 2
    package.mkdir()
    assert not tool.compare(root, ref)["passed"]
    (package / "package.json").write_bytes(b"{}")
    partial = tool.compare(root, ref)["groups"][WEB]
    assert not partial["passed"] and not partial["optional_absent"]
    assert partial["affected"] == [owner] and partial["counts"]["missing"] == 1


def test_write_once_private_report_and_checksums(site):
    root, ref = site
    report = tool.compare(root, ref)
    out = root.parent / "verification"
    tool.publish(root, out, report)
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    files = {f.name: f.read_bytes() for f in out.iterdir()}
    assert set(files) == {"report.json", "SHA256SUMS", "START.html"}
    assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in out.iterdir())
    assert json.loads(files["report.json"]) == report
    assert "대조 범위 일치" in files["START.html"].decode()
    assert set(files["SHA256SUMS"].decode().splitlines()) == {
        f"{pin(files[name])}  {name}" for name in ("report.json", "START.html")}
    with pytest.raises((OSError, ValueError)):
        tool.publish(root, out, dict(report, passed=False))
    assert {f.name: f.read_bytes() for f in out.iterdir()} == files


@pytest.mark.parametrize("where", ["inside", "link", "linked-parent", "missing-parent", "traversal"])
def test_output_requires_new_separate_directory(site, where):
    root, ref = site
    alias = root.parent / "alias"
    alias.symlink_to(root, target_is_directory=True)
    out = {"inside": root / SRC / "report", "link": alias, "linked-parent": alias / "report",
           "missing-parent": root.parent / "absent" / "report", "traversal": root / ".." / "report"}[where]
    with pytest.raises((OSError, ValueError)):
        tool.publish(root, out, tool.compare(root, ref))
    assert not (root / "report").exists() and not (root / SRC / "report").exists()
    assert not (root.parent / "report").exists()
    with pytest.raises((OSError, ValueError)):
        tool.compare(alias, ref)


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or (platform.system(), platform.machine()) not in {
    ("Darwin", "arm64"), ("Linux", "x86_64")}, reason="Run the standalone verifier on its supported hosts")
def test_standalone_archive_exit_codes_and_private_messages(site):
    root, ref = site
    target = "macos-arm64" if platform.system() == "Darwin" else "ubuntu-amd64"
    ref["scope"] = "standard/" + target
    archive = root.parent / "tool.pyz"
    tables = ref.pop("roots")
    with ZipFile(archive, "x") as z:
        z.write(tool.__file__, "__main__.py")
        z.writestr(ref["scope"] + ".json", json.dumps(ref))
        z.writestr("standard.json", json.dumps(tables[SRC]))
        z.writestr(ref["scope"] + "-py.json", json.dumps(tables[PY]))
        z.writestr(target + ".json", json.dumps(tables[WEB]))

    def run(out, expected, edition="standard"):
        result = subprocess.run([sys.executable, "-ISB", archive, "--edition", edition,
                                 "--root", root, "--output", root.parent / out],
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == expected, result.stderr
        assert "private-id" not in result.stdout + result.stderr and not result.stderr.startswith("Traceback")

    run("clean", 0)
    put(root / PY / "private-id", b"private-id")
    run("changed", 1)
    run("changed", 2)
    run("unavailable", 2, edition="google")
    assert not (root.parent / "unavailable").exists()
