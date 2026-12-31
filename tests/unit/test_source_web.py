"""The release web test must not reuse user state, weak integrity values or partial TAP runs."""
from base64 import b64encode
from hashlib import sha512
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("Source bundle path checks require POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("receipt_web", ROOT / "tests/isolated/check_source_web.py")
trial = module_from_spec(SPEC)
SPEC.loader.exec_module(trial)

TAP = b"# tests 573\n# pass 573\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"


@pytest.mark.parametrize("change", [b"# skipped 1", b"# fail 1", b"# todo 2", b"# cancelled 1", b"# pass 572",
                                     b"# tests 0", b"", b"# tests 573\n# tests 573"])
def test_partial_test_run_is_never_reported_as_passed(change):
    assert trial._summary(TAP)["pass"] == 573
    key = change.split()[1] if change else b"pass"
    broken = b"\n".join(change if key in row else row for row in TAP.splitlines()) + b"\n"
    with pytest.raises(ValueError):
        trial._summary(broken)


def _fixture(cache):
    raw = b"reviewed dependency"
    pin = sha512(raw)
    digest = pin.hexdigest()
    path = Path("_cacache/content-v2/sha512") / digest[:2] / digest[2:4] / digest[4:]
    (cache / path).parent.mkdir(parents=True)
    (cache / path).write_bytes(raw)
    item = dict(resolved="https://registry.npmjs.org/package.tgz", integrity="sha512-" + b64encode(pin.digest()).decode())
    return path, dict(lockfileVersion=3, packages={"node_modules/one": item})


def test_cache_only_uses_matching_platform_content(tmp_path):
    root = tmp_path.resolve()
    source, private = root / "cache", root / "private"
    path, lock = _fixture(source)
    (source / ".npmrc").write_text("private")
    lock["packages"]["linux-only"] = dict(os=["linux"], optional=True)
    lock["packages"]["intel-only"] = dict(cpu=["x64"], optional=True)
    lock["packages"]["same"] = lock["packages"]["node_modules/one"]
    report = trial._stage_cache(source, private, lock)
    assert report["sha512_blobs"] == 1
    assert [file for file in private.rglob("*") if file.is_file()] == [private / path]
    assert (private / path).read_bytes() == (source / path).read_bytes()
    assert not (private / path).samefile(source / path)


@pytest.mark.parametrize("change", [dict(os=["linux"]), dict(cpu=["x64"]), dict(link=True), dict(integrity="sha1-AA=="),
                                     dict(resolved="file:///tmp/x"), dict(resolved="https://registry.npmjs.org.elsewhere/x")])
def test_deny_unlocked_or_unsupported_dependencies(change, tmp_path):
    _, lock = _fixture(tmp_path)
    lock["packages"]["node_modules/one"].update(change)
    with pytest.raises(ValueError):
        trial._blobs(lock)


@pytest.mark.parametrize("mode", ("corrupt", "symlink", "hardlink"))
def test_reject_corrupted_or_aliased_blobs(mode, tmp_path):
    root = tmp_path.resolve()
    path, lock = _fixture(root / "cache")
    actual = root / "cache" / path
    if mode == "corrupt":
        actual.write_bytes(b"corrupt")
    else:
        original = actual.rename(root / "outside")
        (actual.symlink_to if mode == "symlink" else actual.hardlink_to)(original)
    with pytest.raises(ValueError):
        trial._stage_cache(root / "cache", root / "stage", lock)
    assert not (root / "stage").exists()


def test_existing_or_linked_inputs_never_become_a_work_tree(tmp_path):
    source = tmp_path.resolve()
    bundle = source / "nonempty"
    bundle.write_bytes(b"package")
    node = source / "node"
    node.write_bytes(b"exe")
    cache = source / "npm"
    cache.mkdir()
    candidate = source / "new"
    with pytest.raises(ValueError):
        trial._paths(bundle, node, cache, candidate)
    with pytest.raises(ValueError):
        trial._paths(bundle, node, cache, ROOT / "web" / "new")
    link = source / "alias"
    link.symlink_to(bundle)
    with pytest.raises(ValueError):
        trial._paths(link, node, cache, ROOT / "build" / "new-output")
    assert not candidate.exists()
