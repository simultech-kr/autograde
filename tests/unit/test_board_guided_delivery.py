"""Check release separation without creating any classroom ZIPs, credentials or services."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_guided_delivery as kit
from scripts.ubuntu_release import BOARD, COURSE, DEFAULT, resolve


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu delivery tooling")


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def media():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("The reviewed portal and independent Ubuntu catalogs are required")
    return Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)


@pytest.fixture(scope="module")
def board(media):
    files, tools = kit._reviewed(media, release=BOARD)
    assert digest(files["SHA256SUMS"]) == kit.BOARD_CATALOG_PIN
    with ZipFile(BytesIO(tools)) as archive:
        assert len(archive.namelist()) == 7
        entries = {name: archive.read(name) for name in archive.namelist()}
    return files, tools, entries


def run(*args):
    return subprocess.run([sys.executable, "-ISB", *args], capture_output=True, timeout=20)


@pytest.mark.parametrize("invalid", [None, DEFAULT, "latest", BOARD.upper(), BOARD[:8], "../" + BOARD])
def test_only_explicit_guided_releases_are_accepted(tmp_path, invalid):
    with pytest.raises(ValueError):
        kit.identity(release=invalid)
    with pytest.raises(ValueError):
        kit.preflight(tmp_path, release=invalid)
    with pytest.raises(ValueError):
        kit.assistant.build(tmp_path, release=invalid)
    assert not list(tmp_path.iterdir())


def test_ambiguous_selection_cannot_write(tmp_path):
    target = tmp_path / "task"
    cli = kit.ROOT / "scripts/build_guided_delivery.py"
    result = run(cli, "catalog", "--media", tmp_path, "--catalog", target,
                 "--release", COURSE, "--release", BOARD)
    assert result.returncode == 2 and not target.exists()


def test_legacy_receiver_is_reproducible_and_default(media):
    files, tools = kit._reviewed(media)
    assert digest(files["SHA256SUMS"]) == kit.CATALOG_PIN
    assert digest(files["Receive.pyz"]) == "2b940ab715e5d2a4f557e4f55596544602f64dda84f220bfd510d625c5a3ac37"
    assert digest(tools) == "2bb3da2d2feb97f9dc3cc94a95030fc7750286ff8f952bf287487dc3f83a7ef2"
    assert BOARD.encode() not in files["Receive.pyz"]
    assert BOARD.encode() not in tools


def test_receiver_tool_signatures_and_zip_selection(media, board):
    files, tools, entries = board
    profile = resolve(BOARD)
    raw = files["delivery.json"]
    source = json.loads((media / profile.catalog / "delivery.json").read_bytes())
    rows = json.loads(raw)["artifacts"]
    assert rows[:-1] == source["artifacts"]
    assert len(rows) == 5 and {row["release"] for row in rows} == {BOARD}
    assert rows[-1]["name"] == "Autograde-Tools-" + BOARD + ".zip" and rows[-1]["sha256"] == digest(tools)
    assert COURSE.encode() not in files["Receive.pyz"] + files["RECEIVE.html"] + tools
    page = files["RECEIVE.html"]
    assert all(r["name"].encode() in page for r in rows)
    assert digest(files["Receive.pyz"]).encode() in page and digest(raw).encode() in page
    with ZipFile(BytesIO(files["Receive.pyz"])) as archive:
        assert archive.read("operations_identity.py") == entries["Autograde-Installation-Info.py"]
        assert archive.read("guided_receive.py").count(BOARD.encode()) == 1
    checks = {"__name__": "preflight"}
    exec(compile(entries["ubuntu_course_preflight.py"], "host-check", "exec"), checks)
    assert checks["RELEASE"] == BOARD
    assert checks["KITS"] == {tuple(row["name"][:-4].split("-")[-2:]): (row["size"], row["sha256"])
                              for row in rows[:-1]}
    assert {name: digest(entries[name]) for name in kit.client.ADDONS} == kit.BOARD_PINS


@pytest.mark.parametrize("choice", sorted(kit.client.PROFILES))
def test_guide_uses_current_manifest_and_correct_runtime(choice, board):
    _, _, entries = board
    ed, cpu = kit.client.PROFILES[choice]
    profile = resolve(BOARD)
    page = entries[f"START-{choice}.html"].decode()
    assert profile.manifests[ed][:16] in page and BOARD in page and COURSE not in page
    assert "서버 운영 화면에 판 이름이 표시되지 않을 수 있습니다." in page
    pins = dict(re.findall(r"<dt>([^<]+)</dt><dd>([0-9a-f]{64})</dd>", page))
    assert pins == {
        "Autograde-Install.pyz": profile.installer,
        f"Autograde-Ubuntu-Operations-{BOARD}.zip": profile.operations,
        f"Autograde-Runtime-{cpu}.zip": kit.installer.PINS[cpu],
        f"Autograde-Portal-{ed}.zip": profile.archives[ed],
        **kit.BOARD_PINS,
    }
    assert ('data-step="check-google"' in page) == (ed == "google")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_installation_record_tool_rejects_previous_release(tmp_path, media, board, edition):
    _, _, entries = board
    tool = tmp_path / "Autograde-Installation-Info.py"
    tool.write_bytes(entries[tool.name])
    root = tmp_path.resolve() / "synthetic"
    (root / "data").mkdir(parents=True, mode=0o700)
    (root / "source").mkdir(mode=0o700)
    for release in (BOARD, COURSE):
        profile = resolve(release)
        zip_bytes = kit.assistant.portal.reviewed(media, release=release)[edition]
        server = kit.assistant.portal.verified_server(BytesIO(zip_bytes), edition, profile.servers[edition])
        inventory = server["source/.autograde-source-manifest.json"]
        (root / "source/.autograde-source-manifest.json").write_bytes(inventory)
        pin = profile.manifests[edition][:16]
        (root / "installation.json").write_text(json.dumps(dict(
            status="installed", source_manifest=json.loads(inventory), release_id="test-" + pin)))
        result = run(tool, "--directory", root, "--json")
        assert not result.stderr and str(root).encode() not in result.stdout
        if release == BOARD:
            assert result.returncode == 0
            assert json.loads(result.stdout) == dict(state="matched", fingerprint=pin, edition=edition, release=BOARD)
        else:
            assert result.returncode == 1
            assert json.loads(result.stdout) == dict(state="unavailable", fingerprint=None, edition=None, release=None)


def test_unsigned_or_mixed_order_never_assembles(tmp_path, media, board, monkeypatch):
    root = tmp_path.resolve()
    bad = root / "bad"
    bad.write_bytes(b"invalid")
    monkeypatch.setattr(kit.classroom, "assemble", lambda *a, **k: pytest.fail("unexpected ZIP generation"))
    for release in (COURSE, BOARD):
        folder = root / release
        folder.mkdir()
        source = board[0] if release == BOARD else kit._reviewed(media)[0]
        for name, data in source.items():
            (folder / name).write_bytes(data)
        with pytest.raises(ValueError):
            kit.issue(media, folder, root / "new", "standard", "amd64", bad, bad, "invalid", release=BOARD)
        assert not (root / "new").exists()
        assert not list(root.glob(".ag-receive-*"))


def test_changed_legacy_template_cannot_generate_board_tool(monkeypatch):
    read = kit._read

    def changed(path, limit):
        return read(path, limit) + b"\n"

    monkeypatch.setattr(kit, "_read", changed)
    with pytest.raises(ValueError):
        kit.identity(release=BOARD)
