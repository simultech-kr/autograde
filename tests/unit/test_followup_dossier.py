"""Offline tests of the .53 physical components, evidence joins and review scope."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from scripts.build_compact_portal import archive, encode
from scripts.portal_followup import dossier as d


def _pin(data):
    return sha256(data).hexdigest()


def _component(name, pin, children=()):
    return {"bom-ref": name, "name": name, "version": "1.2.3", "components": list(children),
            "hashes": [{"alg": "SHA-256", "content": pin}]}


def _package(name, pin, targets):
    return dict(name=name, sha256=pin, version="1.2.3", targets=targets, signatures=2,
                basis="registry-key", attestation={"kind": "slsa"})


def test_closest_physical_archive_is_not_a_signature_for_the_child():
    outer, inner = _pin(b"outer"), _pin(b"inner")
    packages = {pin: _package(name, pin, ["p"]) for name, pin in [("outer", outer), ("inner", inner)]}
    nested = _component("inner", inner, [_component("nested", _pin(b"nested"))])
    nested["hashes"].insert(0, {"alg": "SHA-512", "content": "other"})
    tree = [{"bom-ref": "unknown", "components": [
        _component("outer", outer, [{"bom-ref": "folder", "components": [nested]}, {"bom-ref": "sibling"}])]}]
    seen = set()
    assert dict(d._physical(tree, packages, seen, "p")) == {
        "outer": ("package", outer), "folder": ("container", outer), "inner": ("package", inner),
        "nested": ("container", inner), "sibling": ("container", outer)}
    assert seen == {outer, inner}


@pytest.mark.parametrize("fault", ["profile", "version", "name", "duplicate-pin", "duplicate-component"])
def test_physical_identity_must_be_unique_and_exact(fault):
    pin = _pin(b"package")
    entry = _component("source", pin)
    parts = [entry]
    if fault == "duplicate-pin":
        entry["hashes"] *= 2
    elif fault == "duplicate-component":
        parts *= 2
    elif fault in {"version", "name"}:
        entry[fault] += "-modified"
    with pytest.raises(ValueError, match="지문이 중복|명세와 패키지"):
        list(d._physical(parts, {pin: _package("source", pin, ["p"])}, set(), "x" if fault == "profile" else "p"))


def _profile(name, key, components, count, files):
    pin = d.release.DELIVERIES[name]
    bom = "sbom/" + key + ".json"
    body = encode({"metadata": {"component": _component(name, pin)}, "components": components})
    files[bom] = body
    return dict(file=name, key=key, sha256=pin, bom=bom, bom_sha256=_pin(body), cases=count)


@pytest.fixture
def review():
    # Seven profiles, with separate package, contained component and updater-only evidence.
    keys = [f"{edition}/{target}" for edition in ("standard", "google")
            for target in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")]
    ids = sorted(d.EXTRA) + [f"part-{i}" for i in range(38)]
    files = {"notice.txt": b"notice", "source.md": b"basis", "ignored.html": b"not evidence"}
    rows, parts, packages = [], [], {}
    for i, name in enumerate(ids):
        pin = _pin(name.encode())
        row = dict(id=name, title=name.upper(), sha256=pin, group="fixture", targets=keys,
                   topic="extra" if 5 <= i < 10 else "version", update=i >= 35, version="1.2.3",
                   summary="summary", remaining="check", declared="unknown", path=f"{name}.json",
                   notices=["notice.txt"], sources=["source.md"])
        files[row["path"]] = encode(dict(item=row, evidence={"sha256": pin}, unsent_request_draft="unsent"))
        rows.append(row)
        if i < 17:
            parts.append(_component(name, pin))
            packages[pin] = _package(name, pin, keys)
        elif i < 35:
            parts[0]["components"].append(_component(name, pin))
    profiles = [_profile(d.catalog.install(*key.split("/"), release=53), key, parts, 43, files) for key in keys]
    update = _profile(d.release.UPDATE, "update", [], sorted(ids[35:]), files)
    doc = dict(release=d.VERSION, rows=rows, profiles=profiles, update=update, **d.notices.FLAGS)
    return doc, packages, files


def _review_files(files):
    return {"review/" + k: v for k, v in files.items()}


@pytest.mark.parametrize("fault,reason", [
    ("count", "배포 파일 범위"), ("update-id", "배포 파일 범위"), ("delivery", "배포 파일 범위"),
    ("bom", "구성 명세"), ("metadata", "구성 명세"), ("absent", "실제 패키지 누락"),
    ("different-parent", "검토 대상"), ("wrong-target", "검토 대상")])
def test_link_requires_delivery_pin_bom_and_exact_membership(review, fault, reason):
    doc, packages, files = review
    profile = doc["profiles"][1]
    bom = json.loads(files[profile["bom"]])
    if fault == "count":
        profile["cases"] -= 1
    elif fault == "update-id":
        doc["update"]["cases"][0] = "out-of-scope"
    elif fault == "delivery":
        profile["sha256"] = doc["profiles"][0]["sha256"]
    elif fault == "bom":
        files[profile["bom"]] += b" "
    elif fault == "wrong-target":
        doc["rows"][0]["targets"] = [p["key"] for p in doc["profiles"] if p != profile]
        profile["cases"] -= 1
    else:
        if fault == "metadata":
            bom["metadata"]["component"]["hashes"][0]["content"] = doc["update"]["sha256"]
        elif fault == "absent":
            bom["components"].pop()
        else:
            bom["components"][1]["components"].append(bom["components"][0]["components"].pop())
        files[profile["bom"]] = encode(bom)
        profile["bom_sha256"] = _pin(files[profile["bom"]])
    with pytest.raises(ValueError, match=reason):
        d._link(doc, packages, _review_files(files))


def _supplement(name):
    return dict(id=name, title=name.upper(), proof=[name + ".txt"], checks=["checked"], remaining="review")


def _readers(monkeypatch, first, second):
    for reader, rows in ((d.arm_wheels, first), (d.arm_node, second), (d.npm_origins, [])):
        entries = {path: b"proof" for row in rows for path in row["proof"]}
        monkeypatch.setattr(reader, "collect", lambda media, cache, *, number, rows=rows, entries=entries: (rows, entries))


@pytest.mark.parametrize("fault", ["duplicate-file", "duplicate-id", "missing", "orphan", "checks", "remaining"])
def test_supplements_need_unique_ids_and_bidirectional_proof_links(monkeypatch, tmp_path, fault):
    a, b = _supplement("a"), _supplement("b")
    if fault == "duplicate-file":
        b["proof"] = a["proof"]
    if fault == "duplicate-id":
        b["id"] = a["id"]
    if fault in {"checks", "remaining"}:
        b[fault] = None
    _readers(monkeypatch, [a], [b])
    if fault == "missing":
        b["proof"].append("absent.txt")
    if fault == "orphan":
        b["proof"].clear()
    with pytest.raises(ValueError, match="보완"):
        d._supplements(tmp_path, tmp_path, {})


@pytest.mark.parametrize("fault,reason", [
    ("item", "기존 근거"), ("evidence", "기존 근거"), ("pin", "배포 패키지"), ("title", "보완 자료"),
    ("notice.txt", "원문과 대조"), ("source.md", "원문과 대조")])
def test_case_checks_original_evidence_and_references(review, fault, reason):
    doc, _, files = review
    row = doc["rows"][0]
    extra = _supplement(row["id"])
    if fault == "item":
        row["version"] = "2"
    elif fault == "evidence":
        evidence = json.loads(files[row["path"]])
        evidence["evidence"]["sha256"] = _pin(b"changed")
        files[row["path"]] = encode(evidence)
    elif fault == "title":
        extra["title"] = "other"
    elif fault in files:
        del files[fault]
    with pytest.raises(ValueError, match=reason):
        d._case(row, ("package", _pin(b"other") if fault == "pin" else row["sha256"]), extra, _review_files(files))


def _collect(tmp_path, monkeypatch, review, fault=None):
    doc, packages, files = review
    update = d.catalog.source(tmp_path, d.release.UPDATE, 53)
    update.parent.mkdir()
    server = {edition: edition.encode() for edition in d.release.ARCHIVES}
    monkeypatch.setattr(d.release, "ARCHIVES", {ed: _pin(raw) for ed, raw in server.items()})
    if fault == "archive":
        server["google"] = server["standard"]
    update.write_bytes(archive({f"server/{ed}.tar.gz": raw for ed, raw in server.items()}))
    # The fixture updater's actual digest must be used by both the manifest and the reader.
    monkeypatch.setitem(d.release.DELIVERIES, d.release.UPDATE, _pin(update.read_bytes()))
    doc["update"] = _profile(d.release.UPDATE, "update", [], doc["update"]["cases"], files)
    others = [_supplement(r["id"]) for r in doc["rows"][:10]]
    if fault == "wrong-id":
        others[-1] = _supplement("unknown")
    if fault == "count":
        others.pop()
        row = doc["rows"][9]
        row["topic"] = "version"  # IDs match the altered manifest, but only nine remain.
        files[row["path"]] = encode({**json.loads(files[row["path"]]), "item": row})
    if fault in {"scope", "wrong-updater"}:
        for profile in doc["profiles"]:
            bom = json.loads(files[profile["bom"]])
            children = bom["components"][0]["components"]
            if fault == "scope":
                children.pop()
            else:
                # Keep all category counts intact while swapping one case into the updater.
                server = doc["rows"][-1]
                children[-1] = _component(server["id"], server["sha256"])
            files[profile["bom"]] = encode(bom)
            profile["bom_sha256"] = _pin(files[profile["bom"]])
    if fault == "flag":
        doc["production_approved"] = True
    if fault == "release":
        doc["release"] = "R10.49.52"
    _readers(monkeypatch, others[:5], others[5:])
    entries = {fault: b"unsafe"} if fault in {"../outside.txt", "raw.html"} else {}
    monkeypatch.setattr(d.registry, "audit", lambda media, cache, *, number: (list(packages.values()), entries))
    name = d.arm_wheels.REVIEW
    path = tmp_path / name / (name + ".zip")
    path.parent.mkdir()
    path.write_bytes(archive({**files, "index.json": encode(doc)}))
    board = d.releases.for_number(53)
    monkeypatch.setitem(d.releases.BOARDS, 53, replace(board, review_sha256=_pin(path.read_bytes())))
    return d.collect(tmp_path, tmp_path / "cache")


def test_collect_preserves_distinct_evidence_and_private_review_status(review, tmp_path, monkeypatch):
    files = _collect(tmp_path, monkeypatch, review)
    doc = json.loads(files.pop("index.json"))
    assert all(doc[k] is v for k, v in d.notices.FLAGS.items())
    assert doc["summary"] == dict(cases=43, packages=17, additional=10, signatures=34,
                                  registry={"registry-key": 17}, attestations={"slsa": 17})
    assert doc["files"] == {k: _pin(v) for k, v in files.items()} and "review/ignored.html" not in files
    assert [p["archives"] for p in doc["profiles"]] == [17] * 6 + [0]
    parent, child, server = (doc["cases"][i] for i in (0, 17, 35))
    assert parent["additional"] == _supplement(parent["id"]) and parent["reference"] == "unsent"
    assert child["archive_sha256"] == parent["sha256"] != child["basis"]["sha256"] == child["sha256"]
    assert server["archive_sha256"] is None and server["archive_scope"] == "server" and server["update"]


@pytest.mark.parametrize("fault,reason", [
    ("release", "검토 원본"), ("flag", "검토 원본"), ("scope", "검토 범위"),
    ("wrong-updater", "검토 범위"), ("wrong-id", "추가 조사"), ("count", "추가 조사"), ("archive", "갱신 서버"),
    ("../outside.txt", "파일명"), ("raw.html", "파일명")])
def test_collect_rejects_changed_scope_or_unreviewed_files(review, tmp_path, monkeypatch, fault, reason):
    with pytest.raises(ValueError, match=reason):
        _collect(tmp_path, monkeypatch, review, fault)


@pytest.mark.skipif(not os.environ.get("AUTOGRADE_SOURCES_KIT"), reason="Optional .53 sources kit")
def test_real_seven_profile_evidence_joins():
    from scripts.build_portal_sources import INDEX_PIN

    kit = Path(os.environ["AUTOGRADE_SOURCES_KIT"])
    raw = (kit / "index.json").read_bytes()
    assert _pin(raw) == INDEX_PIN
    index = json.loads(raw)
    files = {k: (kit / k).read_bytes() for k in index["files"] if k.startswith("review/")}
    assert all(_pin(v) == index["files"][k] for k, v in files.items())
    doc = json.loads(files["review/index.json"])
    profiles, links = d._link(doc, {p["sha256"]: p for p in index["packages"]}, files)
    assert profiles == index["profiles"] and len(profiles) == 7 and len(links) == 35
    for original, case in zip(doc["rows"], index["cases"], strict=True):
        link = links.get(original["id"], ("server", None))
        assert d._case(original, link, case["additional"], files) == case
