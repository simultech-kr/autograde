"""Local, synthetic evidence only. Do not depend on an operator kit or a network."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile
import zlib

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The offline publication helpers require POSIX.", allow_module_level=True)

from scripts import build_supplier_review as tool
from scripts.school_review import packet, review

TARGETS = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
EDITIONS = ("standard", "google")
COMMIT = "d" * 40
PIN = "c" * 64


def pin(name):
    return sha256(name.encode()).hexdigest()


def test_paths_follow_nested_before_hoisted_and_stop_cycles():
    locked = {
        "": {"dependencies": {"next": "*", "x": "*"}, "devDependencies": {"dev": "*"}},
        "node_modules/x": {"dependencies": {"next": "*"}},
        "node_modules/dev": {"dependencies": {"saxes": "*"}},
        "node_modules/saxes": {},
        "node_modules/next": {"optionalDependencies": {"@scope/compiler": "*", "missing": "*"}},
        "node_modules/next/node_modules/@scope/compiler": {
            "dependencies": {"x": "*", "y": "*"}, "devDependencies": {"unreachable": "*"}},
        "node_modules/next/node_modules/x": {}, "node_modules/next/node_modules/y": {},
        "node_modules/next/node_modules/@scope/compiler/node_modules/y": {},
        "node_modules/@scope/compiler": {}, "node_modules/unreachable": {},
    }
    paths = review._paths(locked)
    assert paths["node_modules/saxes"] == ["dev", "saxes"]
    assert paths["node_modules/x"] == ["x"]
    assert paths["node_modules/next/node_modules/x"] == ["next", "@scope/compiler", "x"]
    assert paths["node_modules/next/node_modules/@scope/compiler/node_modules/y"] == ["next", "@scope/compiler", "y"]
    assert not {"node_modules/@scope/compiler", "node_modules/unreachable",
                "node_modules/next/node_modules/y", "node_modules/missing"} & paths.keys()


@pytest.mark.parametrize("change", ["ok", "missing", "extra", "different", "license", "pin", "dev", "duplicate"])
def test_saxes_checks_whole_archive_and_all_profiles(tmp_path, monkeypatch, change):
    manifest = dict(name="saxes", version="6.0.0", license="ISC" if change != "license" else "MIT",
                    repository="https://github.com/lddubeau/saxes.git")
    names = ["saxes.js", "saxes.js.map", "saxes.d.ts", "README.md", "package.json"]
    if change == "missing":
        names.remove("package.json")
    if change in ("extra", "duplicate"):
        names.append("README.md" if change == "duplicate" else "LICENSE")
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name in names:
            data = json.dumps(manifest).encode() if name == "package.json" else b"original"
            member = tarfile.TarInfo("package/" + name)
            member.size = len(data)
            tar.addfile(member, BytesIO(data))
    raw = out.getvalue()
    row = dict(dev=change != "dev", sha256=PIN if change == "pin" else review.digest(raw), version="6.0.0")
    inv = dict(profiles={i: dict(number=i, missing_direct_notice=[row["sha256"]]) for i in range(6)})

    def read(_, profile, item):
        return raw + (b" " if change == "different" and profile["number"] == 5 else b"")

    monkeypatch.setattr(review.deadlines_match.vips_inventory, "_tarball", read)
    if change != "ok":
        with pytest.raises(ValueError):
            review._saxes(tmp_path, inv, row)
    else:
        record = review._saxes(tmp_path, inv, row)
        assert record["members"]["package/README.md"] == pin("original")
        assert record["archive_sha256"] == row["sha256"] and record["developer_dependency"]


@pytest.fixture
def trial():
    texts = {}
    def notice(name):
        data = ("고지 " + name + "\r\n</script>\r\n").encode()
        key = review.digest(data)
        texts[key] = data
        return key

    def group(**kwargs):
        return dict(release=review.school.VERSION, **kwargs, **review.FLAGS)

    library = dict(sources=[dict(notices=[dict(sha256=notice("native"))])])
    components = [dict(name=f"component-{i}", version="1") for i in range(29)]
    packages, profiles, compiler, images, sources = {}, {}, {}, {}, {}
    for target in TARGETS:
        gaps = {}
        for kind in review.KINDS:
            name = kind + ("-" + target if kind in ("swc", "images") else "")
            key = gaps[kind] = pin(name)
            packages[key] = dict(name=name, version="1", sha256=key, direct_notice_found=False, family=kind,
                                 references=[dict(url="https://example.invalid/source", sha256=notice("common"))])
        for edition in EDITIONS:
            profiles[f"{edition}-{target}"] = dict(edition=edition, target=target, gaps=gaps.copy())
        compiler[target] = dict(name="swc-" + target, archive_sha256=gaps["swc"], binary_sha256=pin(target),
                                editions=list(EDITIONS), git_files=["item"], ids=["crate"])
        sources[target] = dict(package="images-" + target, sha256=gaps["images"], native_sha256=pin("bin-" + target))
        images[target] = dict(**sources[target], components=[dict(c) for c in components], totals={})
    copies = [dict(id=f"copy-{i}", package="markers" if not i else "next", archive_path=f"path-{i}",
                   package_version="1", scope_sha256=pin(str(i)), release_notice_confirmed=False,
                   package_sha256=pin("markers" if not i else "next")) for i in range(3)]
    candidate = dict(source_commit=COMMIT, candidate_sha256=PIN, production_approved=False,
                     editions={e:{} for e in EDITIONS}, offline_inputs_unchanged=True, school_delivery_verified=False)
    swc = group(targets=compiler, counts={},
                git=dict(name="repo", version="1", url="https://example.invalid/git", commit=COMMIT,
                         files={"item":"id"}, notices={"LICENSE": notice("repo")}),
                crates={"crate": dict(status="unresolved", name="component", version="1", notices={},
                                      url="https://example.invalid/missing", sha256=pin("crate"))})
    report = group(schema="autograde.supplier-evidence.v1", inventory_sha256=review.school.INVENTORY,
                   packages=packages, profiles=profiles, candidate=candidate, swc=swc,
                   markers=group(profiles=sorted(profiles), copies=copies, question="범위 확인"),
                   images=group(targets=images), saxes=dict(archive_sha256=pin("saxes")),
                   env=group(libraries=[library], exact_rebuild=True, sha256=pin("env")),
                   vips=group(targets=sources, libraries=[dict(**c, **library) for c in components]))
    return report, texts


@pytest.mark.parametrize("case", ["edition", "target", "mixed", "approval", "delivery", "inputs", "component",
                                  "library", "compiler", "env", "saxes", "git", "rust", "unrelated", "missing",
                                  "text", "scope", "notice", "signed", "source"])
def test_validate_requires_every_join(trial, case):
    r, texts = trial
    review.validate(r, texts)
    profile = r["profiles"]["standard-macos-arm64"]
    mac = r["images"]["targets"][TARGETS[0]]
    swc = r["swc"]["targets"][TARGETS[0]]
    if case == "edition":
        profile["edition"] = "google"
    elif case == "target":
        r["vips"]["targets"].pop(TARGETS[2])
    elif case == "mixed":
        profile["gaps"]["images"] = pin("images-" + TARGETS[2])
    elif case == "approval":
        r["vips"]["production_approved"] = True
    elif case == "delivery":
        r["candidate"]["school_delivery_verified"] = True
    elif case == "inputs":
        r["candidate"]["offline_inputs_unchanged"] = False
    elif case == "component":
        mac["components"][5]["name"] = mac["components"][0]["name"]
    elif case == "library":
        mac["native_sha256"] = PIN
    elif case == "compiler":
        swc["editions"] = ["standard"]
    elif case == "env":
        r["env"]["exact_rebuild"] = False
    elif case == "saxes":
        r["saxes"]["archive_sha256"] = pin("env")
    elif case == "git":
        swc["git_files"] = ["elsewhere"]
    elif case == "rust":
        swc["ids"].append("unreferenced")
    elif case == "unrelated":
        texts[pin("other")] = b"other"
    elif case == "missing":
        texts.popitem()
    elif case == "text":
        texts[next(iter(texts))] += b" "
    elif case == "scope":
        r["markers"]["copies"][1]["scope_sha256"] = pin("0")
    elif case == "notice":
        r["packages"][pin("markers")]["direct_notice_found"] = True
    elif case == "signed":
        r["document_signed"] = True
    elif case == "source":
        r["swc"]["release"] = "other"
    with pytest.raises(ValueError):
        review.validate(r, texts)


@pytest.mark.parametrize("case", ["schema", "inventory", "candidate", "package", "upstream", "approvals"])
def test_wrong_origin_is_not_a_direct_notice(trial, case):
    r, texts = trial
    if case == "schema":
        r["schema"] += ".different"
    elif case == "inventory":
        r["inventory_sha256"] = PIN
    elif case == "candidate":
        r["candidate"]["production_approved"] = True
    elif case == "package":
        r["images"]["targets"][TARGETS[-1]]["package"] = "different"
    elif case == "upstream":
        r["vips"]["targets"][TARGETS[0]]["package"] = "different"
    elif case == "approvals":
        r["approvals_transferred"] = True
    with pytest.raises(ValueError):
        packet.archive(r, texts)


def test_reader_archive_csp_and_exact_texts(trial):
    report, texts = trial
    page, stats = packet.render(*trial)
    assert page == packet.render(*trial)[0]
    assert "고지 common".encode() not in page
    for ext in ("js", "css"):
        content = (packet.HERE / f"review.{ext}").read_text().strip().encode()
        assert content in page
        assert b"'sha256-" + b64encode(sha256(content).digest()) + b"'" in page
    record = json.loads(page.split(b'id="data">', 1)[1].split(b"</script>", 1)[0])
    raw = b64decode(record["packet"], validate=True)
    assert review.digest(page) == stats["sha256"]
    assert review.digest(raw) == record["sha256"] == stats["zip_sha256"]
    assert all(stats[k] is False for k in review.FLAGS)
    with ZipFile(BytesIO(raw)) as z:
        assert set(z.namelist()) == record["entries"].keys() == (
            {"README.txt", "evidence.json", "SHA256SUMS"} |
            {f"texts/{k}.txt" for k in texts} | {f"requests/{k}.txt" for k in review.KINDS})
        assert json.loads(z.read("evidence.json")) == report
        for key, data in texts.items():
            assert z.read(f"texts/{key}.txt") == data
        for path, (start, size, length, checksum) in record["entries"].items():
            data = zlib.decompress(raw[start:start + size], -15)
            assert data == z.read(path) and len(data) == length and review.digest(data) == checksum
        assert z.read("SHA256SUMS") == "".join(
            f"{review.digest(z.read(path))}  {path}\n" for path in sorted(z.namelist())
            if path != "SHA256SUMS").encode()
        markers = z.read("requests/markers.txt").decode()
        assert all(item["scope_sha256"] in markers for item in report["markers"]["copies"])
        compiler = z.read("requests/swc.txt").decode()
        assert "https://example.invalid/missing" in compiler and COMMIT in compiler
        for target in TARGETS:
            assert pin(target) in compiler and pin("bin-" + target) in z.read("requests/images.txt").decode()


@pytest.mark.parametrize("slot", ["data", "js", "css", "js_hash", "css_hash"])
@pytest.mark.parametrize("count", [0, 2])
def test_all_reader_placeholders_are_required_exactly_once(trial, tmp_path, monkeypatch, slot, count):
    name = "{{" + slot + "}}"
    html = (packet.HERE / "review.html").read_text()
    (tmp_path / "review.html").write_text(html.replace(name, name * count))
    monkeypatch.setattr(packet, "HERE", tmp_path.resolve())
    with pytest.raises(ValueError, match="공급사"):
        packet.render(*trial)


@pytest.fixture
def publication(trial, tmp_path, monkeypatch):
    media = tmp_path.resolve() / "media"
    media.mkdir()
    candidate = media / "candidate"
    (candidate / "portal").mkdir(parents=True)
    (candidate / "portal/release.json").write_text(json.dumps({"source_commit": COMMIT}))
    verified = []

    def verify(path, pin):
        assert path == candidate and pin == PIN
        verified.append(path)

    monkeypatch.setattr(review.continuity.candidate, "verify", verify)
    monkeypatch.setattr(review, "collect", lambda *_: trial)
    expected = media / f"Autograde-Supplier-{review.school.VERSION}-{COMMIT[:12]}.html"
    return media, candidate, expected, verified


def test_create_check_no_mutation_and_stale_reader(publication):
    media, folder, expected, verified = publication
    result = tool.run(media, folder, PIN, check=False)
    stat = expected.stat()
    assert result["reader"] == expected.name and result["file_match"]
    assert result["network_used"] is False and result["messages_sent"] == 0
    assert result == tool.run(media, folder, PIN, check=True)
    assert len(verified) == 4
    assert expected.stat().st_ino == stat.st_ino and expected.stat().st_mtime_ns == stat.st_mtime_ns
    with pytest.raises(ValueError, match="--check"):
        tool.run(media, folder, PIN, check=False)
    expected.write_bytes(b"old review")
    with pytest.raises(ValueError):
        tool.run(media, folder, PIN, check=True)
    assert expected.read_bytes() == b"old review"


@pytest.mark.parametrize("case", ["nested", "candidate", "alias", "wrong", "relative", "absent"])
def test_destination_avoids_writing_into_any_kit(publication, case):
    media, folder, expected, _ = publication
    school = media / "school"
    school.mkdir()
    alias = media.parent / "redirect"
    alias.symlink_to(media, target_is_directory=True)
    bad = {"nested": school / expected.name, "candidate": folder / expected.name,
           "alias": alias / expected.name, "wrong": media / "other.html", "relative": Path(expected.name),
           "absent": media.parent / "missing" / expected.name}
    with pytest.raises(ValueError):
        tool.run(media, folder, PIN, check=False, output=bad[case])
    assert not expected.exists()
    outside = media.parent / expected.name
    assert tool.destination(media, folder, COMMIT, outside) == outside


def test_target_created_during_publication_survives(publication, monkeypatch):
    media, folder, expected, _ = publication
    publish = tool.receive._publish

    def before(stage, path):
        path.write_bytes(b"other")
        publish(stage, path)

    monkeypatch.setattr(tool.receive, "_publish", before)
    with pytest.raises(FileExistsError):
        tool.run(media, folder, PIN, check=False)
    assert expected.read_bytes() == b"other"
    assert not list(media.glob(".supplier-*"))


@pytest.mark.parametrize("case", ["missing", "changed", "approval"])
def test_no_output_on_unverified_pair(publication, trial, case, monkeypatch):
    media, folder, expected, verified = publication
    if case == "missing":
        with pytest.raises((ValueError, FileNotFoundError)):
            tool.run(media, folder, PIN, check=True)
    else:
        if case == "changed":
            trial[0]["candidate"]["source_commit"] = "f" * 40
        else:
            def recheck(path, _):
                if verified:
                    raise ValueError("candidate changed")
                verified.append(path)
            monkeypatch.setattr(review.continuity.candidate, "verify", recheck)
        with pytest.raises(ValueError):
            tool.run(media, folder, PIN, check=False)
    assert not expected.exists()


@pytest.mark.parametrize("change", ["ok", "unreachable", "integrity", "version", "duplicate", "omitted",
                                     "dependency", "unrelated", "wrong-path", "different-origin"])
def test_gap_paths_are_bound_to_the_read_lock(tmp_path, monkeypatch, change):
    names = ("client-only", "@next/swc-darwin-arm64", "@img/sharp-libvips-darwin-arm64", "@next/env", "saxes")
    entries = {pin(name): dict(name=name, integrity="sri-" + name, version="1", path="node_modules/" + name,
                               declared="sample", dev=name == "saxes", member=name + ".tgz") for name in names}
    locked = {
        "": dict(dependencies={"next":"1"}, devDependencies={"runner":"1"}),
        "node_modules/next": dict(optionalDependencies=dict.fromkeys(names[:-1], "1")),
        "node_modules/runner": dict(dependencies={"saxes":"1"}),
    }
    for pkg in entries.values():
        locked[pkg["path"]] = dict(version="1", integrity=pkg["integrity"], resolved="https://example.invalid")
    profiles = {ed:dict(edition=ed, target=TARGETS[0], bundle_sha256=pin(ed), installer_sha256=pin(ed),
                        bom_sha256=pin(ed), python=1, npm=5, missing_direct_notice=list(entries),
                        dependencies=list(entries)) for ed in EDITIONS}
    inventory = dict(profiles=profiles, packages=entries)
    refs = {key:dict(sources=[]) for key in entries}
    monkeypatch.setattr(review.school, "_pinned", lambda *_: {})
    monkeypatch.setattr(review.supplemental_sources, "collect", lambda *_: (refs, {}))

    def read(root, meta, edition):
        if edition == "google" and change == "different-origin":
            locked["node_modules/saxes"]["resolved"] += "/new"
        return {review.continuity.LOCK:json.dumps({"packages":locked})}

    monkeypatch.setattr(review.continuity, "read_edition", read)
    if change == "ok":
        checked, packages, texts = review.gaps(tmp_path, inventory)
        assert set(checked["google"]["gaps"]) == set(review.KINDS)
        assert packages[pin("saxes")]["path"] == ["runner", "saxes"]
        assert packages[pin("@next/env")]["path"] == ["next", "@next/env"]
        assert not texts
        return
    if change == "unreachable":
        locked["node_modules/runner"]["dependencies"].clear()
    elif change in ("integrity", "version"):
        locked["node_modules/saxes"][change] += "x"
    elif change == "duplicate":
        profiles["google"]["missing_direct_notice"].append(pin("saxes"))
    elif change == "omitted":
        profiles["google"]["missing_direct_notice"].pop()
    elif change == "dependency":
        profiles["google"]["dependencies"].pop()
    elif change == "unrelated":
        refs[PIN] = {"sources":[]}
    elif change == "wrong-path":
        entries[pin("saxes")]["path"] = "node_modules/@next/env"
        entries[pin("saxes")]["integrity"] = locked["node_modules/@next/env"]["integrity"]
    with pytest.raises((ValueError, KeyError)):
        review.gaps(tmp_path, inventory)
