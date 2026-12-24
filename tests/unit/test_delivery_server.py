"""Synthetic archives for the offline institutional installation inventory."""
from base64 import b64encode
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile
import zipfile

import pytest


KIT = "Autograde-Institution-Python"
APP = "school_autograde-0.1.0-py3-none-any.whl"
PY = "offline/demo_lib-3.2-py3-none-any.whl"


def sha(data):
    return sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj).encode()


def zipped(files, method=zipfile.ZIP_STORED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=method) as archive:
        for path, raw in files.items():
            archive.writestr(path, raw)
    return buf.getvalue()


def checksums(files):
    return "".join(f"{sha(raw)}  {path}\n" for path, raw in files.items()).encode()


def npm(name, **kwargs):
    return dict(version="1.0.0", integrity="sha512-" + b64encode(b"a" * 64).decode(), license="MIT",
                resolved=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-1.0.0.tgz", **kwargs)


def kits(change=None):
    payload = {"school_autograde-0.1.0.dist-info/METADATA": b"Name: school-autograde\nVersion: 0.1.0\n",
               "autograde/__init__.py": b"",
               "autograde/app.py": b"raise RuntimeError('do not import')"}
    wheels = {APP: zipped(payload), PY: zipped({"demo_lib-3.2.dist-info/METADATA": b"Name: demo_lib\nVersion: 3.2\n"})}
    wheels["KIT-SHA256.json"] = encode({path: sha(value) for path, value in wheels.items()})
    presenter = zipped({"server/" + k: v for k, v in wheels.items()})
    if change == "app":
        payload["autograde/app.py"] += b"\n"
    if change == "absent":
        del payload["autograde/__init__.py"]
    wheel = zipped(payload, zipfile.ZIP_DEFLATED)
    assert sha(wheel) != sha(wheels[APP])

    dependency = "3.4" if change == "version" else "3.2"
    digest = "e" * 64 if change == "hash" else sha(wheels[PY])
    requirements = (f"demo-lib==3.1 ; python_full_version < '3.11' --hash=sha256:{'f' * 64}\n"
                    f"demo-lib=={dependency} ; python_full_version >= '3.11' \\\n"
                    f"    --hash=sha256:{digest}\n    # via school-autograde\n").encode()
    project = {"dependencies": {"@example/web": "1.0.0"}, "devDependencies": {"tool": "1.0.0"}}
    packages = {"": project, "node_modules/@example/web": npm("@example/web"),
                "node_modules/tool": npm("tool", dev=True),
                "node_modules/tool/node_modules/other": npm("other", optional=True)}
    if change == "integrity":
        packages["node_modules/tool"]["integrity"] = "sha512-malformed"
    if change == "direct":
        del packages["node_modules/tool"]
    if change == "registry":
        packages["node_modules/tool"]["resolved"] = "file:///private/local"
    if change == "path":
        packages["node_modules/../outside"] = npm("outside")
    sources = {"web/package-lock.json": encode({"lockfileVersion": 3, "packages": packages}),
               "web/package.json": encode(project), "release/" + APP: wheel,
               "release/server-requirements.txt": requirements}
    manifest = {key: sha(raw) for key, raw in sources.items()}
    if change == "manifest":
        del manifest["web/package-lock.json"]
    release = dict(schema="autograde.python-installation.v1", source_commit="4" * 40, modified=True,
                   trial=True, production_approved=change == "approval", source_files=len(manifest),
                   manifest_sha256=sha(encode(manifest)), wheel_sha256=sha(wheel), requirements_sha256=sha(requirements))
    if change == "receipt":
        release["wheel_sha256"] = sha(wheels[APP])
    if change == "extra":
        release["host"] = "private-host"
    files = {"source/" + k: value for k, value in sources.items()}
    files.update({"source/.autograde-source-manifest.json": encode(manifest), "RELEASE.json": encode(release),
                  "START-HERE.md": b"instructions"})
    files["SHA256SUMS"] = checksums(files)
    if change == "sums":
        files["START-HERE.md"] = b"changed"
    stream = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=stream) as tar:
        for name, raw in files.items():
            entry = tarfile.TarInfo(KIT + "/" + name)
            entry.size = len(raw)
            tar.addfile(entry, io.BytesIO(raw))
        if change in ("link", "escape", "duplicate"):
            entry = tarfile.TarInfo(KIT + ("/../secret" if change == "escape" else "/RELEASE.json"))
            if change == "link":
                entry.name, entry.type, entry.linkname = KIT + "/link", tarfile.SYMTYPE, "elsewhere"
            tar.addfile(entry)
    body = stream.getvalue() + (b"trailing" if change == "trailing" else b"")
    data = {KIT + ".tar.gz": body}
    data["SHA256SUMS"] = checksums(data)
    if change == "outer":
        data[KIT + ".tar.gz"] = b"changed"
    return zipped(data), presenter


@pytest.fixture
def inspect(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from delivery_server import inspect_server
    from delivery_wheels import inspect_wheels

    def read(change=None):
        inst, teacher = kits(change)
        with zipfile.ZipFile(io.BytesIO(inst)) as archive, zipfile.ZipFile(io.BytesIO(teacher)) as offline:
            wheels, _ = inspect_wheels(offline)
            if change == "stale":
                wheels["components"][0]["sha256"] = "a" * 64
            return inspect_server(archive, offline, wheels)
    return read


def test_two_different_wheel_archives_with_identical_files_and_platform_specific_locks(inspect):
    result = inspect()
    assert result["app_payload_identical"] and not result["release"]["production_approved"]
    assert result["requirements_sha256"] == result["release"]["requirements_sha256"]
    assert result["python"] == [
        dict(name="demo-lib", version="3.1", marker="python_full_version < '3.11'", matched_wheel=False),
        dict(name="demo-lib", version="3.2", marker="python_full_version >= '3.11'", matched_wheel=True),
    ]
    assert [(row["name"], row["direct"], row["dev"], row["optional"]) for row in result["web"]] == [
        ("@example/web", True, False, False), ("tool", True, True, False), ("other", False, False, True)]
    assert "https://" not in json.dumps(result) and "do not import" not in json.dumps(result)


@pytest.mark.parametrize("change", ["app", "absent", "version", "hash", "integrity", "direct", "registry", "path",
                                    "manifest", "approval", "receipt", "extra", "sums", "outer", "link",
                                    "escape", "duplicate", "trailing", "stale"])
def test_inconsistent_or_malformed_delivery_is_rejected(inspect, change):
    with pytest.raises(ValueError):
        inspect(change)
