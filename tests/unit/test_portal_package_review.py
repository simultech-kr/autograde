"""Offline checks of the legacy and mixed profiles using miniature server records."""
from base64 import b64encode
from hashlib import sha256, sha512
import json
import os
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_portal_package_review as review
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
PLATFORMS = ("mac", "linux-x64", "linux-arm64")


@pytest.mark.parametrize("platform", PLATFORMS)
def test_catalog_uses_matching_release_and_native_package_names(platform):
    catalog = review._catalog(platform)
    mac = review.origins._sources()
    variant = "darwin-arm64" if platform == "mac" else platform
    swc = variant + ("-gnu" if platform != "mac" else "")
    npm = "https://registry.npmjs.org/"
    att = npm + "-/npm/v1/attestations/"
    native = {
        "swc-manifest": f"https://raw.githubusercontent.com/vercel/next.js/{review.origins.NEXT}/crates/next-napi-bindings/npm/{swc}/package.json",
        "swc.json": npm + f"@next%2fswc-{swc}/16.4.6",
        "swc.att": att + f"@next%2fswc-{swc}@16.4.6",
        "vips.json": npm + f"@img%2fsharp-libvips-{variant}/1.3.4",
        "vips.att": att + f"@img%2fsharp-libvips-{variant}@1.3.4",
    }
    assert len(catalog) == 24 and catalog.keys() == mac.keys()
    assert {key: catalog[key]["url"] for key in native} == native
    assert all(catalog[key] == mac[key] for key in mac.keys() - native.keys())
    assert review._names(platform)["swc"] == "@next/swc-" + swc
    assert review._names(platform)["vips"] == "@img/sharp-libvips-" + variant
    for key in native:
        assert len({review._catalog(host)[key]["sha256"] for host in PLATFORMS}) == 3
    assert review._catalog("mac") == mac


def test_unknown_platform_is_never_treated_as_mac_or_linux():
    for lookup in (review._catalog, review._names):
        with pytest.raises(ValueError):
            lookup("other")


def _report(platform):
    names = review._names(platform)
    web = [dict(group="웹 포털", path="node_modules/" + name, name=name, notices=[] if k != "next" else ["LICENSE"],
                supplements=[], origins={}) for k, name in names.items()]
    web.extend(dict(group="웹 포털", path=f"node_modules/example-{i}", name=f"example-{i}", notices=["LICENSE"], origins={})
               for i in range(60))
    return dict(host=review.TARGETS[platform][1], release="R10.35", evaluation_only=True,
                components=[*web, {"group": "학생 실습실"}], **review.FLAGS)


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("change", ["missing", "duplicate", "nested", "mismatch", "gap", "other-platform"])
def test_require_distinct_top_level_components_with_reported_names(platform, change):
    data = _report(platform)
    rows = review._rows(data, platform)
    web = data["components"]
    if change == "missing":
        web.pop(0)
    elif change == "duplicate":
        web[-2] = web[-3].copy()
    elif change == "nested":
        rows["sx"]["path"] = "node_modules/parent/node_modules/saxes"
    elif change == "mismatch":
        rows["sx"]["name"], rows["env"]["name"] = rows["env"]["name"], rows["sx"]["name"]
    elif change == "gap":
        rows["client"]["notices"] = ["LICENSE"]
    else:
        platform = "linux-x64" if platform == "mac" else "mac"
    with pytest.raises(ValueError):
        review._rows(data, platform)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_archive_has_to_match_the_pin_before_parsing(tmp_path, monkeypatch, platform):
    release = review.TARGETS[platform][0]
    profile = review.delivery.RELEASES[release]
    name = profile["institution"][0]
    path = tmp_path.resolve() / name
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr(path.stem + "/review.json", json.dumps(_report(platform)))
    with pytest.raises(ValueError, match="SHA-256"):
        review._original(path, platform)
    raw = path.read_bytes()
    monkeypatch.setitem(profile, "institution", (name, len(raw), sha256(raw).hexdigest()))
    assert review._original(path, platform)[0]["name"] == name
    path.write_bytes(raw[:-1] + b"!")
    with pytest.raises(ValueError, match="SHA-256"):
        review._original(path, platform)


