"""Offline receipt. Keep the existing .55 server list valid and refuse cross-use."""

import json
import os
import re
import subprocess
import sys
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import build_classroom55_receipt as builder
from scripts.classroom55.receipt import cli

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets/classroom55"


@pytest.mark.parametrize("group", ["server", "classroom"])
def test_list_matches_every_reviewed_server_or_combined_zip(group):
    reviewed = json.loads((ASSETS / "components.json").read_bytes())
    catalogs = builder.manifests()
    raw = catalogs[group]
    other = "server" if group == "classroom" else "classroom"
    entries = {r["name"]: r["sha256"] for r in json.loads(raw)["artifacts"]}
    assert len(entries) == (6 if group == "classroom" else 7)
    for name, info in reviewed["packages"].items():
        if group == "server":
            name = name.replace("Classroom", "Server")
        key = "zip_sha256" if group == "classroom" else "source_server_sha256"
        assert entries[name] == info[key]
        assert cli.select(raw, group, name)["sha256"] == info[key]
        with pytest.raises(ValueError):
            cli.select(catalogs[other], group, name)
        with pytest.raises(ValueError):
            cli.select(raw, group, name.replace(group.title(), other.title()))
    if group == "server":
        assert raw == builder.prior.manifest(55)
        assert entries[cli.UPDATE] == builder.catalog.expected(55)[cli.UPDATE]
    else:
        with pytest.raises(ValueError):
            cli.select(raw, group, cli.UPDATE)
    with pytest.raises(ValueError):
        cli.select(raw + b" ", group, min(entries))


@pytest.mark.parametrize(
    "choice",
    [
        ("server", "standard", "ubuntu-x64"),
        ("classroom", "plain", "ubuntu-amd64"),
        ("update", "standard", "ubuntu-amd64"),
        ("update", "google", None),
        ("install", "google", "macos-arm64"),
        ("classroom", None, None),
    ],
)
def test_never_guesses_release_or_edition(choice):
    with pytest.raises(ValueError):
        cli.choose(*choice)


@pytest.fixture(scope="module")
def catalogs():
    return builder.manifests()


def test_only_html_and_terminal_embed_the_same_two_lists(catalogs):
    page = builder.screen(catalogs)
    assert page == builder.screen(catalogs)
    assert b"__SSH_VERIFY__" not in page and b"expectedBlob" in page
    for tag in (b"style", b"script"):
        (body,) = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", page, re.DOTALL)
        assert page.count(b"'sha256-" + b64encode(sha256(body).digest()) + b"'") == 1
    assert b"connect-src 'none'" in page or b"default-src 'none'" in page
    program = builder.terminal(catalogs)
    assert program == builder.terminal(catalogs)
    with ZipFile(BytesIO(program)) as z:
        assert not any(k.endswith((".sig", ".pub", "pem")) for k in z.namelist())
        for raw in catalogs.values():
            assert page.count(b64encode(raw)) == 1
            assert z.read("__main__.py").count(b64encode(raw)) == 1


@pytest.mark.parametrize(
    "extra",
    [
        [],
        ["--install", "google", "ubuntu-arm64"],
        ["--update", "--update"],
        ["--classroom", "standard", "ubuntu-amd64", "--update"],
        ["--server", "google", "macos-arm64", "--classroom", "google", "macos-arm64"],
        ["--update", "--fingerprint", "duplicate"],
        ["--update", "--output", "new"],
    ],
)
def test_no_ambiguous_cli_choices(catalogs, tmp_path, extra):
    program = tmp_path / "receive.pyz"
    program.write_bytes(builder.terminal(catalogs))
    proc = subprocess.run(
        [
            sys.executable,
            "-ISB",
            str(program),
            "--check",
            "--received",
            "bad",
            "--fingerprint",
            "not-a-fingerprint",
            *extra,
        ],
        cwd=tmp_path,
        capture_output=True,
        check=False,
    )
    assert proc.returncode != 0 and b"Traceback" not in proc.stderr and not proc.stdout
    assert list(tmp_path.iterdir()) == [program]


def test_valid_target_missing_files_leaves_no_copy(catalogs, tmp_path):
    root = tmp_path.resolve()
    received = root / "received"
    received.mkdir()
    dest = root / "verified"
    args = [
        "--received",
        str(received),
        "--output",
        str(dest),
        "--update",
        "--fingerprint",
        "invalid",
    ]
    assert cli.main(catalogs, args) == 1
    assert not dest.exists() and list(root.iterdir()) == [received]


@pytest.mark.parametrize(
    "folder",
    [
        "Autograde-Classroom",
        "Autograde-Server",
        "Autograde-Intake",
        "Autograde-Portal-Update",
    ],
)
def test_publish_never_overlays_sources(tmp_path, folder):
    root = tmp_path.resolve()
    src = root / f"{folder}-{cli.VERSION}"
    src.mkdir()
    with pytest.raises(ValueError, match="폴더 밖"):
        builder.prepare(root, src / "tool")
    assert not list(src.iterdir())


def test_compare_catches_damaged_independent_tool_or_extra_file(tmp_path):
    root = tmp_path.resolve()
    index = {"manifests/example.json": b"contents"}
    (root / "manifests").mkdir()
    path = root / "manifests/example.json"
    path.write_bytes(b"contents")
    builder.compare(root, index)
    path.write_bytes(b"altered!")
    with pytest.raises(ValueError):
        builder.compare(root, index)
    path.write_bytes(b"contents")
    (root / "extra").touch()
    with pytest.raises(ValueError):
        builder.compare(root, index)


@pytest.mark.skipif(
    not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"), reason="needs reviewed .55 media"
)
def test_receipt_kit_round_trip_exactly_matches_unpacked_tool(tmp_path):
    root = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    out = tmp_path.resolve() / "검사 도구"
    initial = builder.prepare(root, out)
    assert builder.prepare(root, out, check=True) == {**initial, "checked": True}
    assert (
        initial["artifacts"] == 13
        and not initial["signed"]
        and not initial["production_approved"]
    )
    with ZipFile(out / builder.TOOL) as z:
        assert set(z.namelist()) == set(initial["files"]) - {builder.TOOL}
        for name in z.namelist():
            assert z.read(name) == (out / name).read_bytes()
            assert sha256(z.read(name)).hexdigest() == initial["files"][name]
        for name, pin in builder.prior.operator_files(55).items():
            assert sha256(z.read(name)).hexdigest() == pin
    assert not list(tmp_path.glob(".ag-receive-*"))
