"""Check the history release and its predecessor together, without publishing or installing."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("POSIX supplier review", allow_module_level=True)

from scripts import export_portal_components as previous, export_portal_notices as earlier
from scripts import history_components as current
from scripts.portal_update import operations_history_release, readiness_release

base, notices, ref = current.base, current.notices, current.ref
OLD = "e0d6c0c18db4"
NEW = "3405e7cc80d5"
PROFILES = {edition + "-" + target for edition in ("standard", "google")
            for target in ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")}


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(path or current.ROOT.parent / "output").resolve()
    if not path and not (root / current.source.intake.PORTAL).is_dir():
        pytest.skip("Provide the reviewed installers and offline source kits.")
    return root


def test_private_bindings_keep_both_releases_independent():
    for module, handout, release, version in ((previous, earlier, readiness_release, OLD),
                                              (base, notices, operations_history_release, NEW)):
        assert handout.base is module
        assert module.VERSION == module.source.intake.RELEASE == version
        assert module.FOLDER == "Autograde-Components-" + version
        assert handout.NAME == "Autograde-Notice-Review-" + version + ".html"
        assert module.ref is module.disclosure.ref is module.dependency_sources.current
        assert module.disclosure.dependency_sources is module.dependency_sources
        assert module.ref.release is release
        assert not any(module.FLAGS.values())
    assert earlier.REVIEWED != notices.REVIEWED == current.SUMS


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_reparse_installer_inventory_and_reject_a_mixed_pair(media, edition):
    def archive(module):
        intake = module.source.intake
        return (media / intake.PORTAL / intake.server(edition)).read_bytes()

    old, new = archive(previous), archive(base)
    first = previous.ref.inventory(old, edition)
    second = ref.inventory(new, edition)
    assert first.keys() == second.keys()
    assert {k for k in first if first[k] != second[k]} == {
        "release", "source_commit", "zip_sha256", "server_sha256", "manifest_sha256", "wheel"}
    assert {k for k in first["wheel"] if first["wheel"][k] != second["wheel"][k]} == {"sha256"}
    assert second["source_commit"] == ref.release.COMMITS[2]
    for module, wrong in ((previous.ref, new), (ref, old), (ref, new[:-1])):
        with pytest.raises(ValueError):
            module.inventory(wrong, edition)


@pytest.mark.parametrize("name", ["source/inputs.json", "portal/release.json", "portal/Autograde-Portal-standard.zip"])
def test_source_pin_failure_precedes_package_collection(media, monkeypatch, name):
    read = current._read
    changed = media / current.source.intake.PORTAL.parent / name
    monkeypatch.setattr(current, "_read", lambda path, limit: read(path, limit) + (b" " if path == changed else b""))
    monkeypatch.setattr(current, "_review", lambda *_: pytest.fail("collected from an unverified source"))
    with pytest.raises(ValueError, match=current.ERROR):
        base.review(media)


@pytest.mark.parametrize("path", ["source/web/package-lock.json", "source/web/package.json",
                                  "source/uv.lock", "source/release/server-requirements.txt",
                                  "source/src/autograde/operations_history.py"])
def test_each_installer_entry_must_match_manifest(media, monkeypatch, path):
    read = ref.verified_server

    def changed(*args):
        files = read(*args)
        files[path] += b" "
        return files

    monkeypatch.setattr(ref, "verified_server", changed)
    with pytest.raises(ValueError, match=current.ERROR):
        current._inputs(media)


@pytest.mark.parametrize("existing", [base.FOLDER, notices.NAME])
def test_creation_does_not_start_if_either_output_exists(monkeypatch, existing):
    monkeypatch.setattr(current.os.path, "lexists", lambda path: path.name == existing)
    monkeypatch.setattr(base, "export", lambda *_args, **_kwargs: pytest.fail("unexpected export"))
    with pytest.raises(ValueError, match=base.LOCATION):
        current.run(Path("/media"), check=False)


def test_check_is_read_only_and_checks_both_outputs(monkeypatch):
    paths = []

    def observe(root, path, *, check):
        assert check is True and path.parent == root
        paths.append(path.name)
        return dict(release=NEW, sums_sha256=current.SUMS, reviewed_inputs_sha256=current.SUMS)

    monkeypatch.setattr(base, "export", observe)
    monkeypatch.setattr(notices, "export", observe)
    current.run(Path("/media"), check=True)
    assert paths == [base.FOLDER, notices.NAME]


@pytest.fixture(scope="module")
def artifacts(media):
    if not (media / base.FOLDER).is_dir() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply the published component and handout files.")
    folder = media / base.FOLDER
    raw = (folder / "inventory.json").read_bytes()
    page = (media / notices.NAME).read_bytes()
    assert sha256(raw).hexdigest() == current.INVENTORY
    assert sha256(page).hexdigest() == current.NOTICE
    data = json.JSONDecoder().raw_decode(page.decode().split("  const data = ", 1)[1])[0]
    return folder, json.loads(raw), data


def test_component_inventory_changes_only_release_bound_fields(media, artifacts):
    folder, inv, page = artifacts
    prior = media / previous.FOLDER
    source = (prior / "inventory.json").read_bytes()
    assert sha256(source).hexdigest() == "b4f2019be3bb0c7efe4b8bfdf6340829b60ebf0e3acd0578a10dd400bbe261d2"
    old = json.loads(source)
    assert old.keys() == inv.keys()
    assert {k for k in old if inv[k] != old[k]} == {"profiles", "wheel", "release"}
    assert {k for k in old["wheel"] if inv["wheel"][k] != old["wheel"][k]} == {"sha256"}
    assert inv["release"] == page["release"] == NEW and all(inv[k] is False for k in base.FLAGS)
    assert old["profiles"].keys() == inv["profiles"].keys() == page["profiles"].keys() == PROFILES
    assert len(inv["packages"]) == 98
    for key, row in inv["profiles"].items():
        before = old["profiles"][key]
        assert row.keys() == before.keys()
        assert {k for k in row if row[k] != before[k]} == {"source_commit", "installer_sha256", "bom_sha256"}
    assert sha256((folder / "SHA256SUMS").read_bytes()).hexdigest() == current.SUMS
    pins = {n["sha256"] for p in inv["packages"].values() for n in p["notices"]}
    pins.update(n["text_sha256"] for n in inv["lab"]["notices"])
    pins.add(inv["vendor"]["files_sha256"]["LICENSE"])
    assert len(pins) == inv["original_texts"] == 179
    for pin in pins:
        path = "notices/" + pin + ".txt"
        raw = (folder / path).read_bytes()
        assert sha256(raw).hexdigest() == pin and raw == (prior / path).read_bytes()


@pytest.mark.parametrize("key", sorted(PROFILES))
def test_new_profile_downloads_match_its_installer_and_sources(artifacts, key):
    folder, inv, data = artifacts
    page, row = data["profiles"][key], inv["profiles"][key]
    docs = data["docs"]

    def download(name):
        return "\n".join(docs["lines"][i] for i in docs["files"][name]).encode()

    edition, target = key.split("-", 1)
    assert page["title"] == base.EDITION[edition] + " · " + base.disclosure.TARGETS[target]
    assert page["installer"] == row["installer_sha256"] == ref.release.INSTALLERS[edition, 2]
    assert page["python"] == row["python"] == (12 if edition == "standard" else 20)
    assert page["npm"] == row["npm"] == 68
    assert len(page["review"]) == 5
    assert [p["name"] for p in page["review"] if not p["sources"]] == ["client-only"]
    assert len(docs["files"]) == 21
    for issue in page["review"]:
        for source in issue["sources"]:
            pin = source["sha256"]
            assert sha256(download(pin + ".txt")).hexdigest() == pin
    text = download(key + ".txt")
    bom = download(key + ".cdx.json")
    assert sha256(text).hexdigest() == page["report_sha256"]
    assert sha256(bom).hexdigest() == page["bom_sha256"] == row["bom_sha256"]
    assert bom == (folder / row["bom"]).read_bytes()
    assert ref.release.COMMITS[2].encode() in text and OLD.encode() not in text + bom
    assert all(row[k].encode() in text for k in ("installer_sha256", "bom_sha256", "bundle_sha256"))
    cdx = json.loads(bom)
    top = cdx["metadata"]["component"]
    assert top["version"] == NEW and top["hashes"] == [{"alg": "SHA-256", "content": page["installer"]}]
    assert cdx["specVersion"] == "1.6" and cdx["compositions"][0]["aggregate"] == "incomplete"


@pytest.mark.parametrize("orphan", [False, True])
def test_resume_requires_a_component_directory(tmp_path, monkeypatch, orphan):
    root = tmp_path.resolve()
    if orphan:
        (root / notices.NAME).write_bytes(b"retained")
    monkeypatch.setattr(base, "export", lambda *a, **kw: pytest.fail("unexpected write"))
    with pytest.raises(ValueError, match="구성 명세"):
        current.run(root, check=False, resume=True)
    assert not (root / base.FOLDER).exists()


def test_resume_only_restores_the_missing_page_and_refuses_to_rewrite_it(media, artifacts, tmp_path, monkeypatch):
    # Use the verified inventory in an isolated directory. Keep the real publication,
    # byte comparison, notice document generation and pre-existing page checks.
    import shutil
    folder, inv, _ = artifacts
    root = tmp_path.resolve()
    local = root / base.FOLDER
    shutil.copytree(folder, local)
    payload = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    monkeypatch.setattr(base, "review", lambda path: (payload, inv))
    collect = notices.supplemental_sources.collect
    monkeypatch.setattr(notices.supplemental_sources, "collect", lambda path, data: collect(media, data))
    item = local / "inventory.json"
    page = root / notices.NAME
    item.write_bytes(b"partial")
    with pytest.raises(ValueError):
        current.run(root, check=False, resume=True)
    assert not page.exists() and item.read_bytes() == b"partial"
    item.write_bytes(payload["inventory.json"])
    stamp = item.stat().st_mtime_ns
    result = current.run(root, check=False, resume=True)
    assert page.read_bytes() == (media / notices.NAME).read_bytes()
    initial = (page.stat().st_ino, page.stat().st_mtime_ns)
    assert result == current.run(root, check=False, resume=True)
    assert initial == (page.stat().st_ino, page.stat().st_mtime_ns)
    page.write_bytes(b"older")
    with pytest.raises(ValueError):
        current.run(root, check=False, resume=True)
    assert page.read_bytes() == b"older" and item.stat().st_mtime_ns == stamp