@pytest.mark.parametrize("field,value", [
    ("host", "macOS-arm64"), ("release", "R10.34"), ("evaluation_only", False),
    ("production_approved", True), ("license_review_complete", True), ("publisher_signed", True),
])
def test_even_a_pinned_envelope_requires_a_matching_evaluation_report(tmp_path, monkeypatch, field, value):
    host = "linux-x64"
    profile = review.delivery.RELEASES[review.TARGETS[host][0]]
    path = tmp_path.resolve() / profile["institution"][0]
    data = _report(host)
    data[field] = value
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr(path.stem + "/review.json", json.dumps(data))
    raw = path.read_bytes()
    monkeypatch.setitem(profile, "institution", (path.name, len(raw), sha256(raw).hexdigest()))
    with pytest.raises(ValueError, match="버전과 범위"):
        review._original(path, host)


@pytest.mark.parametrize("fault", ["source", "unreviewed", "duplicate", "missing", "other-cpu", "commit", "schema"])
def test_evidence_rejects_unreviewed_bytes_and_inconsistent_attestations(tmp_path, monkeypatch, fault):
    folder = tmp_path.resolve()
    raw = {key + ".att": key.encode() for key in review.SIGNED}
    raw["swc-manifest"] = b"source"
    catalog = {key: {"sha256": sha256(value).hexdigest()} for key, value in raw.items()}
    monkeypatch.setattr(review, "_catalog", lambda platform: catalog)
    for name, data in raw.items():
        (folder / name).write_bytes(data)
    entries = [dict(key=k, attestation_sha256=catalog[k + ".att"]["sha256"], commit=review.origins.COMMITS[k])
               for k in sorted(review.SIGNED)]
    record = dict(schema="autograde.portal-origins.v1", verified=entries)

    def save():
        body = review._encode(record)
        monkeypatch.setitem(review.VERIFIED, "linux-x64", sha256(body).hexdigest())
        (folder / "result.json").write_bytes(body)

    save()
    assert review._evidence(folder, "linux-x64")[1] == raw
    if fault == "source":
        (folder / "swc-manifest").write_bytes(b"tamper")
    elif fault == "unreviewed":
        (folder / "result.json").write_bytes(review._encode(record) + b" ")
    else:
        if fault == "duplicate":
            entries[0] = entries[1]
        elif fault == "missing":
            entries.pop()
        elif fault == "other-cpu":
            next(e for e in entries if e["key"] == "swc")["attestation_sha256"] = review.NATIVE["linux-arm64"]["swc.att"]
        elif fault == "commit":
            entries[0]["commit"] = "0" * 40
        else:
            record["schema"] = "unknown"
        save()
    with pytest.raises(ValueError):
        review._evidence(folder, "linux-x64")


@pytest.mark.parametrize("fault", ["different-vips", "different-mac", "unexpected-linux", "valid-linux"])
def test_comparison_rechecks_supplements_and_preexisting_origin_notes(tmp_path, monkeypatch, fault):
    host = "mac" if fault == "different-mac" else "linux-x64"
    rows = review._rows(_report(host), host)
    for row in rows.values():
        row.update(version="1", license="MIT", integrity="synthetic", dev=False, optional=False,
                   sha256="b" * 64, manifest_sha256="c" * 64)
    package = {"README.md": b"readme", "versions.json": b"versions"}
    extra = {"package/" + k: v for k, v in package.items()}
    if fault == "different-vips":
        extra["package/README.md"] = b"other"
    previous = {"notices/origins/check-env.txt": b"stale"} if fault in {"unexpected-linux", "different-mac"} else {}
    catalog = review._catalog(host)
    sources = {k: k.encode() for k in catalog}
    signed = {k: {"workflow": "example", "commit": review.origins.COMMITS[k]} for k in review.SIGNED}
    monkeypatch.setattr(review, "_original", lambda *args: ({}, rows, extra, previous))
    monkeypatch.setattr(review, "_evidence", lambda *args: (catalog, sources, signed, b"verified"))
    monkeypatch.setattr(review.origins, "_registry", lambda key, *args: package if key == "vips" else {})
    monkeypatch.setattr(review.origins, "_check_packages", lambda *args: None)
    if fault == "valid-linux":
        result, files = review._compare(tmp_path, host, tmp_path)
        assert len(result["items"]) == 5
        assert all(not item["direct_notice"] for item in result["items"])
        assert all(link["path"] in files for item in result["items"] for link in item["links"])
        assert files["notices/package/README.md.txt"] == b"readme"
    else:
        with pytest.raises(ValueError, match="libvips" if fault == "different-vips" else "기존 고지"):
            review._compare(tmp_path, host, tmp_path)


