"""Offline appendix. Synthetic corruption must be detected without any network access."""
from hashlib import sha1, sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

import pytest


@pytest.fixture
def board(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_semester_notice_board
    return build_semester_notice_board


def test_public_step_uses_only_pinned_domains_and_new_destination(board, tmp_path, monkeypatch):
    assert len(board.SOURCES) == 20
    output = tmp_path.resolve() / "inputs"
    seen = []

    def call(args, **kwargs):
        assert args[:4] == ["/usr/bin/curl", "-q", "--proto", "=https"]
        assert re.fullmatch(r"https://(api.github.com|raw.githubusercontent.com|index.crates.io|"
                            r"static.crates.io|registry.npmjs.org|www.apache.org)/[a-zA-Z0-9._/@%?=-]+", args[-1])
        assert "--location" not in args and "-L" not in args
        seen.append(args[-1])
        return board.subprocess.CompletedProcess(args, 0, stdout=b"fixture")

    monkeypatch.setattr(board.subprocess, "run", call)
    board.fetch_sources(output)
    assert set(seen) == set(board.SOURCES.values())
    with pytest.raises(ValueError):
        board.fetch_sources(output)
    assert len(seen) == 20
    assert {p.name for p in output.iterdir()} == set(board.SOURCES)


def test_fetch_failure_preserves_existing_data(board, tmp_path, monkeypatch):
    path = tmp_path.resolve()
    sentinel = path / "keep"
    sentinel.write_bytes(b"keep")

    def fail(*_, **kwargs):
        raise board.subprocess.TimeoutExpired("curl", 50)

    monkeypatch.setattr(board.subprocess, "run", fail)
    with pytest.raises(board.subprocess.TimeoutExpired):
        board.fetch_sources(path / "inputs")
    assert list(path.iterdir()) == [sentinel]


def test_supplement_never_replaces_original_or_writes_unsafe_paths(board, tmp_path):
    root = tmp_path.resolve()
    output = root / "notes"
    for name in ("../unsafe", "a//index", "review/./a", "/tmp/write", r"review\file"):
        with pytest.raises(ValueError):
            board._package(output, {name: b"fixture"})
        assert not list(root.iterdir())
    digest = board._package(output, {"review/README.txt": b"alpha"})
    original = output / (board.FOLDER + ".zip")
    with pytest.raises(ValueError):
        board._package(output, {"review/README.txt": b"beta"})
    assert sha256(original.read_bytes()).hexdigest() == digest
    with ZipFile(original) as archive:
        assert archive.read(board.FOLDER + "/review/README.txt") == b"alpha"
        assert len(archive.namelist()) == 2
    with pytest.raises(ValueError):
        board._review(original.read_bytes())


@pytest.mark.parametrize("names", [[], ["a", "a"], ["b"], ["a", "b"]])
def test_each_original_entry_must_be_accounted_for_once(board, names):
    with pytest.raises(ValueError):
        board._order([{"location": name} for name in names], ["a"], "우선 검토", "P")


def test_board_cannot_claim_approval_or_embed_markup(board):
    with pytest.raises(ValueError):
        board.render(dict(production_approved=True))
    raw = board.render(dict(production_approved=False, name="</script><img src=x>"))
    assert b"</script><img" not in raw and rb"\u003c/script\u003e" in raw
    assert b"@SCRIPT@" not in raw and b"@DATA@" not in raw


@pytest.mark.parametrize("fault", ["", "head", "truncated", "extra", "hash", "notice", "different_file"])
def test_git_tree_matches_actual_installed_blobs(board, fault):
    raw = b"{}"
    oid = sha1(b"blob 2\0{}", usedforsecurity=False).hexdigest()
    head = "a" * 40
    tree = dict(sha=head, truncated=False, tree=[dict(type="blob", path="package.json", sha=oid)])
    installed = {"package.json": raw, ".npmignore": b""}
    if not fault:
        result = board.registry._tree_check(tree, installed, head, [".npmignore"])
        assert result == dict(matched_blobs={"package.json": oid}, outside_tree=[".npmignore"], root_notice_file=False)
        return
    if fault == "head":
        tree["sha"] = "wrong"
    if fault == "truncated":
        tree["truncated"] = True
    if fault == "extra":
        installed[".other"] = b"extra"
    if fault == "hash":
        tree["tree"][0]["sha"] = "wrong"
    if fault == "notice":
        tree["tree"].append(dict(type="blob", path="LICENSE.md", sha=oid))
    if fault == "different_file":
        installed["package.json"] = b"[]"
    with pytest.raises(ValueError):
        board.registry._tree_check(tree, installed, head, [".npmignore"])


@pytest.mark.parametrize("fault", ["", "bytes", "version", "githead", "integrity", "archive"])
def test_registry_dist_and_head_require_independent_proof(board, monkeypatch, fault):
    reg = board.registry
    row = {"name": "boolbase", "version": "1.0.0"}
    installed = {"package.json": json.dumps(row).encode()}
    source = "https://registry.npmjs.org/boolbase/-/boolbase-1.0.0.tgz"
    candidate = "b" * 40
    dist = dict(tarball=source, integrity="sha512-test")
    origin = dict(**row, url=source, integrity="sha1-old sha512-test", repository_check=dict(commit=candidate),
                  notices=[dict(path="https://example.invalid/" + candidate + "/LICENSE")])
    pkg = dict(**row, dist=dist, _maintainers=["private@example.invalid"])
    if fault == "version":
        pkg["version"] = "later"
    if fault == "githead":
        pkg["gitHead"] = candidate
    if fault == "integrity":
        dist["integrity"] = "sha512-tes"
    if fault == "archive":
        dist["tarball"] = source + ".other"
    raw = json.dumps(pkg).encode()
    monkeypatch.setitem(reg.REGISTRY, ("boolbase", "1.0.0"), sha256(raw).hexdigest())

    def check():
        return reg._registration(row, origin, lambda _: raw + (b" " if fault == "bytes" else b""), installed)

    if not fault:
        proof = check()
        assert proof["registry_git_head"] is None and "private@" not in str(proof)
        assert proof["notice_candidate"] == candidate and proof["approved_for_production"] is False
    else:
        with pytest.raises(ValueError):
            check()


@pytest.mark.parametrize("fault", ["", "legacy", "notice", "wrong_name", "direct_license"])
def test_older_array_needs_original_package_and_local_attribution(board, fault):
    base = "Contents/Resources/editor/app/node_modules/ssh2/"
    path = base + "package.json"
    text = b"Brian White\nPermission is hereby granted\nTHE SOFTWARE IS PROVIDED"
    item = dict(name="ssh2", version="1.17.0", licenses=[{"type": "MIT"}])
    row = dict(name="ssh2", version="1.17.0", location=path, links=[(base + "LICENSE", "notices/LICENSE")],
               label="NOASSERTION")
    if fault == "legacy":
        item["licenses"][0]["type"] = "other"
    if fault == "wrong_name":
        item["name"] = "something-else"
    if fault == "direct_license":
        item["license"] = "unrelated"

    def read(source, member):
        if member == path:
            return json.dumps(item).encode()
        return text + (b" " if fault == "notice" and source == "ide" else b"")

    if not fault:
        assert board.declarations._package(row, read)[0] == "이전 형식 선언"
    else:
        with pytest.raises(ValueError):
            board.declarations._package(row, read)


def test_real_offline_review_when_trial_is_available(board, tmp_path):
    base = Path(__file__).resolve().parents[2] / "build/python-class-demo"
    trial = base / "semester-institution-r1019"
    cache = trial / "qa/review-work"
    ide = base / "python-handoff-037/mac/Autograde IDE.app.zip"
    review = trial / "delivery/institution" / (board.REVIEW + ".zip")
    if not all(p.exists() for p in (ide, review, cache)):
        pytest.skip("Requires the locally pinned Mac trial and public comparison material")
    target = tmp_path.resolve() / "new"
    result = board.build(review, ide, cache, target)
    assert result["checks"] == 36 and result["production_approved"] is False
    assert result["board_sha256"] == "7d9643cfc608e40c5d4fe00ab7c48d87a4f8778049b9165e55c06519ff1667ed"
    folder = target / board.FOLDER
    notes = json.loads((folder / "notes.json").read_bytes())
    assert len({r["location"] for r in notes["rows"]}) == 36
    assert notes["categories"]["게시 커밋 대조"] == 3 and notes["categories"]["게시 커밋 미기재"] == 8
    assert len(list((folder / "evidence").iterdir())) == 11
    assert "node-maintainer" in (folder / "evidence/orogene.json").read_text()
    assert not any(p.name.endswith((".wasm", ".crate", ".js", ".node", ".tgz")) for p in folder.rglob("*"))
