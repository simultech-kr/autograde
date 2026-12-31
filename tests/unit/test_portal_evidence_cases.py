"""Exercise the evidence joins offline. Use real vendor bytes and inert, synthetic wheels."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import tarfile
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import cases


ROOT = Path(__file__).resolve().parents[2]
VENDOR = "scripts/deploy/web_vendor/semver"
WHEEL = "source/release/school_autograde-0.1.0-py3-none-any.whl"


def _wheel(header="", notice=False):
    out = BytesIO()
    info = "school_autograde-0.1.0.dist-info/"
    with ZipFile(out, "w") as archive:
        archive.writestr("autograde/__init__.py", "raise RuntimeError('must never execute')")
        archive.writestr(info + "METADATA", "Metadata-Version: 2.4\nName: school-autograde\n"
                         "Version: 0.1.0\n" + header + "\n")
        if notice:
            archive.writestr(info + "LICENSE", "synthetic notice")
    return out.getvalue()


def _kit(wheel, change=None):
    out = BytesIO()
    files = {f"source/{VENDOR}/{p}": (ROOT / VENDOR / p).read_bytes() for p in cases.replacement.UPDATED}
    files[WHEEL] = wheel
    if change:
        files[change] += b" "
    with tarfile.open(mode="w:gz", fileobj=out) as archive:
        for path, data in files.items():
            item = tarfile.TarInfo("Autograde-Institution-Python/" + path)
            item.size = len(data)
            archive.addfile(item, BytesIO(data))
    return out.getvalue()


def _local(wheel):
    pins = cases.replacement.UPDATED
    rows = [
        dict(name="school-autograde", version="0.1.0", group="server", declared="", issues=["issue"],
             reference_id="server", origin=WHEEL, notices=[], evidence=cases.digest(wheel)),
        dict(name="semver", version="7.8.6", group="npm-nested", declared="ISC", issues=["issue"],
             reference_id="override", origin=f"source/{VENDOR}/index.js", evidence=pins["index.js"],
             notices=[f"notices/{pins['LICENSE']}.txt"]),
    ]
    return rows, dict.fromkeys(("standard", "google"), _kit(wheel))


def test_vendor_verification_is_distinct_from_an_installed_host():
    rows, kits = _local(_wheel())
    result = cases._local(rows, kits)
    assert result["server"]["license_declaration"] is None
    assert result["server"]["server_sha256"] == {ed: cases.digest(data) for ed, data in kits.items()}
    override = result["override"]
    assert override["original"]["index.js"] != override["replacement"]["index.js"]
    assert override["original"]["LICENSE"] == override["replacement"]["LICENSE"]
    assert override["effective_installation_inspected"] is False


@pytest.mark.parametrize("path", [WHEEL] + [f"source/{VENDOR}/{p}" for p in cases.replacement.UPDATED])
def test_changes_in_second_edition_are_rejected(path):
    raw = _wheel()
    rows, kits = _local(raw)
    kits["google"] = _kit(raw, change=path)
    with pytest.raises(ValueError):
        cases._local(rows, kits)


@pytest.mark.parametrize("fault", ["edition", "owner", "license", "unrelated-notice", "duplicate"])
def test_invalid_inventory_claim_fails_even_if_both_kits_match(fault):
    rows, kits = _local(_wheel())
    if fault == "edition":
        kits["other"] = kits.pop("google")
    elif fault == "owner":
        rows[0]["version"] = "0.1.1"
    elif fault == "license":
        rows[1]["notices"] = []
    elif fault == "unrelated-notice":
        rows[0]["notices"] = rows[1]["notices"]
    else:
        rows.append(deepcopy(rows[1]))
    with pytest.raises(ValueError):
        cases._local(rows, kits)


@pytest.mark.parametrize("header", ["License: Example\n", "License-Expression: MIT\n", "License-File: LICENSE\n"])
def test_server_declaration_cannot_be_silently_ignored(header):
    with pytest.raises(ValueError):
        cases._local(*_local(_wheel(header, header.startswith("License-File:"))))


def test_server_bundled_license_without_a_header_requires_fresh_review():
    with pytest.raises(ValueError):
        cases._local(*_local(_wheel(notice=True)))


@pytest.mark.parametrize("row,key,value", [
    (0, "declared", "MIT"), (1, "declared", "MIT"), (1, "version", "7.3.2"),
])
def test_claimed_vendor_version_and_both_license_fields_must_match(row, key, value):
    rows, kits = _local(_wheel())
    rows[row][key] = value
    with pytest.raises(ValueError):
        cases._local(rows, kits)


@pytest.fixture
def web():
    # Twenty-four directly installed archives and one entry shipped by the first.
    rows, items, packages = [], [], []
    for n in range(25):
        nested = n == 24
        name = f"pkg{n}"
        meta = cases.digest(name.encode())
        entry = "pkg0/dist/child/package.json" if nested else f"{name}/package.json"
        digest = meta if nested else cases.digest(f"tar-{n}".encode())
        files = {"package.json": meta, "index.js": cases.digest((name + ".js").encode())}
        fields = dict(name=name, group="npm-nested" if nested else "npm", declared="MIT",
                      evidence=digest, version="1", notices=[])
        rows.append(dict(**fields, reference_id=name, issues=["issue"]))
        items.append(dict(**fields, installed_files=files, entry=entry, entry_sha256=meta,
                          npm_sha256=packages[0]["sha256"] if nested else digest,
                          notice_sources=[], supporting_files=["a.txt", "a.json", "a.js"],
                          finding="finding", remaining="review"))
        if nested:
            packages[0]["matched_files"].update({"dist/child/" + k: v for k, v in files.items()})
        else:
            packages.append(dict(sha256=digest, name=name, kind="npm", version="1", member=name + ".tgz",
                                 matched_files=files.copy(), targets=["one", "two"]))
    return rows, items, {"pkg24": {"sources": ["child.json"]}}, {"packages": packages}


def test_nested_file_matching_uses_parent_archive_and_scopes_supporting_files(web):
    result = cases._web(*web)
    assert result["pkg24"]["archive_sha256"] == result["pkg0"]["archive_sha256"]
    assert result["pkg24"]["matched_entry"] == web[1][-1]["entry"]
    assert result["pkg24"]["sources"] == ["child.json"]
    assert set(result["pkg0"]["sources"]) == {"web/index.json", "web/a.txt", "web/a.json"}


@pytest.mark.parametrize("fault", ["version", "declared", "notices", "evidence", "entry", "archive",
                                   "file", "duplicate", "incomplete", "orphan"])
def test_web_evidence_requires_the_correct_release_entry_and_coverage(web, fault):
    rows, items, missing, medium = web
    if fault in ("version", "declared", "notices", "evidence"):
        rows[-1][fault] = "different"
    elif fault == "entry":
        items[-1]["entry_sha256"] = "different"
    elif fault == "file":
        medium["packages"][0]["matched_files"]["dist/child/index.js"] = "different"
    elif fault == "archive":
        medium["packages"][0]["version"] = "different"
    elif fault == "duplicate":
        items[-2] = items[-1]
    elif fault == "incomplete":
        items.pop(1)
    else:
        missing["unknown"] = missing["pkg24"]
    with pytest.raises(ValueError):
        cases._web(*web)


def test_joins_require_disjoint_providers_and_exact_inventory_ids(monkeypatch):
    local = dict.fromkeys(range(2))
    web = dict.fromkeys(range(2, 27))
    browser = dict.fromkeys(range(27, 33))
    wheels = dict.fromkeys(range(33, 38))
    rows = [dict(reference_id=n, issues=["issue"]) for n in range(38)]
    rows.append(dict(reference_id=38, issues=[]))
    monkeypatch.setattr(cases, "_local", lambda *args: local)
    monkeypatch.setattr(cases, "_web", lambda *args: web)
    assert set(cases.collect(rows, {}, [], {}, browser, wheels, {})) == set(range(38))
    with pytest.raises(ValueError):
        cases.collect(rows, {}, [], {}, {**browser, 33: None}, wheels, {})
    wheels[38] = wheels.pop(37)
    with pytest.raises(ValueError):
        cases.collect(rows, {}, [], {}, browser, wheels, {})


@pytest.fixture
def other():
    packages = [dict(name="demo", version="1", sha256=str(n), member=f"file{n}",
                     included_notices={"license": "file"}, native_files=n == 4,
                     role="qa" if n == 5 else "optional") for n in range(13)]
    known = [dict(group="python", evidence="0")]
    return {"packages": packages}, known, {"1": {"sources": ["one"]}, "2": {"sources": ["two"]}}


def test_same_version_different_archive_keeps_its_own_evidence(other):
    extra = cases.other_files(*other)
    assert "0" not in extra and len(extra) == 12
    assert extra["2"] == other[2]["2"]
    assert all(extra[str(i)]["sources"] == [f"file{i}"] for i in range(3, 13))


@pytest.mark.parametrize("fault", ["no-text", "missing-archive", "unrelated-arm", "absent-arm"])
def test_additional_archive_evidence_cannot_disappear_or_migrate(other, fault):
    medium, _, arm = other
    if fault == "no-text":
        medium["packages"][-1]["included_notices"] = {}
    elif fault == "missing-archive":
        medium["packages"].pop()
    elif fault == "unrelated-arm":
        arm["0"] = arm.pop("2")
    else:
        del arm["1"]
    with pytest.raises(ValueError):
        cases.other_files(*other)
