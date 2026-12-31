"""Synthetic offline wheels, no pip invocation, imports or extracted files."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts.classroom55.wheel_graph import resolve


def _wheel(name, depends=(), provides=(), *, version="1", tag="py3-none-any",
           header="", python=">=3.10", folder=None):
    path = folder or name.replace("-", "_") + "-" + version
    meta = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}", f"Requires-Python: {python}"]
    meta.extend("Provides-Extra: " + e for e in provides)
    meta.extend("Requires-Dist: " + dep for dep in depends)
    data = BytesIO()
    with ZipFile(data, "w") as wheel:
        wheel.writestr(path + ".dist-info/METADATA", "\n".join(meta) + "\n" + header + "\n")
        wheel.writestr(path + ".dist-info/WHEEL", "Wheel-Version: 1.0\nTag: " + tag + "\n")
        wheel.writestr(name + ".py", "raise RuntimeError('must never import a wheel')\n")
    return data.getvalue()


def _server(*deps):
    return _wheel("school-autograde", deps, ("server", "google"), version="0.1.0")


def _inputs(server, packages):
    refs = {sha256(server).hexdigest(): "root"}
    lock, wheels = [], {}
    for name, data in packages.items():
        digest = sha256(data).hexdigest()
        lock.append(f"{name}==1 --hash=sha256:{digest}\n")
        wheels[f"wheels/{name.replace('-', '_')}-1-py3-none-any.whl"] = data
        refs[digest] = "ref-" + name
    return dict(requirements="".join(lock).encode(), server=server, wheels=wheels, refs=refs)


@pytest.mark.parametrize("edition", ["google", "standard"])
def test_late_extra_activation_reaches_declared_dependencies_and_stops_on_cycle(edition):
    server = _server("shared", "listener; extra == 'server'", "auth[requests]; extra == 'google'")
    packages = dict(listener=_wheel("listener"), shared=_wheel(
        "shared", ["feature>=1,<2; extra == 'optional'"], ["optional"]))
    if edition == "google":
        packages.update(auth=_wheel("auth", ["shared[optional]; extra == 'requests'"], ["requests"]),
                        feature=_wheel("feature", ["shared[optional]"]))
    args = _inputs(server, packages)
    args["requirements"] += b"feature==0 ; python_full_version < '3.11' --hash=sha256:" + b"0"*64 + b"\n"
    result = resolve(edition + "/ubuntu-amd64", **args)
    assert result["root"] == "root"
    edges = result["edges"]
    assert set(edges) == set(args["refs"].values())
    assert edges["ref-listener"] == []
    assert result["counts"]["inactive_requirements"] == 1
    if edition == "google":
        assert edges["root"] == ["ref-auth", "ref-listener", "ref-shared"]
        assert edges["ref-auth"] == edges["ref-feature"] == ["ref-shared"]
        assert edges["ref-shared"] == ["ref-feature"]
        assert result["counts"]["inactive_markers"] == 0
    else:
        assert edges["root"] == ["ref-listener", "ref-shared"] and not edges["ref-shared"]
        assert result["counts"]["inactive_markers"] == 2
    assert len(result["excluded"]) == 1 + result["counts"]["inactive_markers"]
    assert result["counts"]["active_wheels"] == len(packages)


@pytest.mark.parametrize("target,system,cpu,tag", [
    ("macos-arm64", "darwin", "arm64", "cp312-cp312-macosx_11_0_arm64"),
    ("ubuntu-arm64", "linux", "aarch64", "cp312-cp312-manylinux2014_aarch64"),
    ("ubuntu-amd64", "linux", "x86_64", "cp311-abi3-manylinux_2_34_x86_64"),
])
def test_target_specific_tags_and_markers_not_the_host(target, system, cpu, tag):
    req = f"platform_machine == '{cpu}' and sys_platform == '{system}' and python_version == '3.12'"
    server = _server("native_dep>=1; " + req, "missing; platform_python_implementation == 'PyPy'")
    raw = _wheel("native-dep", tag=tag)
    digest = sha256(raw).hexdigest()
    refs = {digest: "native", sha256(server).hexdigest(): "app"}
    lock = f"Native-Dep==1 ; {req} \\\n --hash=sha256:{'f'*64} \\\n --hash=sha256:{digest}\n   # via school-autograde\n"
    wheels = {f"wheels/native_dep-1-{tag}.whl": raw}
    result = resolve("standard/" + target, lock.encode(), server, wheels, refs)
    assert result["edges"] == {"app": ["native"], "native": []}
    assert result["excluded"] == [dict(source="app", requirement="missing; platform_python_implementation == 'PyPy'",
                                       reason="inactive-metadata-marker")]
    wrong = "macos-arm64" if system == "linux" else "ubuntu-amd64"
    with pytest.raises(ValueError, match="platform"):
        resolve("standard/" + wrong, lock.encode(), server, wheels, refs)


@pytest.mark.parametrize("change", [
    "lock_version", "lock_hash", "no_hash", "repeated_pin", "missing_wheel", "bad_member", "no_member",
    "different_name", "different_tag", "missing_ref", "reused_ref", "extra_wheel", "corrupt_zip",
])
def test_rejects_lock_archive_and_reference_mismatches(change):
    args = _inputs(_server("dep"), dict(dep=_wheel("dep")))
    lock, wheels, refs = args["requirements"], args["wheels"], args["refs"]
    path, = wheels
    if change == "lock_version":
        args["requirements"] = lock.replace(b"==1", b"==2")
    elif change == "lock_hash":
        args["requirements"] = b"dep==1 --hash=sha256:" + b"0"*64
    elif change == "no_hash":
        args["requirements"] = b"dep==1"
    elif change == "repeated_pin":
        args["requirements"] += lock
    elif change == "missing_wheel":
        wheels.clear()
    elif change == "bad_member":
        wheels["wheels/../dep-1-py3-none-any.whl"] = wheels.pop(path)
    elif change == "no_member":
        args["requirements"] = b"# empty\n"
    elif change == "different_name":
        wheels[path.replace("dep-", "alt-")] = wheels.pop(path)
    elif change == "different_tag":
        wheels[path.replace("py3", "py2")] = wheels.pop(path)
    elif change == "missing_ref":
        refs.pop(sha256(args["server"]).hexdigest())
    elif change == "reused_ref":
        refs[sha256(wheels[path]).hexdigest()] = "root"
    elif change == "extra_wheel":
        args = _inputs(_server("dep"), dict(dep=_wheel("dep"), unused=_wheel("unused")))
    elif change == "corrupt_zip":
        args = _inputs(_server("dep"), dict(dep=b"not a wheel"))
    with pytest.raises(ValueError):
        resolve("standard/ubuntu-amd64", **args)


@pytest.mark.parametrize("dependency,metadata", [
    ("absent", {}), ("dep>=2", {}), ("dep[unknown]", {}), ("dep @ https://example.invalid/dep.whl", {}),
    ("dep", {"header": "Name: dep\n"}), ("dep", {"version": "2"}), ("dep", {"python": "<3.12"}),
    ("dep", {"folder": "wrong-1"}), ("dep", {"depends": ["hidden-missing"]}),
    ("dep", {"depends": ["unknown; platform_release == 'test'"]}),
])
def test_rejects_unverified_metadata_and_unresolved_dependencies(dependency, metadata):
    args = _inputs(_server(dependency), dict(dep=_wheel("dep", **metadata)))
    with pytest.raises(ValueError):
        resolve("standard/ubuntu-amd64", **args)
