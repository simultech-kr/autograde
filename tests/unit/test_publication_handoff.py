"""Tiny media exercise release selection, fail-closed verification and no-replace publication."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts import build_publication_handoff as pub


@pytest.fixture
def case(tmp_path, monkeypatch):
    media = tmp_path.resolve()
    for name in ("Autograde-Portal-Review-" + pub.RELEASE, "Autograde-Ubuntu-Check-" + pub.shared.VERSION):
        (media / name).mkdir()
    (media / pub.KIT).write_bytes(b"tools")
    profile = replace(pub.resolve(pub.RELEASE), operations=sha256(b"tools").hexdigest(),
                      installer=sha256(b"installer").hexdigest(),
                      archives={k: sha256(k.encode()).hexdigest() for k in pub.EDITIONS})
    monkeypatch.setattr(pub, "resolve", lambda release: profile)
    monkeypatch.setattr(pub.installer, "build", lambda *, release: b"installer")
    monkeypatch.setattr(pub.installer, "runtime", lambda root, cpu: cpu.encode())
    monkeypatch.setattr(pub.ops, "reviewed", lambda root, *, release: {k: k.encode() for k in pub.EDITIONS})
    for key in pub.installer.PINS:
        monkeypatch.setitem(pub.installer.PINS, key, sha256(key.encode()).hexdigest())
    catalog = media / pub.CATALOG
    sums = pub.shared._files(pub.manifest(media))["SHA256SUMS"]
    profile = replace(profile, verification=sha256(sums).hexdigest())
    pub.catalog(media, catalog)
    return media, catalog, media / "out"


@pytest.mark.parametrize("edition", pub.EDITIONS)
@pytest.mark.parametrize("cpu", pub.ARCHES)
def test_guide_installer_and_replay_exactly_match_one_target(case, edition, cpu):
    media, catalog, folder = case
    raw = (catalog / "delivery.json").read_bytes()
    assert pub.catalog(media, catalog, check=True) == sha256(raw).hexdigest()
    assert json.loads(raw)["production_approved"] is False
    row = pub.pack(*case, edition, cpu)
    assert row == pub.pack(*case, edition, cpu, check=True)
    assert row in json.loads(raw)["artifacts"] and row["release"] == pub.RELEASE
    path = folder / row["name"]
    assert list(folder.iterdir()) == [path] and row["sha256"] == sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as source:
        assert source.namelist() == ["START.html", f"Autograde-Portal-{edition}.zip", pub.installer.NAME,
                                     f"Autograde-Runtime-{cpu}.zip", pub.KIT, "SHA256SUMS"]
        assert source.read("SHA256SUMS") == pub.shared._sums(
            {k: sha256(source.read(k)).hexdigest() for k in source.namelist()[:-1]})
        assert all(item.external_attr >> 16 == 0o100600 for item in source.infolist())
        assert pub.shared.VERSION.encode() not in source.read("START.html")
    with pytest.raises(ValueError):
        pub.pack(*case, edition, cpu)
    path.write_bytes(b"z" * row["size"])
    with pytest.raises(ValueError):
        pub.pack(*case, edition, cpu, check=True)


@pytest.mark.parametrize("entry", pub.shared.VERIFY_FILES + ("extra",))
def test_reject_every_changed_verifier_or_unrelated_file(case, entry):
    (_, catalog, folder) = case
    (catalog / entry).write_bytes(b"other")
    with pytest.raises(ValueError):
        pub.pack(*case, "google", "amd64")
    assert not folder.exists()


@pytest.mark.parametrize("source", ("runtime", "server", "kit", "installer"))
def test_reject_changed_inputs_before_publication(case, source, monkeypatch):
    media, _, folder = case
    if source == "kit":
        (media / pub.KIT).write_bytes(b"changed")
    elif source == "runtime":
        monkeypatch.setattr(pub.installer, "runtime", lambda *args: b"changed")
    elif source == "server":
        monkeypatch.setattr(pub.ops, "reviewed", lambda root, *, release: {"standard": b"changed"})
    else:
        monkeypatch.setattr(pub.installer, "build", lambda *, release: b"changed")
    with pytest.raises(ValueError):
        pub.pack(*case, "standard", "amd64")
    assert not folder.exists()


@pytest.mark.parametrize("choice", [("../invalid", "amd64"), ("standard", "x86"), ("google", "../arm64")])
def test_unknown_names(case, choice):
    with pytest.raises(ValueError):
        pub.assemble(case[0], *choice, BytesIO())


def test_cannot_write_to_inputs_or_alias(case):
    media, catalog, _ = case
    alias = media / "alias"
    alias.symlink_to(media, target_is_directory=True)
    for root in (catalog, alias, media / ("Autograde-Portal-Review-" + pub.RELEASE),
                 media / ("Autograde-Ubuntu-Check-" + pub.shared.VERSION)):
        with pytest.raises(ValueError):
            pub.pack(media, catalog, root / "bad", "google", "amd64")
        assert not (root / "bad").exists()


@pytest.mark.parametrize("race", ("catalog", "target", "extra", "partial"))
def test_replacement_during_assembly_never_publishes(case, monkeypatch, race):
    media, catalog, folder = case
    assemble = pub.assemble

    def interfere(*args, **kwargs):
        row = assemble(*args, **kwargs)
        if race == "catalog":
            (catalog / "delivery.json").write_bytes(b"changed")
        elif race == "target":
            folder.mkdir()
        elif race == "extra":
            (next(media.glob(".ag-receive-*/review")) / "extra").write_bytes(b"changed")
        else:
            args[-1].truncate(1)
        return row

    monkeypatch.setattr(pub, "assemble", interfere)
    with pytest.raises((OSError, ValueError)):
        pub.pack(*case, "google", "amd64")
    assert not list(media.glob(".ag-receive-*"))
    assert (folder.is_dir() and not list(folder.iterdir())) if race == "target" else not folder.exists()


@pytest.mark.parametrize("variant", ("correct", "fingerprint", "namespace", "manifest"))
def test_signed_issue_checks_external_authority_and_strips_comments(case, variant):
    if not Path("/usr/bin/ssh-keygen").exists():
        pytest.skip("requires OpenSSH")
    media, catalog, folder = case
    raw = (catalog / "delivery.json").read_bytes()

    def keygen(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], input=data, capture_output=True, check=True,
                              env={"LC_ALL": "C"}, timeout=10).stdout

    with TemporaryDirectory() as tmp:
        key = Path(tmp).resolve() / "ephemeral"
        keygen("-q", "-t", "ed25519", "-C", "local-only", "-N", "", "-f", key)
        public = key.with_suffix(".pub")
        fingerprint = keygen("-l", "-f", public).decode().split()[1]
        namespace = pub.shared.signatures.PRACTICE if variant == "namespace" else pub.shared.signatures.EVALUATION
        proof = media / "proof"
        proof.write_bytes(keygen("-Y", "sign", "-n", namespace, "-f", key,
                                  data=raw + b"\n" if variant == "manifest" else raw))
        args = dict(signature=proof, public_key=public,
                    fingerprint="SHA256:" + "A" * 43 if variant == "fingerprint" else fingerprint)
        if variant != "correct":
            with pytest.raises(ValueError):
                pub.issue(*case, "standard", "arm64", **args)
            assert not folder.exists()
            return
        row = pub.issue(*case, "standard", "arm64", **args)
        assert {p.name for p in folder.iterdir()} == {"delivery.json.sig", "publisher.pub", row["name"]}
        assert b"local-only" not in (folder / "publisher.pub").read_bytes()
        assert pub.trust.verify(raw, folder / "delivery.json.sig", folder / "publisher.pub", fingerprint,
                                folder / row["name"], "institution") == row


def test_pack_only_assembles_one_runtime_and_check_does_not_rebuild(case, monkeypatch):
    calls = []

    def load(source, arch):
        calls.append(arch)
        return arch.encode()

    monkeypatch.setattr(pub.installer, "runtime", load)
    pub.pack(*case, "standard", "arm64")
    pub.pack(*case, "standard", "arm64", check=True)
    assert calls == ["arm64"]
    (case[-1] / "other").write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        pub.pack(*case, "standard", "arm64", check=True)


def test_review_pin_required_even_when_verifiers_regenerated(case):
    media, folder, output = case
    raw = (folder / "delivery.json").read_bytes().replace(b'"size": ', b'"size": 1')
    for name, payload in pub.shared._files(raw).items():
        (folder / name).write_bytes(payload)
    with pytest.raises(ValueError):
        pub.pack(*case, "google", "amd64")
    assert not output.exists()


@pytest.mark.parametrize("bad", (b"[]", b"{}/", b'{"artifacts":null}'))
def test_invalid_json_stops_before_rendering_catalog(case, bad):
    (case[1] / "delivery.json").write_bytes(bad)
    with pytest.raises(ValueError):
        pub.pack(*case, "standard", "amd64")
    assert not case[2].exists()
