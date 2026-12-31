"""Small offline fixtures. No registry, private caches or real archive required."""
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_npm_origins as review
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline review needs POSIX files")


def integrity(raw):
    return "sha512-" + b64encode(sha512(raw).digest()).decode()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    raw = {key + ".txt": (key + "\n").encode() for texts in review._TEXTS.values() for key in texts}
    catalog = {host: review.portal._catalog(host) for host in review._PLATFORMS}
    packages = {}
    for host, rows in catalog.items():
        for name, data in raw.items():
            rows[name.removesuffix(".txt")]["sha256"] = sha256(data).hexdigest()
        for key, name in review.portal._names(host).items():
            if key != "next":
                packages[name] = dict(name=name, version=rows[key + ".json"]["url"].rsplit("/", 1)[-1],
                                      integrity=integrity(name.encode()), sources=sorted(review._TEXTS[key]))
    monkeypatch.setattr(review.portal, "_catalog", lambda host: catalog[host])
    metadata = dict(schema="autograde.npm-origins.v1", signature_checked=False, production_approved=False,
                    license_review_complete=False, package_lock_sha256=review.LOCK_PINS["package-lock.json"],
                    platforms=review._PLATFORMS, packages=packages, catalog=catalog)

    def save():
        payload = review._bundle(dict(raw, **{"origins.json": json.dumps(metadata).encode()}))
        monkeypatch.setattr(review, "PIN", sha256(payload).hexdigest())
        path = tmp_path.resolve() / "test.zip"
        path.write_bytes(payload)
        return path

    return metadata, raw, save


def test_current_target_and_empty_client_only_entry_are_distinct(sample):
    info, raw, save = sample
    result = review.collect(save())
    assert len(result) == 7
    for package in info["packages"].values():
        key = (package["name"], package["version"], package["integrity"])
        assert set(result[key].values()) == {raw[k + ".txt"] for k in package["sources"]}
        assert bool(result[key]) == (package["name"] != "client-only")
        assert (key[0], key[1], integrity(b"other")) not in result
    assert len({text for group in result.values() for text in group.values()}) == 8


@pytest.mark.parametrize("fault", ["approval", "signature", "lock", "client", "version", "short", "notice", "extra"])
def test_pinned_zip_cannot_substitute_other_scope_or_notice(sample, fault):
    info, raw, save = sample
    if fault == "signature":
        info["signature_checked"] = True
    elif fault == "approval":
        info["production_approved"] = True
    elif fault == "lock":
        info["package_lock_sha256"] = "f" * 64
    elif fault == "client":
        info["packages"]["client-only"]["sources"].append("next-license")
    elif fault == "version":
        info["packages"]["@next/env"]["version"] = "older"
    elif fault == "short":
        info["packages"]["saxes"]["integrity"] = "sha512-AQ=="
    elif fault == "notice":
        raw["lgpl3.txt"] = b"other"
    else:
        raw["readme.txt"] = b"not an actual notice"
    with pytest.raises(ValueError):
        review.collect(save())


def test_untrusted_path_and_bytes_rejected_before_opening_zip(sample):
    _, _, save = sample
    original = save()
    alias = original.with_name("alias")
    alias.symlink_to(original)
    with pytest.raises(ValueError):
        review.collect(alias)
    original.write_bytes(b"changed")
    with pytest.raises(ValueError, match="검증값"):
        review.collect(original)


def test_cached_publication_must_match_this_lock_and_upstream_revision():
    dist = dict(integrity=integrity(b"example"), tarball="https://example.org/test")
    spec = dict(version="1", license="ISC", resolved=dist["tarball"], integrity=dist["integrity"])
    info = dict(name="saxes", version="1", license="ISC", dist=dist, gitHead=review._ORIGINS.COMMITS["sx"])
    sources = {"sx.json": json.dumps(info)}
    review._publication("sx", "saxes", spec, sources)
    for key in ("version", "license", "resolved", "integrity"):
        with pytest.raises(ValueError):
            review._publication("sx", "saxes", dict(spec, **{key: "changed"}), sources)
    with pytest.raises(ValueError):
        review._publication("sx", "saxes", spec, {"sx.json": json.dumps(dict(info, gitHead="other"))})


def test_actual_cached_tarball_must_match_lock_sha512():
    spec = dict(version="1.0.0", integrity=integrity(b"original"))
    archive = review._bundle({"npm/@next/env/env-1.0.0.tgz": b"original"})
    with ZipFile(BytesIO(archive)) as bundle:
        assert review._package(bundle, "@next/env", spec) == b"original"
        with pytest.raises(ValueError, match="512"):
            review._package(bundle, "@next/env", dict(spec, integrity=integrity(b"tampered")))


def test_explicit_reviewed_lock_rebuilds_identical_zip_after_checkout_changes(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    checkout = root / "package-lock.json"
    original = root / "검토 당시 package-lock.json"
    output = root / "notices.zip"
    original.write_bytes(b'{"packages":{}}\n')
    checkout.write_bytes(original.read_bytes())
    pin = sha256(original.read_bytes()).hexdigest()
    monkeypatch.setattr(review, "LOCK", checkout)
    monkeypatch.setitem(review.LOCK_PINS, "package-lock.json", pin)
    monkeypatch.setattr(review, "_PLATFORMS", {})
    expected = review.prepare(root, root)
    monkeypatch.setattr(review, "PIN", sha256(expected).hexdigest())
    checkout.write_bytes(b'{"packages":{"":{}}}\n')
    review.main(["--cache", str(root), "--offline", str(root), "--lock", str(original), "--output", str(output)])
    assert output.read_bytes() == expected
    with ZipFile(output) as archive:
        assert json.loads(archive.read("origins.json"))["package_lock_sha256"] == pin


@pytest.mark.parametrize("fault", ["checkout", "missing", "changed", "symlink", "hardlink"])
def test_lock_selection_never_weakens_pin_or_falls_back(tmp_path, monkeypatch, capsys, fault):
    root = tmp_path.resolve()
    checkout = root / "package-lock.json"
    override = root / "original.json"
    output = root / "notices.zip"
    checkout.write_bytes(b'{"packages":{}}\n')
    pin = sha256(checkout.read_bytes()).hexdigest()
    monkeypatch.setattr(review, "LOCK", checkout)
    monkeypatch.setitem(review.LOCK_PINS, "package-lock.json", pin)
    args = ["--cache", str(root), "--offline", str(root), "--output", str(output)]
    if fault == "checkout":
        checkout.write_bytes(checkout.read_bytes().strip())
    else:
        args.extend(["--lock", str(override)])
        if fault == "changed":
            override.write_bytes(checkout.read_bytes().strip())
        elif fault == "symlink":
            override.symlink_to(checkout)
        elif fault == "hardlink":
            override.hardlink_to(checkout)
    with pytest.raises(SystemExit) as error:
        review.main(args)
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert "--lock" in message and pin in message
    assert not output.exists()
