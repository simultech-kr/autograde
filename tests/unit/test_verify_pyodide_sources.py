"""Source comparison proof without public network access or real install archives."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import verify_pyodide_sources as proof
finally:
    sys.path.pop(0)


@pytest.fixture
def case(tmp_path, monkeypatch):
    handoff = (tmp_path / "kit").resolve()
    handoff.mkdir()
    paths = [f"lib/builtins/{n}.c" for n in range(14)]
    libc = {"VERSION": "v", "COPYRIGHT": "c", "header": "x"}
    crt = {"LICENSE.TXT": "l", **dict.fromkeys(paths, "id"), "lib/builtins/extra.inc": "z"}
    trees = dict(sdk_musl={**libc, "patch": "p"}, musl={**libc, "header": "y"}, musl_fork=libc,
                 sdk_builtins=crt, crt_fork=dict(crt), crt={**crt, "lib/builtins/extra.inc": "original"})
    monkeypatch.setattr(proof, "PINS", {k: proof.lab._digest(proof.sdk._encode(v)) for k, v in trees.items()})
    texts = {}
    for key in ("stackframe.txt", "musl.txt", "compiler-rt.txt"):
        blob = key.encode()
        texts["notices/" + key] = blob
        monkeypatch.setitem(proof.lab.REFS, key, (key, proof.lab._digest(blob)))
    revision = {"distribution": [{"name": "test-kit"}], "upstream": {"files": proof.lab.FILES}, "pyodide": "0.27.7"}
    monkeypatch.setattr(proof.runtime, "inspect", lambda *_: (revision, texts))
    monkeypatch.setattr(proof.runtime, "_read", lambda *_: b"reviewed kit")
    monkeypatch.setattr(proof.sdk, "_markers", lambda _: paths)
    monkeypatch.setattr(proof, "collect", lambda: trees)
    monkeypatch.setattr(proof.lab, "_fetch", lambda _: pytest.fail("network"))
    return (handoff, "R10.49.6", tmp_path / "report"), trees, paths, texts


def test_offline_comparison_does_not_conflate_readme_fork_and_build(case, monkeypatch):
    args, _, _, _ = case
    result = proof.run(*args, online=True)
    monkeypatch.setattr(proof, "collect", lambda: pytest.fail("collector called"))
    assert result == proof.run(*args)
    crt = result["compiler_rt"]
    assert (crt["readme_version"], crt["update_base"]) == ("17.0.4", "18.1.2")
    assert crt["base"]["changed"] == ["lib/builtins/extra.inc"]
    assert crt["fork"]["matching"] == 15
    assert result["musl"]["fork"]["sdk_only"] == ["patch"]
    assert all(result[key] is False for key in ("independent_binary_versions_confirmed",
               "publisher_verified", "production_approved", "license_review_complete"))
    assert str(args[0]) not in json.dumps(result)
    with pytest.raises(ValueError):
        proof.run(*args, online=True)


@pytest.mark.parametrize("bad", ["report", "files", "unexpected", "notice", "swapped", "symlink"])
def test_changed_evidence_and_handoff_refused(case, bad, monkeypatch):
    args, _, _, texts = case
    proof.run(*args, online=True)
    folder = args[2]
    if bad == "report":
        path = folder / proof.REPORT
        path.write_bytes(path.read_bytes().replace(b"false", b"true"))
    elif bad == "files":
        path = folder / proof.INVENTORY
        path.write_bytes(path.read_bytes().replace(b"original", b"modified"))
    elif bad == "unexpected":
        (folder / "other").write_bytes(b"?")
    elif bad == "notice":
        texts["notices/musl.txt"] = b"altered"
    elif bad == "swapped":
        args = args[0], "R10.49.5", args[2]
    else:
        real = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda p: p == folder / proof.REPORT or real(p))
    with pytest.raises(ValueError):
        proof.run(*args)


@pytest.mark.parametrize("bad", ["crt_notice", "musl_notice", "missing", "duplicate", "fork_change"])
def test_unsupported_claims_are_rejected(case, bad):
    _, trees, paths, _ = case
    if bad == "crt_notice":
        trees["crt_fork"]["LICENSE.TXT"] = "changed"
    elif bad == "musl_notice":
        trees["musl_fork"]["COPYRIGHT"] = "changed"
    elif bad == "missing":
        del trees["crt"][paths[0]]
    elif bad == "duplicate":
        paths[0] = paths[1]
    else:
        trees["crt_fork"][paths[3]] = "different"
    with pytest.raises(ValueError):
        proof.compare(trees, paths)


@pytest.mark.parametrize("bad", ["truncated", "revision", "duplicate"])
def test_exact_git_tree_required(bad):
    data = dict(sha="abc", truncated=False, tree=[dict(path="abc")])
    if bad == "truncated":
        data["truncated"] = True
    elif bad == "revision":
        data["sha"] = "other"
    else:
        data["tree"] *= 2
    with pytest.raises(ValueError):
        proof._tree(json.dumps(data), "abc")


def test_handoff_and_evidence_must_not_overlap(case):
    (root, release, _), *_ = case
    with pytest.raises(ValueError):
        proof.run(root, release, root / "report", online=True)


def test_new_distribution_reuses_only_verified_trees(case, monkeypatch):
    (root, release, old), *_ = case
    proof.run(root, release, old, online=True)
    monkeypatch.setattr(proof, "collect", lambda: pytest.fail("unexpected network"))
    new = old.parent / "new"
    source = old / proof.INVENTORY
    report = proof.run(root, "R10.49.7", new, reuse=source)
    assert report["release"] == "R10.49.7" and report == proof.run(root, "R10.49.7", new)
    assert (new / proof.INVENTORY).read_bytes() == source.read_bytes()
    assert (new / proof.REPORT).read_bytes() != (old / proof.REPORT).read_bytes()
    with pytest.raises(ValueError):
        proof.run(root, release, new, reuse=source)
    source.write_bytes(b"{}")
    with pytest.raises(ValueError):
        proof.run(root, release, old.parent / "refuse", reuse=source)
    assert not (old.parent / "refuse").exists()