def test_release_requires_all_three_archives_and_never_replaces_existing_output(tmp_path):
    output = tmp_path / (review.NAME + ".zip")
    with pytest.raises(ValueError):
        review.build(tmp_path, {"mac": tmp_path}, output)
    assert not output.exists()
    output.write_bytes(b"earlier")
    with pytest.raises(ValueError):
        review.build(tmp_path, dict.fromkeys(PLATFORMS, tmp_path), output)
    assert output.read_bytes() == b"earlier"


@pytest.mark.parametrize("change", ["none", "metadata", "evidence", "extra", "missing", "release"])
@pytest.mark.parametrize("release", ["R10.38", "R10.39", "R10.40", "R10.41"])
def test_mac_requires_all_web_evidence_before_reusing_the_catalog(tmp_path, monkeypatch, change, release):
    profile = review.delivery.RELEASES[release]
    path = tmp_path.resolve() / profile["institution"][0]
    data = _report("mac")
    data["release"] = release
    entry = "notices/npm/0001/0001.txt"
    # Include a component outside the five special cases, to detect regressions
    # that would be invisible if only the five selected rows were compared.
    data["components"][-2].update(origins={entry: "package/LICENSE"}, notices=[entry])
    snapshot = dict(components=data["components"][:-1], files={entry: sha256(b"notice").hexdigest()})
    pin = sha256(review._encode(snapshot)).hexdigest()
    monkeypatch.setattr(review, "MAC_WEB_PIN", pin)
    if change == "metadata":
        data["components"][-2]["version"] = "1.0.1"
    if change == "release":
        data["release"] = "R10.38" if release == "R10.39" else "R10.35"
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr(path.stem + "/review.json", json.dumps(data))
        if change != "missing":
            archive.writestr(path.stem + "/" + entry, b"edited" if change == "evidence" else b"notice")
        if change == "extra":
            archive.writestr(path.stem + "/notices/origins/extra", b"extra")
    raw = path.read_bytes()
    monkeypatch.setitem(profile, "institution", (path.name, len(raw), sha256(raw).hexdigest()))
    with pytest.raises(ValueError, match="SHA-256"):
        review._original(path, "mac")
    with pytest.raises(ValueError, match="SHA-256"):
        review._original(path, "mac", "R10.38" if release == "R10.39" else "R10.39")
    if change == "none":
        meta, *_ = review._original(path, "mac", release)
        assert meta["release"] == release and meta["label"].endswith(release)
        assert meta["web_snapshot"] == dict(reference_release="R10.35", components=66, files=1, sha256=pin)
    else:
        with pytest.raises(ValueError, match="버전과 범위|고지"):
            review._original(path, "mac", release)


@pytest.mark.parametrize("host", ["linux-arm64", "linux-x64"])
@pytest.mark.parametrize("release", ["R10.38", "R10.39", "R10.40", "R10.41"])
def test_mixed_review_keeps_ubuntu_release_and_does_not_reuse_mac_snapshot(tmp_path, monkeypatch, host, release):
    profile = review.delivery.RELEASES[review.TARGETS[host][0]]
    path = tmp_path.resolve() / profile["institution"][0]
    with zipfile.ZipFile(path, "x") as archive:
        archive.writestr(path.stem + "/review.json", json.dumps(_report(host)))
    raw = path.read_bytes()
    monkeypatch.setitem(profile, "institution", (path.name, len(raw), sha256(raw).hexdigest()))
    meta, *_ = review._original(path, host, release)
    assert meta["release"] == "R10.35" and meta["label"].endswith("R10.35")
    assert "web_snapshot" not in meta
    assert "release" not in review._original(path, host)[0]


