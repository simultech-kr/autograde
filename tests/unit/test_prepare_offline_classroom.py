"""Use synthetic locked dependencies only. No registry, npm or interpreter bootstrap."""
from base64 import b64encode
from hashlib import sha256, sha512
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest

if sys.version_info < (3, 11):
    pytest.skip("transfer tool requires tomllib", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_offline_classroom as kit
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")


def locks():
    python = [f"pkg{i}-1-py3-none-any.whl" for i in range(15)]
    python.extend(["pycparser-3.11-py3-none-any.whl", "typing_extensions-1-py3-none-any.whl"])
    npm = {"": {}}

    def module(name, **spec):
        npm["node_modules/" + name] = {
            **spec, "version": "1.0.0", "resolved": f"https://registry.npmjs.org/{name}/-/demo.tgz",
            "integrity": "sha512-" + b64encode(sha512(name.encode()).digest()).decode()
        }

    for i in range(63):
        module(f"pkg{i}")
    module("@emnapi/runtime", optional=True)
    module("@img/sharp-wasm32", optional=True)
    module("@next/swc-linux-x64-musl", optional=True, os=["linux"], cpu=["x64"], libc=["musl"])
    for system, cpu, libc, swc, sharp, cffi, crypto in kit.TARGETS.values():
        python.extend([f"cffi-2.1.1-cp312-cp312-{cffi}.whl", f"cryptography-50.0.2-cp311-abi3-{crypto}.whl"])
        for name in (f"@next/swc-{swc}", f"@img/sharp-{sharp}", f"@img/sharp-libvips-{sharp}"):
            module(name, optional=True, os=[system], cpu=[cpu], libc=[libc])
    uv, requirements = [], []
    for name in python:
        digest = "sha256:" + sha256(name.encode()).hexdigest()
        uv.append('[[package]]\nwheels=[{url="https://files.pythonhosted.org/' + name + '",hash="' + digest + '"}]\n')
        requirements.append("--hash=" + digest + "\n")
    return {"uv.lock": "".join(uv).encode(), "package.json": b'{"name":"demo"}',
            "package-lock.json": json.dumps({"packages": npm}).encode(),
            "qa-requirements.txt": requirements[0].encode(), "server-requirements.txt": "".join(requirements[1:]).encode()}


def staged(tmp, target="ubuntu-amd64"):
    tmp = tmp.resolve()
    files = locks()
    args = SimpleNamespace(output=tmp / "transfer.zip", target=target, wheelhouse=tmp / "wheels",
                           npm_cache=tmp / "npm", tarballs=None, local_only=True)
    for package in kit.dependencies(files, target)[0]:
        if package.member.startswith("wheels/"):
            path = tmp / package.member
            payload = path.name.encode()
        else:
            path = tmp / package.cache_member()
            payload = package.member[4:].rsplit("/", 1)[0].encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    (args.npm_cache / ".npmrc").write_text("secret-test-value")
    (args.wheelhouse / "unrelated.whl").write_text("secret-test-value")
    return files, args


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(kit.urllib.request, "build_opener", lambda *args: pytest.fail("network"))
    monkeypatch.setattr(kit.os, "geteuid", lambda: 2000, raising=False)


@pytest.fixture
def paired(tmp_path, monkeypatch):
    files = locks()
    pairs = {}
    for label in ("R10.47", "R10.48", "R10.48.1"):
        folder = tmp_path.resolve() / label
        folder.mkdir()
        with tarfile.open(folder / kit.KIT, "w:gz") as archive:
            for name in ("release/server-requirements.txt", "web/package.json", "web/package-lock.json", "uv.lock"):
                payload = files[Path(name).name]
                item = tarfile.TarInfo("Autograde-Institution-Python/source/" + name)
                item.size = len(payload)
                item.uname = label
                archive.addfile(item, io.BytesIO(payload))
        with zipfile.ZipFile(folder / kit.RUNNER, "w") as archive:
            archive.writestr("qa-requirements.txt", files["qa-requirements.txt"])
            archive.writestr("version", label)
        if label == "R10.48.1":
            # The web patch has a new tarball, with the exact same signed-off runner.
            (folder / kit.RUNNER).write_bytes((tmp_path / "R10.48" / kit.RUNNER).read_bytes())
        pairs[label] = {name: sha256((folder / name).read_bytes()).hexdigest() for name in (kit.KIT, kit.RUNNER)}
    monkeypatch.setattr(kit, "RELEASE_PAIRS", pairs)
    monkeypatch.setattr(kit, "PINS", pairs[kit.BASELINE])
    monkeypatch.setattr(kit, "LOCK_PINS", {n: sha256(data).hexdigest() for n, data in files.items()})
    monkeypatch.setattr(kit, "MANIFEST_PINS", {
        target: sha256(kit.manifest(target, kit.dependencies(files, target)[0])).hexdigest()
        for target in kit.TARGETS
    })
    return tmp_path.resolve()


@pytest.mark.parametrize("target", list(kit.TARGETS))
def test_all_reviewed_pairs_produce_and_verify_the_same_v1_zip(paired, target):
    _, args = staged(paired, target)
    old_label, older = kit.reviewed_release(paired / "R10.47")
    new_label, newer = kit.reviewed_release(paired / "R10.48")
    patch_label, patch = kit.reviewed_release(paired / "R10.48.1")
    assert patch_label == "R10.48.1" and patch == newer
    assert kit.RELEASE_PAIRS[new_label][kit.KIT] != kit.RELEASE_PAIRS[patch_label][kit.KIT]
    assert kit.RELEASE_PAIRS[new_label][kit.RUNNER] == kit.RELEASE_PAIRS[patch_label][kit.RUNNER]
    assert (old_label, new_label) == ("R10.47", "R10.48")
    assert older == newer == kit.release_files(paired / "R10.47")
    old_zip = args.output
    first = kit.prepare(older, args)
    assert first == kit.verify(newer, old_zip) == kit.verify(patch, old_zip)
    args.output = paired / "new.zip"
    assert first == kit.prepare(newer, args) == kit.verify(older, args.output)
    assert old_zip.read_bytes() == args.output.read_bytes()
    with zipfile.ZipFile(old_zip) as archive:
        baseline = json.loads(archive.read(kit.MANIFEST))
        assert baseline["release"] == "R10.47" and baseline["originals"] == kit.RELEASE_PAIRS["R10.47"]


@pytest.mark.parametrize("name", [kit.KIT, kit.RUNNER])
def test_mixed_originals_fail_even_with_identical_locks(paired, name):
    (paired / "R10.48" / name).write_bytes((paired / "R10.47" / name).read_bytes())
    with pytest.raises(kit.Stop, match="같은 버전"):
        kit.release_files(paired / "R10.48")


@pytest.mark.parametrize("name", list(kit.LOCK_PINS))
def test_each_dependency_input_is_pinned_even_if_selection_would_be_identical(paired, name):
    kit.LOCK_PINS[name] = sha256(locks()[name] + b"\n").hexdigest()
    with pytest.raises(kit.Stop, match="의존성 파일"):
        kit.release_files(paired / "R10.48")


@pytest.mark.parametrize("target", list(kit.TARGETS))
def test_both_platform_lists_must_match_before_sharing(paired, target):
    kit.MANIFEST_PINS[target] = "0" * 64
    with pytest.raises(kit.Stop, match="장비별"):
        kit.release_files(paired / "R10.48")


@pytest.mark.parametrize("target", list(kit.TARGETS))
def test_transfer_bound_to_both_release_hashes_and_platform(tmp_path, target, monkeypatch, capsys):
    files, args = staged(tmp_path, target)
    result = kit.prepare(files, args)
    assert result == kit.verify(files, args.output)
    assert result["target"] == target and not result["production_approved"]
    assert b"secret-test-value" not in args.output.read_bytes()
    with zipfile.ZipFile(args.output) as z:
        assert len(z.infolist()) == 86
        assert json.loads(z.read(kit.MANIFEST))["originals"] == kit.PINS
        assert all("musl" not in name for name in z.namelist())
    with pytest.raises(kit.Stop):
        kit.prepare(files, args)
    monkeypatch.setattr(kit, "host", lambda: target)
    monkeypatch.setattr(kit, "probe", lambda *a: None)
    cache = args.output.parent / "offline host"
    kit.activate(files, args.output, cache)
    assert len(list((cache / "wheels").iterdir())) == 17
    assert len([f for f in (cache / "npm").rglob("*") if f.is_file()]) == 68
    assert json.loads((cache / "verified.json").read_text()) == result
    out = capsys.readouterr().out
    assert "PIP_NO_INDEX=1" in out and "offline%20host" in out and "npm_config_offline=true" in out
    with pytest.raises(kit.Stop):
        kit.activate(files, args.output, cache)
    assert (cache / "verified.json").is_file()


@pytest.mark.parametrize("issue", ["symlink", "hardlink", "missing", "wrong"])
def test_no_fallback_or_partial_output(tmp_path, issue):
    files, args = staged(tmp_path)
    item = args.output.parent / kit.dependencies(files, args.target)[0][0].cache_member()
    original = item.rename(args.output.parent / "original")
    if issue == "symlink":
        item.symlink_to(original)
    elif issue == "hardlink":
        item.hardlink_to(original)
    elif issue == "wrong":
        item.write_bytes(b"wrong tar")
    with pytest.raises(kit.Stop):
        kit.prepare(files, args)
    assert original.read_bytes() and not args.output.exists()


@pytest.mark.parametrize("issue", ["manifest", "extra", "wheel", "target", "probe"])
def test_altered_or_unsuitable_bundle_cannot_leave_cache(tmp_path, monkeypatch, issue):
    files, args = staged(tmp_path)
    kit.prepare(files, args)
    tampered = args.output.with_name("input.zip")
    with zipfile.ZipFile(args.output) as src, zipfile.ZipFile(tampered, "w") as dst:
        for name in src.namelist():
            invalid = issue == "manifest" and name == kit.MANIFEST or issue == "wheel" and name.endswith(".whl")
            kit.write_member(dst, name, b"changed" if invalid else src.read(name))
        if issue == "extra":
            kit.write_member(dst, "../extra", b"secret")
    cache = args.output.parent / "activated"
    monkeypatch.setattr(kit, "host", lambda: "macos-arm64" if issue == "target" else args.target)

    def fail(*args):
        assert issue == "probe"
        raise kit.Stop("offline install failed")

    monkeypatch.setattr(kit, "probe", fail)
    with pytest.raises(kit.Stop):
        kit.activate(files, tampered, cache)
    assert not cache.exists() and not (cache.parent / "extra").exists()


@pytest.mark.parametrize("target", list(kit.TARGETS))
@pytest.mark.parametrize("missing", ["", "@next/swc-", "@img/sharp-libvips-", "@img/sharp-linux-", "@img/sharp-darwin-"])
def test_probe_rejects_pruned_native_modules_and_accepts_pruned_wasm(tmp_path, monkeypatch, target, missing):
    files = locks()
    _, modules = kit.dependencies(files, target)
    calls = []
    monkeypatch.setenv("NPM_TOKEN", "secret-test-value")

    def pretend(argv, env, work, name):
        calls.append(argv)
        assert env["HOME"] == str(work) and "NPM_TOKEN" not in env
        assert env["PIP_NO_INDEX"] == "1" and env["npm_config_offline"] == "true"
        if argv[0] == "npm":
            for entry in modules:
                if entry in kit.WASM_ONLY or missing and missing in entry:
                    continue
                path = work / entry
                path.mkdir(parents=True)
                (path / "package.json").write_text('{"version": "1.0.0"}')

    monkeypatch.setattr(kit, "command", pretend)
    if missing and any(missing in name for name in modules):
        with pytest.raises(kit.Stop, match="npm"):
            kit.probe(files, target, tmp_path / "cache", tmp_path)
    else:
        kit.probe(files, target, tmp_path / "cache", tmp_path)
        assert any("--require-hashes" in call for call in calls)
        assert any("--offline" in call and "--include=optional" in call for call in calls)
        assert "sharp.node" in calls[-1][-1] and "@next/swc" in calls[-1][-1]


def test_original_hash_guard_and_registry_restriction(tmp_path):
    (tmp_path / kit.KIT).write_bytes(b"unapproved")
    with pytest.raises(kit.Stop, match="SHA-256"):
        kit.release_files(tmp_path.resolve())
    for url in ("http://registry.npmjs.org/dep", "https://external.invalid/dep", "https://token@registry.npmjs.org/dep"):
        with pytest.raises(kit.Stop):
            kit.fetch(kit.Package("dep", url, "", "sha512"))
