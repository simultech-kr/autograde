"""The Mac trial notice inventory must describe the payload, not build-host tools."""
from base64 import urlsafe_b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_python_notices as notices
finally:
    sys.path.pop(0)


def packed(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return stream.getvalue()


def wheel(name, version="1.0", *, extra=None, text=b"own notice", metadata="", tamper=False):
    base = name.replace("-", "_") + "-" + version + ".dist-info/"
    members = {
        base + "METADATA": (f"Name: {name}\nVersion: {version}\nLicense-Expression: MIT\n"
                            f"License-File: LICENSE\n{metadata}").encode(),
        base + "licenses/LICENSE": text, **(extra or {}),
    }
    record = base + "RECORD"
    rows = [(f"{path},sha256={urlsafe_b64encode(sha256(value).digest()).decode().rstrip('=')},{len(value)}\n")
            for path, value in members.items()]
    members[record] = ("".join(rows) + record + ",,\n").encode()
    if tamper:
        members[base + "licenses/LICENSE"] = b"after RECORD"
    return packed(members)


def browser(node=b"node"):
    extra = {"playwright/driver/node": node, "playwright/driver/LICENSE": b"node license",
             "playwright/driver/package/package.json": json.dumps({
                 "name": "playwright-core", "version": "1.66.0", "license": "Apache-2.0"}).encode()}
    for path in ("LICENSE", "NOTICE", "ThirdPartyNotices.txt", "lib/utilsBundle.js.LICENSE",
                 "lib/serverRegistry.js.LICENSE", "lib/webp_codec.LICENSE"):
        extra["playwright/driver/package/" + path] = path.encode()
    return wheel("playwright", "1.66.0", extra=extra)


def pip_wheel(problem=""):
    vendors = ["setuptools", "pyproject-hooks", "packaging"] + [f"example{i}" for i in range(15)]
    extra = {}
    for vendor in vendors:
        module = "pkg_resources" if vendor == "setuptools" else vendor.replace("-", "_")
        path = f"pip/_vendor/{module}/"
        extra[path + "__init__.py"] = b"raise AssertionError('must not run')"
        for text in (("LICENSE", "LICENSE.APACHE", "LICENSE.BSD") if vendor == "packaging" else ("LICENSE",)):
            extra[path + text] = vendor.encode()
            extra["pip-26.3.1.dist-info/licenses/src/" + path + text] = vendor.encode()
    extra["pip/_vendor/vendor.txt"] = "\n".join(f"  {v}==1.0" for v in vendors).encode()
    entries = [{"name": v, "version": "1.0"} for v in vendors]
    if problem == "different-bom":
        entries[0]["version"] = "2.0"
    if problem == "missing-code":
        del extra["pip/_vendor/pyproject_hooks/__init__.py"]
    if problem == "bad-mirror":
        extra["pip/_vendor/pkg_resources/LICENSE"] = b"changed"
    if problem == "extra":
        extra["pip/_vendor/unknown/COPYING"] = b"unexpected notice"
    extra["pip/_vendor/bom.cdx.json"] = json.dumps({"components": entries}).encode()
    return wheel("pip", "26.3.1", extra=extra)


@pytest.fixture
def payload(monkeypatch):
    files = {f"wheels/{name.replace('-', '_')}-1.0-py3-none-any.whl": wheel(name)
             for name in notices._SERVER}
    files["wheels/greenlet-3.5.6-local.whl"] = wheel("greenlet", "3.5.6", extra={
        "greenlet-3.5.6.dist-info/licenses/LICENSE.PSF": b"PSF"})
    files[notices._PIP] = pip_wheel()
    files[notices._PLAYWRIGHT] = browser()
    monkeypatch.setattr(notices, "_NODE_LICENSE_PIN", sha256(b"node license").hexdigest())
    with ZipFile(BytesIO(files[notices._PLAYWRIGHT])) as z:
        record = z.read("playwright-1.66.0.dist-info/RECORD").splitlines(keepends=True)
    stable = b"".join(line for line in record if not line.startswith(b"playwright/driver/node,"))
    monkeypatch.setattr(notices, "_RECORD_PIN", sha256(stable).hexdigest())
    monkeypatch.setattr(notices, "_PIP_PIN", sha256(files[notices._PIP]).hexdigest())
    return files


def collect(files):
    with ZipFile(BytesIO(packed(files))) as z:
        return notices.collect(z, {name: [sha256(data).hexdigest(), False] for name, data in files.items()})


def test_counts_versions_declarations_and_all_sources(payload):
    rows, files = collect(payload)
    assert Counter(row["group"] for row in rows) == dict(python=12, browser=3, pip=19, node=1)
    assert len({row["source"] for row in rows}) == 35
    by_name = {row["name"]: row for row in rows}
    assert by_name["Node.js"]["version"] == "26.15.0"
    assert by_name["Node.js"]["license"] == ""
    assert by_name["playwright-core"]["license"] == "Apache-2.0"
    assert len(by_name["playwright-core"]["notices"]) == 6
    assert len(by_name["greenlet"]["notices"]) == 2
    assert by_name["pip"]["version"] == "26.3.1"
    assert by_name["setuptools"]["source"].endswith("!pip/_vendor/pkg_resources/__init__.py")
    assert len(by_name["packaging"]["notices"]) == 3
    for row in rows:
        assert row.keys() == {"group", "name", "version", "license", "source", "notices"}
        source, _, member = row["source"].partition("!")
        with ZipFile(BytesIO(payload[source])) as wheel_file:
            if member:
                wheel_file.getinfo(member)
        for path in row["notices"]:
            assert path.startswith("trial/python/") and path.endswith(".txt") and files[path].decode()
    assert set(files) == {path for row in rows for path in row["notices"]}


def test_reuse_only_same_package_same_version_same_bytes(payload):
    match = "wheels/click-1.0/01-LICENSE.txt"
    payload["notices/" + match] = b"own notice"
    payload["notices/wheels/cffi-1.0/01-LICENSE.txt"] = b"different notice"
    payload["notices/wheels/openpyxl-1.1/01-LICENSE.txt"] = b"own notice"
    payload["notices/wheels/pip-24.2/01-LICENSE.txt"] = b"own notice"
    rows, files = collect(payload)
    assert [r["name"] for r in rows if r["notices"] == [match]] == ["click"]
    assert [n for r in rows for n in r["notices"] if n not in files] == [match]


def test_native_signing_does_not_change_notice_manifest(payload):
    expected = collect(payload)
    payload[notices._PLAYWRIGHT] = browser(b"resigned native binary")
    assert collect(payload) == expected
    payload[notices._PLAYWRIGHT] = browser(b"")
    with pytest.raises(ValueError):
        collect(payload)


@pytest.mark.parametrize("problem", ["missing-code", "bad-mirror", "different-bom", "extra"])
def test_pip_inventory_disagreement_is_not_silently_ignored(payload, problem, monkeypatch):
    payload[notices._PIP] = pip_wheel(problem)
    monkeypatch.setattr(notices, "_PIP_PIN", sha256(payload[notices._PIP]).hexdigest())
    with pytest.raises(ValueError):
        collect(payload)


@pytest.mark.parametrize("change", ["count", "alias", "bad-record", "foreign-version", "missing-license",
                                    "empty", "binary", "bad-encoding", "extra-path", "pip-pin"])
def test_invalid_wheels_do_not_yield_partial_inventory(payload, change):
    key = "wheels/cffi-1.0-py3-none-any.whl"
    if change == "count":
        del payload[key]
    elif change == "alias":
        payload["wheels/../other.whl"] = payload.pop(key)
    elif change == "bad-record":
        payload[key] = wheel("cffi", tamper=True)
    elif change == "foreign-version":
        payload[key] = wheel("cffi", "2.0")
    elif change == "missing-license":
        payload[key] = wheel("cffi", metadata="License-File: LICENSE.APACHE\n")
    elif change == "extra-path":
        payload[key] = wheel("cffi", extra={"child-package/LICENSE": b"unreported"})
    elif change == "pip-pin":
        payload[notices._PIP] += b"changed"
    else:
        payload[key] = wheel("cffi", text={"empty": b"", "binary": b"data\0", "bad-encoding": b"\xff"}[change])
    with pytest.raises(ValueError):
        collect(payload)