@pytest.mark.parametrize("mac,options,name", [
    (None, {}, review.NAME),
    ("R10.38", {"faculty_studio": True}, review.STUDIO_NAME),
    ("R10.39", {"semester_check": True}, review.SEMESTER_NAME),
    ("R10.40", {"receipt_recovery": True}, review.RECOVERY_NAME),
    ("R10.41", {"resume_practice": True}, review.RESUME_NAME),
])
def test_release_mode_controls_filename_schema_and_receipt(tmp_path, monkeypatch, mac, options, name):
    mixed = mac is not None
    sources = dict.fromkeys(PLATFORMS, tmp_path)
    for other in {review.NAME, *review._MIXED.values()} - {name}:
        with pytest.raises(ValueError, match="검토 ZIP"):
            review.build(tmp_path, sources, tmp_path / (other + ".zip"), **options)

    def comparison(path, host, cache, mode):
        assert mode == mac
        return {"release": mac if host == "mac" else "R10.35"} if mixed else {}, {}

    monkeypatch.setattr(review, "_compare", comparison)
    output = tmp_path.resolve() / (name + ".zip")
    review.build(tmp_path, sources, output, **options)
    with zipfile.ZipFile(output) as archive:
        data = json.loads(archive.read(name + "/review.json"))
        html = archive.read(name + "/START.html").decode()
    assert ("release:t.release" in html) == mixed
    assert ("release:report.release" in html) != mixed
    assert (f"Mac {mac} · Ubuntu R10.35" in html) == mixed
    assert (f"Mac {mac} 또는 Ubuntu R10.35" in html) == mixed
    assert data["schema"] == "autograde.portal-package-review." + ("v2" if mixed else "v1")
    assert ("release" not in data) == mixed
    assert set(data["targets"]) == set(PLATFORMS)
    assert all(data[flag] is False for flag in review.FLAGS)
    with pytest.raises(ValueError):
        review.build(tmp_path, sources, output, **options)


def test_review_must_select_a_single_known_mac_release_and_both_reviewed_ubuntu_builds(tmp_path):
    with pytest.raises(ValueError, match="한 가지만"):
        review.build(tmp_path, {}, tmp_path / (review.STUDIO_NAME + ".zip"), faculty_studio=True, semester_check=True)
    with pytest.raises(ValueError, match="한 가지만"):
        review.build(tmp_path, {}, tmp_path / (review.RESUME_NAME + ".zip"), receipt_recovery=True, resume_practice=True)
    for host in PLATFORMS:
        table = {name: {"release": "R10.39" if name == "mac" else "R10.35"} for name in PLATFORMS}
        table[host]["release"] = "R10.37"
        with pytest.raises(ValueError, match="Mac과 Ubuntu"):
            review._render(dict(schema="autograde.portal-package-review.v2", targets=table))


def test_collector_reuses_only_intact_npm_archives(tmp_path, monkeypatch):
    raw = b"synthetic test package"
    url = "https://registry.npmjs.org/@vendor/native/-/native-1.0.0.tgz"
    dist = {"tarball": url, "integrity": "sha512-" + b64encode(sha512(raw).digest()).decode()}
    package = dict(name="@vendor/native", version="1.0.0", dist=dist)
    calls = []

    def fetch(argv, *, check, stdout):
        assert check and argv[-1] == url and argv[:5] == ["curl", "-q", "--proto", "=https", "--silent"]
        stdout.write(raw)
        calls.append(argv)

    monkeypatch.setattr(review.subprocess, "run", fetch)
    review._fetch_tarball(tmp_path, package)
    review._fetch_tarball(tmp_path, package)
    [cached] = [f for f in tmp_path.rglob("*") if f.is_file()]
    cached.write_bytes(raw[:-1] + b"X")
    with pytest.raises(ValueError, match="SHA-512"):
        review._fetch_tarball(tmp_path, package)
    assert len(calls) == 1


@pytest.mark.parametrize("field,value", [
    ("tarball", "https://other.invalid/a/-/a-1.tgz"),
    ("tarball", "http://registry.npmjs.org/a/-/a-1.tgz"),
    ("integrity", "sha512-YQ=="),
    ("integrity", "sha1-foo"),
])
def test_collector_rejects_bad_sources_without_fetching(tmp_path, monkeypatch, field, value):
    dist = dict(tarball="https://registry.npmjs.org/a/-/a-1.tgz",
                integrity="sha512-" + b64encode(sha512(b"bytes").digest()).decode())
    dist[field] = value
    monkeypatch.setattr(review.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected network"))
    with pytest.raises(ValueError):
        review._fetch_tarball(tmp_path, dict(name="a", version="1", dist=dist))
    assert not list(tmp_path.iterdir())


def test_embedded_review_data_cannot_terminate_the_script_or_add_extra_requests():
    html = review._render({"name": "</script><script>alert(1)</script>"}).decode()
    assert html.count("<script>") == html.count("</script>") == 1
    assert "connect-src 'none'" in html and "unsafe-eval" not in html
    for tag in ("script", "style"):
        source = html.split("<" + tag + ">")[1].split("</" + tag + ">")[0]
        assert tag + "-src " + review._hash_source(source) in html
