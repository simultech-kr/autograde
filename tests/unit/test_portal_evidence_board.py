"""Scope, links and integrity of both classroom evidence handoffs."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT.parent / "output"
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_portal_evidence as ev
    from scripts.portal_inventory import board_page, related
finally:
    sys.path.pop(0)


def _kit():
    files = {"cases/a.json": b"{}", "notices/license.txt": b"body"}
    files["SHA256SUMS"] = ev.checksums(files)
    files[ev.ARCHIVE] = ev.base.packages._archive(files)
    return files


@pytest.mark.parametrize("bad", [
    "/absolute.txt", "../secret.txt", "reference//x.txt", "./readme.txt", "foo\\bar.txt",
    "file:thing.txt", "bad.exe", "notice.html", "door.sh", "source.py", "ref/extra.md",
])
def test_review_distribution_rejects_unrelated_files_and_unsafe_paths(tmp_path, bad):
    with pytest.raises(ValueError):
        ev.write(tmp_path / "emit", {**_kit(), bad: b"unexpected"})
    assert not (tmp_path / "emit").exists()


def test_review_rejects_collisions_before_writing(tmp_path):
    files = _kit()
    with pytest.raises(ValueError):
        ev.write(tmp_path / "unsafe", {**files, "Cases/A.JSON": b"x"})
    out = tmp_path / "copy"
    ev.write(out, files)
    with pytest.raises(FileExistsError):
        ev.write(out, files)
    ev.write(out, files, check=True)


@pytest.mark.parametrize("damage", ["extra", "edit", "remove", "zip", "sums", "symlink"])
def test_whole_package_checked_not_just_the_digest_index(tmp_path, damage):
    files, out = _kit(), tmp_path / "delivery"
    ev.write(out, files)
    target = out / "cases/a.json"
    if damage == "remove":
        target.unlink()
    elif damage == "symlink":
        target.unlink()
        copy = tmp_path / "copy"
        copy.write_bytes(files["cases/a.json"])
        target.symlink_to(copy)
    else:
        name = {"extra": "extra.txt", "edit": "cases/a.json", "zip": ev.ARCHIVE, "sums": "SHA256SUMS"}[damage]
        (out / name).write_bytes(b"changed")
    with pytest.raises((ValueError, OSError)):
        ev.write(out, files, check=True)


def test_html_escapes_data_and_has_hash_policy():
    value = {"title": "</script><script>unexpected()</script><style>bad</style>&"}
    html = board_page.render(value, "a"*64).decode()
    assert "connect-src 'none'" in html and "unsafe-inline" not in html
    for tag in ("script", "style"):
        block, = re.findall("<" + tag + ">(.*?)</" + tag + ">", html, re.S)
        pin = b64encode(sha256(block.encode()).digest()).decode()
        assert f"'{ 'sha256-' + pin }'" in html
    payload = html.split('id="payload">')[1].split("</script>")[0]
    assert "<" not in payload and json.loads(payload) == value


@pytest.mark.parametrize("target", list(ev.REPORTS))
def test_primary_and_extra_cases_follow_selected_release_without_operator_archives(target):
    files = {name: ev.encode({"release": target}) for name in ("locks.json", "packages.json", "inventory.json")}
    rows = []
    for i in range(50):
        component = dict(group="qa" if i >= 38 else "python", reference_id=f"id-{i}", evidence="0"*64,
                         name="candidate", version="1.0", declared="", targets=[], notices=[])
        facts = dict(summary="Summary", remaining="Review", sources=[])
        rows.append(ev._case(component, facts, files, release=target, extra=i >= 38))
    board = dict(release=target, rows=rows)
    ev._check_cases(board, files, target)
    other, = set(ev.REPORTS) - {target}
    for path, changes in (("packages.json", {"release": other}), ("cases/id-0.json", {"release": other}),
                          ("cases/id-49.json", {"release": other}), ("cases/id-2.json", {"signed": True})):
        original = files[path]
        files[path] = ev.encode({**json.loads(original), **changes})
        with pytest.raises(ValueError):
            ev._check_cases(board, files, target)
        files[path] = original
    with pytest.raises(ValueError):
        ev._check_cases(board, {**files, "cases/extra.json": b"{}"}, target)
    rows[0]["sha256"] = "a"*64
    with pytest.raises(ValueError):
        ev._check_cases(board, files, target)


@pytest.fixture(scope="module", params=["R10.49.49", "R10.49.50"])
def packed(request, tmp_path_factory):
    target = request.param
    name = "Autograde-Ubuntu-Field-" + target
    if not (OUT / name).exists() or not (OUT / ev.base.REFERENCE).exists():
        pytest.skip("Real operator archives are required on the packaging host")
    dest = tmp_path_factory.mktemp("evidence") / "test"
    receipt = ev.build(OUT, dest, target=target)
    assert receipt["release"] == target and target in (dest / "README.md").read_text()
    assert receipt["case_release"] == target
    assert receipt["legacy_case_release_mismatch"] is False and receipt["warnings"] == []
    board = json.loads((dest / "review.json").read_bytes())
    assert board["release"] == target
    assert board["field_sha256"] == ev.medium.MEDIA[target][1]
    assert board["inventory_sha256"] == sha256((dest / "inventory.json").read_bytes()).hexdigest()
    assert f"<span>{target}</span>" in (dest / "START.html").read_text()
    assert (dest / ev._archive(target)).is_file()
    assert next(iter(ev.base.receiving.catalog(target))) in board["inputs"]
    assert receipt["counts"] == dict(extra=12, version=8, missing=6, source=24)
    assert all(receipt[name] is False for name in ev.FLAGS)
    return dest


def test_every_link_is_a_real_relative_file_and_scope_stays_explicit(packed):
    data = json.loads((packed/"review.json").read_bytes())
    rows = data["rows"]
    assert len(rows) == len({row["id"] for row in rows}) == 50
    assert len([r for r in rows if r["topic"] == "missing" and r["draft"]]) == 5
    assert len({r["draft"] for r in rows if r["draft"]}) == 4
    assert all(not r["version"] for r in rows if r["topic"] == "version")
    for row in rows:
        entry = json.loads((packed/row["path"]).read_bytes())
        assert entry["release"] == data["release"]
        assert entry["component"]["reference_id"] == row["id"]
        assert all(entry[key] is False for key in ev.FLAGS)
        assert entry["facts"]["summary"] == row["summary"]
        paths = [row["path"], *row["sources"], *row["notices"]]
        if row["draft"]:
            paths.append(row["draft"])
        for related_row in row["related"]:
            paths.extend(related_row["paths"])
        for path in paths:
            assert (packed / path).resolve().is_relative_to(packed) and (packed/path).is_file()


def test_only_frozen_50_copy_can_verify_with_historical_label(packed, tmp_path, monkeypatch):
    board = json.loads((packed / "review.json").read_bytes())
    target = board["release"]
    archive = ev._archive(target)
    collected = {f.relative_to(packed).as_posix(): f.read_bytes() for f in packed.rglob("*") if f.is_file()
                 and f.relative_to(packed).as_posix() not in
                 {archive, "SHA256SUMS", "START.html", "review.json", "README.md"}}
    monkeypatch.setattr(ev, "collect", lambda *a, **kw: (board, collected.copy()))
    current = ev.build(OUT, packed, check=True, target=target)
    assert current["checked"] and current["case_release"] == target and not current["warnings"]
    if target != ev.base.receiving.UX_RELEASE:
        return
    originals = {**collected, **{k: (packed/k).read_bytes() for k in ("START.html", "review.json", "README.md")}}
    for row in board["rows"]:
        key = row["path"]
        originals[key] = ev.encode({**json.loads(originals[key]), "release": ev.VERSION})
    originals["SHA256SUMS"] = ev.checksums(originals)
    originals[archive] = ev.base.packages._archive(originals)
    legacy = tmp_path / "legacy"
    ev.write(legacy, originals, target=target)
    result = ev.build(OUT, legacy, check=True, target=target)
    assert result["zip_sha256"] == ev.LEGACY_UX_ZIP != current["zip_sha256"]
    assert result["checked"] and result["case_release"] == ev.VERSION
    assert result["legacy_case_release_mismatch"] is True and "50건" in result["warnings"][0]
    assert (legacy/archive).read_bytes() == originals[archive]
    path = board["rows"][0]["path"]
    (legacy/path).write_bytes(collected[path])
    with pytest.raises(ValueError):
        ev.build(OUT, legacy, check=True, target=target)
    mixed = {k: v for k, v in originals.items() if k not in ("SHA256SUMS", archive)}
    mixed[path] = collected[path]
    mixed["SHA256SUMS"] = ev.checksums(mixed)
    mixed[archive] = ev.base.packages._archive(mixed)
    ev.write(tmp_path/"mixed", mixed, target=target)
    with pytest.raises(ValueError):
        ev.build(OUT, tmp_path/"mixed", check=True, target=target)


def test_no_server_code_or_live_secrets_packaged(packed):
    data = json.loads((packed / "review.json").read_bytes())
    with zipfile.ZipFile(packed/ev._archive(data["release"])) as z:
        for name in z.namelist():
            assert name == "START.html" or name == "SHA256SUMS" or name.endswith((".txt", ".md", ".json"))
            body = z.read(name)
            assert all(key not in body for key in (b"/Users/", b"/private/tmp/", b"/home/",
                                                   b"BEGIN OPENSSH PRIVATE KEY", b"BEGIN PRIVATE KEY"))
            assert body == (packed/name).read_bytes()
    assert sha256((packed/"inventory.json").read_bytes()).hexdigest() == ev.REPORTS[data["release"]]


def test_three_platforms_share_two_questions_but_never_a_binary_identity(packed):
    data = json.loads((packed/"review.json").read_bytes())
    swc = [r for r in data["rows"] if r["title"] in related.SWC]
    assert len({row["sha256"] for row in swc}) == len(swc) == 3
    for entry in swc:
        assert len(entry["related"]) == related.SWC[entry["title"]][1]
        assert {r["name"] for r in entry["related"] if not r["paths"]} == set(data["rust_drafts"])
    for name, path in data["rust_drafts"].items():
        draft = (packed/path).read_text()
        assert name in draft and "SHA-256" in draft
    babel, = [r for r in data["rows"] if r["title"] == "babel-packages"]
    assert len(babel["related"]) == 129 and len({p for r in babel["related"] for p in r["paths"]}) == 27


def test_extra_file_set_is_the_exact_inventory_difference(packed):
    data = json.loads((packed/"review.json").read_bytes())
    packs = json.loads((packed/"packages.json").read_bytes())
    base = json.loads((packed/"inventory.json").read_bytes())
    expected = {p["sha256"] for p in packs["packages"]} - {r["evidence"] for r in base["components"]}
    assert {r["sha256"] for r in data["rows"] if r["topic"] == "extra"} == expected
    assert sum(len(p.get("matched_files", {})) for p in packs["packages"]) == 168
    assert sum(len(p["native_files"]) for p in packs["packages"]) == 20
    assert len(packs["unused_npm_paths"]) == 24
    assert all(set(q["included_notices"].values()) <= {p.relative_to(packed).as_posix()
               for p in (packed/"notices").iterdir()} for q in packs["packages"])
