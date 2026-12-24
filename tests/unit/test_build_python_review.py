"""Distribution review is a reproducible evidence set and never an approval."""
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import stat
import zipfile

import pytest


@pytest.fixture
def review(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_python_review
    return build_python_review


def zip_with_manifest(tmp_path, filename="demo.txt", manifest=None, mode=stat.S_IFREG):
    source = tmp_path / "input.zip"
    with zipfile.ZipFile(source, "w") as z:
        entry = zipfile.ZipInfo("kit/" + filename)
        entry.external_attr = (mode | 0o600) << 16
        z.writestr(entry, b"payload")
        if manifest is None:
            manifest = sha256(b"payload").hexdigest() + "  " + filename + "\n"
        z.writestr("kit/SHA256SUMS", manifest)
    return source, sha256(source.read_bytes()).hexdigest()


def test_authenticate_before_zip_parsing(review, tmp_path):
    src, pin = zip_with_manifest(tmp_path)
    with review._verified_zip(src, pin, "kit/") as z:
        assert z.read("kit/demo.txt") == b"payload"
    src.write_bytes(b"not the original bytes")
    with pytest.raises(ValueError, match="SHA-256"):
        review._verified_zip(src, pin, "kit/")


@pytest.mark.parametrize("options", [
    dict(filename="../data"), dict(filename="ali\\as"), dict(filename="nested/name"),
    dict(filename="CON.txt"), dict(manifest=""), dict(mode=stat.S_IFLNK),
])
def test_even_pinned_inputs_need_a_full_manifest_and_regular_files(review, tmp_path, options):
    src, pin = zip_with_manifest(tmp_path, **options)
    with pytest.raises(ValueError):
        review._verified_zip(src, pin, "kit/")


@pytest.mark.parametrize("unsafe", ["../private.txt", "notices/a.js", "/item.txt", "AUX.json",
                                    "notices/other.html", "notices/CON.txt", "p\\q.txt", "a.txt/b.txt"])
def test_output_name_guards(review, tmp_path, unsafe):
    output = tmp_path / "new.zip"
    with pytest.raises(ValueError):
        review._publish(output, {"a.txt": b"x", unsafe: b"y"})
    assert not output.exists()


def test_output_digest_reproducible_and_no_replacement(review, tmp_path):
    one, two = tmp_path / "first.zip", tmp_path / "second.zip"
    files = {"index.html": b"abc", "review.json": b"{}", "notices/a.txt": b"123"}
    pin = review._publish(one, files)
    assert pin == sha256(one.read_bytes()).hexdigest()
    assert review._publish(two, dict(reversed(list(files.items())))) == pin
    with pytest.raises(FileExistsError):
        review._publish(one, {"index.html": b"different"})
    assert sha256(one.read_bytes()).hexdigest() == pin
    with zipfile.ZipFile(one) as z:
        assert z.testzip() is None
        assert z.read(review.TOP + "/SHA256SUMS").decode().splitlines() == [
            sha256(files[k]).hexdigest() + "  " + k for k in sorted(files)
        ]


def test_kit_mismatch_never_publishes(review, tmp_path):
    src, _ = zip_with_manifest(tmp_path)
    output = tmp_path / "new.zip"
    with pytest.raises(ValueError):
        review.build(src, src, tmp_path, output)
    assert not output.exists()


def _kit(path, files, prefix=""):
    manifest = "".join(sha256(value).hexdigest() + "  " + name + "\n"
                       for name, value in sorted(files.items()))
    with zipfile.ZipFile(path, "x") as z:
        for name, contents in files.items():
            z.writestr(prefix + name, contents)
        z.writestr(prefix + "SHA256SUMS", manifest)
    return sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("release", ["R8.9", "R9.0", "R9.5"])
def test_release_binds_both_kits_inner_payloads_and_report(review, tmp_path, monkeypatch, release):
    presenter, institution, pins = review.RELEASES[release]
    teacher = tmp_path / presenter
    school = tmp_path / institution
    offline = io.BytesIO()
    with zipfile.ZipFile(offline, "w") as z:
        z.writestr("fixture", b"test")
    monkeypatch.setitem(pins, presenter, _kit(teacher, {"Autograde-Python-Offline-macOS-arm64.zip": offline.getvalue()},
                                               "Autograde-Python-0.5.34/"))
    school_files = {name: (release + name).encode() for name in review.EVALUATION_FILES[release]}
    monkeypatch.setitem(pins, institution, _kit(school, school_files))
    output = tmp_path / "review.zip"
    kwargs = {} if release == "R8.9" else {"release": release, "pip_notices": tmp_path / "pip.zip"}
    if release == "R9.5":
        with pytest.raises(ValueError, match="--ubuntu"):
            review.build(teacher, school, tmp_path, output, **kwargs)
        kwargs.update(mac_rebuild=tmp_path / "rebuilt", ubuntu=tmp_path / "ubuntu.zip",
                      ide_catalog=tmp_path / "ide.zip")
    with pytest.raises(ValueError, match="--pip-notices"):
        review.build(teacher, school, tmp_path, output, release=release,
                     pip_notices=tmp_path / "pip.zip" if release == "R8.9" else None)
    with pytest.raises(ValueError, match="점검 도구"):
        review.build(teacher, school, tmp_path, output, **kwargs)
    assert not output.exists()

    # A signed-off outer ZIP and a valid SHA256SUMS are insufficient if a
    # single tool, e.g. the classroom launcher, comes from another release.
    for name, value in school_files.items():
        if name != "Autograde-Classroom.pyz":
            monkeypatch.setitem(review.EVALUATION_FILES[release], name, sha256(value).hexdigest())
    with pytest.raises(ValueError, match="점검 도구"):
        review.build(teacher, school, tmp_path, output, **kwargs)
    monkeypatch.setitem(review.EVALUATION_FILES[release], "Autograde-Classroom.pyz",
                        sha256(school_files["Autograde-Classroom.pyz"]).hexdigest())
    original, files = sample()
    monkeypatch.setattr(review, "inspect_wheels", lambda *_: (original["wheels"], {}))
    monkeypatch.setattr(review, "inspect_server", lambda *_: original["server"])
    def ides(path, version, selected, *, mac_rebuild):
        assert path == tmp_path and version == "0.5.34"
        assert selected == (review.R95_IDE_PINS if release == "R9.5" else review.IDE_PINS)
        assert mac_rebuild == kwargs.get("mac_rebuild")
        return original["ide"], files

    def signature(path, selected):
        assert path == kwargs.get("mac_rebuild", tmp_path)
        assert selected == (review.R95_IDE_PINS if release == "R9.5" else review.IDE_PINS)
        return original["mac"]

    def sources(catalog, ubuntu, ide, notices):
        assert release == "R9.5"
        assert catalog == kwargs["ide_catalog"] and ubuntu == kwargs["ubuntu"]
        assert ide is original["ide"] and notices is files
        record = dict(path="sources.zip", sha256="b" * 64, ubuntu_path="ubuntu.zip", ubuntu_sha256="c" * 64,
                      counts={"macos-native": {"own": 0}}, text_files=0, unique_texts=0,
                      catalog="notices/ide-sources/catalog.json", report="notices/ide-sources/report.json",
                      builtin="notices/ide-sources/builtin.json")
        return record, {record["catalog"]: b'{"platforms": {}}', record["report"]: b"{}", record["builtin"]: b"{}"}

    monkeypatch.setattr(review, "inspect_ides", ides)
    monkeypatch.setattr(review, "mac_signature", signature)
    monkeypatch.setattr(review, "inspect_sources", sources)
    seen = []
    def graders(*args, release):
        seen.append(release)
        return original["graders"], {}

    def pip_review(path, graders, runtime):
        assert release != "R8.9" and path == tmp_path / "pip.zip" and graders is original["graders"]
        record = dict(path="test.zip", sha256="a" * 64, review_path="notices/pip-source/review.json",
                      vendor_count=1, notice_count=1, shipped_in_grader=False)
        return record, {record["review_path"]: b'{"vendors": []}'}

    monkeypatch.setattr(review, "inspect_graders", graders)
    monkeypatch.setattr(review, "inspect_pip", pip_review)
    result = review.build(teacher, school, tmp_path, output, **kwargs)
    assert seen == [release] and result["release"] == release
    with zipfile.ZipFile(output) as package:
        prefix = "Autograde-Python-Review-" + release + "/"
        assert all(name.startswith(prefix) for name in package.namelist())
        report = json.loads(package.read(prefix + "review.json"))
        assert report["kits"] == pins and report["release"] == release
        assert not report["production_approved"] and not report["license_review_complete"]
        html = package.read(prefix + "index.html").decode()
        assert release in html and presenter in html and institution in html
        assert ("pip_source" in report["graders"]) == (release != "R8.9")
        assert ("pip 소스 대조표" in html) == (release != "R8.9")
        assert ("sources" in report["ide"]) == (release == "R9.5")
        assert ("IDE 추가 고지 색인" in html) == (release == "R9.5")


def test_unpinned_or_unknown_releases_fail_before_reading_inputs(review, tmp_path, monkeypatch):
    output = tmp_path / "review.zip"
    monkeypatch.setitem(review.RELEASES["R9.0"][2], review.R90_INSTITUTION, "")
    for release in ("R9.0", "R9.1"):
        with pytest.raises(ValueError, match="버전"):
            review.build(tmp_path, tmp_path, tmp_path, output, release=release)
        assert not output.exists()


def test_nonmac_has_no_signing_evidence(review, monkeypatch, tmp_path):
    monkeypatch.setattr(review.sys, "platform", "linux")
    assert review.mac_signature(tmp_path) == {
        "deep_strict": None, "signature": "not_checked", "notarization_checked": False,
    }


def test_mac_checks_private_copy_and_does_not_ignore_failures(review, monkeypatch, tmp_path):
    def fail(path, pin, temp, version):
        assert temp.is_dir() and path == tmp_path / review.MAC and pin == review.IDE_PINS[review.MAC]
        assert version == review.VERSION
        raise ValueError("invalid signature")
    monkeypatch.setattr(review.sys, "platform", "darwin")
    monkeypatch.setattr(review.runpy, "run_path", lambda path: {"unpack": fail})
    with pytest.raises(ValueError, match="invalid signature"):
        review.mac_signature(tmp_path)


def sample():
    meta, evidence = {}, {}
    search = {"components": []}
    index = {"vsix": {}}
    for os_name in ("macos-native", "linux-native"):
        meta[os_name] = {"sbom_path": f"notices/ides/{os_name}.json", "without_notice_paths": 0}
        evidence[meta[os_name]["sbom_path"]] = b"{}"
        index[os_name] = {}
    ide = dict(platforms=meta, unique_notices=0, extension="0.0.1", index_path="notices/ides/index.json",
               priority_path="notices/ides/priority.txt", review_path="notices/ides/ide.json", artifacts=[])
    evidence[ide["review_path"]] = json.dumps({"platforms": dict.fromkeys(meta, search)}).encode()
    evidence[ide["index_path"]] = json.dumps(index).encode()
    evidence[ide["priority_path"]] = b"test"
    inv = "notices/graders/arm64/inventory.json"
    evidence[inv] = b'{"notices": {}, "pip_vendored": [], "debian_packages": []}'
    image = dict(arch="arm64", python_version="3.12", pip_version="25", inventory_path=inv,
                 sha256="a"*64, path="grader.pyz", pip_vendored_count=0, notice_count=0)
    wheel = dict(name="</script><script>alert(1)</script>", version="2.0", first_party=False,
                 path="foo.whl", declared="MIT", notices=["notices/wheels/LICENSE.txt"])
    evidence[wheel["notices"][0]] = b"hello"
    release = dict(modified=True, source_commit="b"*40, production_approved=False)
    return dict(release="R8.9", production_approved=False, license_review_complete=False, kits={}, ide=ide,
                server=dict(release=release, sha256="c"*64, web=[], python=[]),
                graders={"images": [image]}, wheels={"components": [wheel]},
                mac={"deep_strict": None, "signature": "not_checked"}), evidence


def test_offline_report_preserves_labels_as_inert_text(review):
    report, evidence = sample()
    html = review.render(report, evidence).decode()
    assert "<script>alert" not in html and "서명 검사 미실시" in html
    data = re.search(r'id="data">(.*?)</script>', html).group(1)
    wheel, = json.loads(data)
    assert wheel["name"] == report["wheels"]["components"][0]["name"]
    assert wheel["links"][0][1] in evidence
    assert "innerHTML" not in html


@pytest.mark.parametrize("bad", ["missing", "path", "approved"])
def test_no_broken_links_untrusted_locations_or_production_claims(review, bad):
    report, evidence = sample()
    if bad == "missing":
        del evidence["notices/wheels/LICENSE.txt"]
    elif bad == "path":
        report["wheels"]["components"][0]["notices"] = ["../data.txt"]
        evidence["../data.txt"] = b"bad"
    else:
        report["production_approved"] = True
    with pytest.raises(ValueError):
        review.render(report, evidence)
