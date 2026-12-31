"""Offline ARM64 source, origin and linkage regressions for the pinned trials."""
import base64
from copy import deepcopy
from hashlib import sha512
import json
import os
from pathlib import Path
from struct import pack_into
from unittest.mock import Mock

import pytest

from scripts.portal_followup import arm_node as arm


ROOT = Path(__file__).resolve().parents[2]


def elf():
    # Section zero, one string table and a dynamic table with DT_NEEDED and DT_SONAME.
    data = bytearray(512)
    data[:7] = b"\x7fELF\x02\x01\x01"
    data[16:20] = b"\x03\0\xb7\0"
    pack_into("<Q", data, 40, 64)
    pack_into("<HH", data, 58, 64, 3)
    pack_into("<IIQQQQIIQQ", data, 128, 0, 3, 0, 0, 256, 32, 0, 0, 1, 0)
    pack_into("<IIQQQQIIQQ", data, 192, 0, 6, 0, 0, 288, 48, 1, 0, 8, 16)
    data[256:272] = b"\0libdep\0libname\0"
    pack_into("<qQqQqQ", data, 288, 1, 1, 14, 8, 0, 0)
    return bytes(data)


def test_static_arm64_read():
    assert arm._elf(elf()) == dict(DT_NEEDED=["libdep"], DT_SONAME=["libname"], DT_RPATH=[], DT_RUNPATH=[])


@pytest.mark.parametrize("offset,value", [(0, 0), (18, 62), (58, 63), (60, 0), (132, 2), (196, 1),
                                          (232, 4), (296, 32), (296, 7), (320, 9)])
def test_rejects_malformed_structures(offset, value):
    data = bytearray(elf())
    data[offset] = value
    with pytest.raises(ValueError):
        arm._elf(data)


def test_cross_object_reference():
    facts = dict(sharp=dict(elf=dict(DT_NEEDED=["libvips-cpp.so.8.18.7"],
                                     DT_RPATH=["$ORIGIN/../../sharp-libvips-linux-arm64/lib"])),
                 vips=dict(elf=dict(DT_SONAME=["libvips-cpp.so.8.18.7"])))
    arm._linkage(facts)
    for obj, name in (("sharp", "DT_NEEDED"), ("sharp", "DT_RPATH"), ("vips", "DT_SONAME")):
        other = deepcopy(facts)
        other[obj]["elf"][name] = ["other"]
        with pytest.raises(ValueError, match="라이브러리 참조"):
            arm._linkage(other)


@pytest.mark.parametrize("key", list(arm.PACKAGES))
def test_static_input_rules(key):
    inputs = arm._inputs(key)
    for url, pin in inputs.values():
        assert url.startswith(("https://registry.npmjs.org/", "https://raw.githubusercontent.com/"))
        assert len(bytes.fromhex(pin)) == 32
        if "githubusercontent.com" in url:
            assert arm.PACKAGES[key]["commit"] in url
        with pytest.raises(ValueError):
            arm._check_input(b"", pin)


def test_fetch_refuses_untrusted_node_inside_cache(tmp_path):
    root = tmp_path.resolve()
    tool = root / "not-node"
    tool.write_bytes(b"")
    with pytest.raises(ValueError, match="Node"):
        arm.fetch(root, tool, root)


def test_no_verification_with_missing_record(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "sigstore.json").write_bytes(b"{}")
    packages = Mock()
    monkeypatch.setattr(arm, "_packages", packages)
    with pytest.raises(ValueError, match="출처 확인"):
        arm.collect(root, root)
    packages.assert_not_called()


def statement_fixture(monkeypatch):
    key = "swc"
    package = arm.PACKAGES[key]
    raw = b"fixture package"
    monkeypatch.setitem(package, "sha256", arm.digest(raw))
    s = sha512(raw)
    registry = dict(name=package["name"], version=package["version"], license=package["license"],
                    repository=dict(directory=package["directory"]),
                    dist=dict(integrity="sha512-" + base64.b64encode(s.digest()).decode(),
                              attestations={"url": arm._inputs(key)["attestation.json"][0]}))
    flow = arm._workflow(package)
    build = {"buildType": "https://slsa-framework.github.io/github-actions-buildtypes/workflow/v1",
             "externalParameters": {"workflow": flow},
             "resolvedDependencies": [{"uri": "git+" + flow["repository"] + "@" + flow["ref"],
                                       "digest": {"gitCommit": package["commit"]}}]}
    statement = dict(_type="https://in-toto.io/Statement/v1", predicateType=arm.SLSA,
                     subject=[dict(name="pkg:npm/%40next/swc-linux-arm64-gnu@16.4.6",
                                   digest=dict(sha512=s.hexdigest()))],
                     predicate=dict(buildDefinition=build))

    def references():
        envelope = dict(payloadType="application/vnd.in-toto+json",
                        payload=base64.b64encode(arm._json(statement)).decode())
        item = dict(predicateType=arm.SLSA, bundle=dict(dsseEnvelope=envelope))
        return {"registry.json": arm._json(registry), "attestation.json": arm._json(dict(attestations=[item]))}
    return raw, statement, references


@pytest.mark.parametrize("field", ["subject", "extra", "hash", "commit", "repo", "tag", "workflow", "predicate"])
def test_no_cross_package_or_workflow_match(field, monkeypatch):
    raw, statement, refs = statement_fixture(monkeypatch)
    assert arm._provenance("swc", refs(), raw) == statement
    build = statement["predicate"]["buildDefinition"]
    if field == "subject":
        statement["subject"][0]["name"] = "pkg:npm/%40next/swc-linux-x64-gnu@16.4.6"
    elif field == "extra":
        statement["subject"].append(statement["subject"][0])
    elif field == "hash":
        statement["subject"][0]["digest"]["sha512"] = "0" * 128
    elif field == "commit":
        build["resolvedDependencies"][0]["digest"]["gitCommit"] = "0" * 40
    elif field == "predicate":
        statement["predicateType"] = "unknown"
    else:
        build["externalParameters"]["workflow"][{"repo": "repository", "tag": "ref", "workflow": "path"}[field]] = "fake"
    with pytest.raises(ValueError):
        arm._provenance("swc", refs(), raw)


@pytest.mark.parametrize("number", [52, 62, 61.0, "61", 60.0, "60", 59.0, "59", 58.0, "58", 54.0, 56.0, 57.0, "54", "56", "57", True])
def test_no_implicit_or_unknown_release(tmp_path, number):
    with pytest.raises(ValueError):
        arm.collect(tmp_path, tmp_path, number=number)


@pytest.mark.parametrize("number", [53, 54])
def test_real_pinned_inputs_are_reproduced_offline(monkeypatch, number):
    cache = Path(os.environ.get("AUTOGRADE_ARM_NODE_CACHE", ROOT / "build/sources53/arm-node")).resolve()
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    if "AUTOGRADE_ARM_NODE_CACHE" not in os.environ and not (cache / "sigstore.json").is_file():
        pytest.skip("Prepare the npm ARM64 cache with scripts.portal_followup.arm_node")
    version = f"R10.49.{number}"
    if ("AUTOGRADE_SOURCE_TEST_KITS" not in os.environ or number == 54) and not (media / f"Autograde-Server-{version}").is_dir():
        pytest.skip(f"Provide the two issued {version} ARM64 installers")
    for name in ("urlopen", "fetch"):
        monkeypatch.setattr(arm, name, Mock(side_effect=AssertionError("offline mode required")))
    monkeypatch.setattr(arm.subprocess, "run", Mock(side_effect=AssertionError("no executable inputs")))
    rows, files = arm.collect(media, cache, number=54) if number == 54 else arm.collect(media, cache)
    if number == 53:
        # Digest of all 17 original .53 output files in sorted SHA256SUMS format.
        listing = "".join(f"{arm.digest(files[path])}  {path}\n" for path in sorted(files))
        assert arm.digest(listing.encode()) == "99693198c877fc34bc77892a1b11148509b9fbd8cb17c2545c78a53921ff5723"
    expected = {name: pin for name, pin in arm.catalog.expected(number).items() if name.endswith("-ubuntu-arm64.zip")}
    assert {r["id"] for r in rows} == {"file-" + row["sha256"] for row in arm.PACKAGES.values()}
    assert {name for row in rows for name in row["proof"]} == set(files)
    for key, p in arm.PACKAGES.items():
        detail = json.loads(files[f"arm-node/{key}/comparison.json"])
        assert not any(detail[k] for k in ("runtime_library_resolution_tested", "production_approved",
                                           "redistribution_approved", "license_review_complete"))
        assert detail["name"] == p["name"] and len(detail["media"]) == 2
        assert detail["release"] == version and detail["media"] == expected
        assert arm.digest(files[f"arm-node/{key}/notice.txt"]) == p["notice"][1]
    assert files["arm-node/sharp/source.json"] == files["arm-node/sharp/package.json"]
    assert len(json.loads(files["arm-node/vips/comparison.json"])["recipe_patch_urls_by_line"]) == 5
    assert json.loads(files["arm-node/swc/comparison.json"])["source_changes"] == ["version: 0.0.0 → 16.4.6"]
