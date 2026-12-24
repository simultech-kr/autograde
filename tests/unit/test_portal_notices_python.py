"""Synthetic, local evidence. Never use institutional files or a running container."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import portal_notices_python as notices
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution inspection requires POSIX")


def encoded(obj):
    return json.dumps(obj, sort_keys=True).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def zipped(files):
    out = io.BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def kit_bytes(files):
    out = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as package:
        for name, data in files.items():
            info = tarfile.TarInfo("Autograde-Institution-Python/source/" + name)
            info.size = len(data)
            package.addfile(info, io.BytesIO(data))
    return out.getvalue()


def wheel(tmp, name, *, version="1.0", license_file=True):
    file = tmp / f"{name}-{version}-py3-none-any.whl"
    folder = f"{name}-{version}.dist-info"
    meta = f"Name: {name}\nVersion: {version}\nLicense: MIT\n".encode()
    entries = {folder + "/METADATA": meta, name + "/unrelated.py": b"do not read"}
    if license_file:
        entries[folder + "/licenses/LICENSE.txt"] = b"Original\r\n" + name.encode()
    raw = zipped(entries)
    file.write_bytes(raw)
    row = dict(name=name, version=version, license="MIT", first_party=False, ecosystem="python",
               status="tool" if name == "pip" else "present", manifest_sha256=digest(meta),
               path="lib/python3.12/site-packages/" + folder)
    return file, row, digest(raw)


def test_markers_bind_wheels_to_exact_distributions_and_versions():
    a, b = "a" * 64, "b" * 64
    pins = (f"two==2.0 ; python_full_version < '3.11' --hash=sha256:{a}\n"
            f"two==2.1 ; python_full_version >= '3.11' \\\n --hash=sha256:{b}\n"
            f"one==1.0 --hash=sha256:{a} --hash=sha256:{b}\n")
    assert notices._requirements(pins.encode()) == {"two": ("2.1", {b}), "one": ("1.0", {a, b})}
    with pytest.raises(ValueError):
        notices._requirements(pins.replace("python_full_version", "unknown").encode())


@pytest.mark.parametrize("fault", ["digest", "manifest", "license", "path", "no_notice", "version", "link"])
def test_reject_different_wheel_or_installed_metadata(tmp_path, fault):
    tmp = tmp_path.resolve()
    file, row, pin = wheel(tmp, "library", license_file=fault != "no_notice")
    if fault == "digest":
        pin = "a" * 64
    elif fault == "manifest":
        row["manifest_sha256"] = "a" * 64
    elif fault == "license":
        row["license"] = "BSD-3-Clause"
    elif fault == "path":
        row["path"] = "/private/unsafe"
    elif fault == "version":
        row["version"] = "2.0"
    elif fault == "link":
        other = file.rename(tmp / "other")
        file.symlink_to(other)
    with pytest.raises(ValueError):
        notices._wheel(file, row, {pin})


@pytest.mark.parametrize("fault", [None, "prior", "pip", "missing", "extra", "tool"])
def test_twelve_runtime_wheels_plus_pinned_ensurepip(tmp_path, monkeypatch, fault):
    folder = tmp_path.resolve()
    inventory = {"components": [{"name": "school-autograde", "ecosystem": "python", "first_party": True}]}
    report = {"wheels": []}
    files, pins = {}, []
    for name in ["click", "uvicorn", "h11", "cryptography", *[f"dep{n}" for n in range(8)]]:
        file, observed, pin = wheel(folder, name)
        inventory["components"].append(observed)
        pins.append(f"{name}==1.0 --hash=sha256:{pin}\n")
        if name not in {"click", "h11", "uvicorn"}:
            info, texts = notices._wheel(file, observed, {pin})
            files.update(texts)
            report["wheels"].append(dict(info, first_party=False))
    pip, tool, pip_pin = wheel(folder, "pip", version="24.2")
    monkeypatch.setattr(notices, "_PIP", "0" * 64 if fault == "pip" else pip_pin)
    inventory["components"].append(tool)
    if fault == "prior":
        report["wheels"][0]["sha256"] = "0" * 64
    elif fault == "missing":
        inventory["components"].pop(1)
    elif fault == "extra":
        inventory["components"].append(tool)
    elif fault == "tool":
        tool["status"] = "present"
    args = ("".join(pins).encode(), inventory, report, files, folder, pip)
    if fault:
        with pytest.raises(ValueError):
            notices._python(*args)
    else:
        rows = notices._python(*args)
        assert len(rows) == len(files) == 13
        assert rows["pip"]["group"] == "설치 도구" and rows["click"]["group"] == "기관 서버"
        assert files[rows["uvicorn"]["notices"][0]] == b"Original\r\nuvicorn"
        assert all("unrelated" not in path for path in files)


@pytest.mark.parametrize("fault", [None, "digest", "lock", "page", "lab", "changed", "failed"])
def test_accept_new_server_release_only_when_installed_kit_and_lock_evidence_match(monkeypatch, fault):
    page = b"practice"
    lab = zipped({notices.reference.PAGE: page})
    monkeypatch.setattr(notices.reference, "LAB_SHA256", digest(lab))
    monkeypatch.setattr(notices.reference, "PAGE_SHA256", digest(page))
    files = {k: k.encode() for k in ["uv.lock", notices._REQ, "web/package.json", "web/package-lock.json"]}
    report = dict(input_sha256={"lab": digest(lab)}, browser_lab_sha256=digest(page),
                  installation_locks={k: digest(v) for k, v in files.items()})
    files[notices.reference.LAB] = lab
    if fault == "lock":
        files["web/package-lock.json"] = b"changed"
    if fault == "lab":
        files[notices.reference.LAB] = b"changed"
    if fault == "page":
        report["browser_lab_sha256"] = "0" * 64
    kit = kit_bytes(files)
    inv = dict(schema="autograde.installation-review.v1", release="R10.33", passed=fault != "failed",
               kit_sha256="" if fault == "digest" else digest(kit), changed_sources=["bad"] if fault == "changed" else [],
               practice_lab=dict(matched=True, expected_sha256=digest(lab), expected_page_sha256=digest(page)))
    if fault:
        with pytest.raises(ValueError):
            notices._pins(kit, inv, report)
    else:
        assert notices._pins(kit, inv, report) == files[notices._REQ]


@pytest.mark.parametrize("fault", [None, "tar", "notice", "original", "inventory", "arch"])
def test_grader_compares_every_field_except_upstream_and_matches_each_original(fault):
    notice, image = b"notice", b"image"
    key, root = "notices/license.txt", "notices/graders/arm64/"
    facts = dict(arch="amd64" if fault == "arch" else "arm64", missing_notices=[],
                 archive_sha256=digest(image), notices={key: digest(notice)})
    grader = zipped({"inventory.json": encoded(dict(facts, upstream="pinned", **({"extra": True}
                                                                                 if fault == "inventory" else {}))),
                     key: b"changed" if fault == "notice" else notice,
                     "python.tar": b"changed" if fault == "tar" else image})
    args = (grader, {"image": facts, "image_notice_root": root},
            {root + key: b"changed" if fault == "original" else notice})
    if fault:
        with pytest.raises(ValueError):
            notices._grader(*args)
    else:
        assert notices._grader(*args) == digest(image)


def test_prior_keeps_only_hash_checked_notice_text_not_old_kit_paths():
    originals = {f"notices/native/{i}.txt": str(i).encode() for i in range(228)}
    report = dict(release="R10.28", notices={k: digest(v) for k, v in originals.items()})
    archive = {notices._PRIOR + k: v for k, v in originals.items()}
    archive[notices._PRIOR + "review.json"] = encoded(report)
    archive[notices._PRIOR + "index.html"] = b"old release"
    assert notices._prior(zipped(archive)) == (report, originals)
    archive[notices._PRIOR + "notices/native/0.txt"] = b"different"
    with pytest.raises(ValueError, match="Reference notice"):
        notices._prior(zipped(archive))


def test_native_browser_and_grader_links_are_scoped_to_the_current_payload():
    service = {"cryptography": {"wheel": "cryptography-current.whl", "sha256": "a" * 64}}
    report = dict(browser_lab_sha256="b" * 64, components=[{"group": "교수자 서버"}])
    for group, count in notices._GROUPS.items():
        for index in range(count):
            report["components"].append(dict(group=group, name=str(index), version="1.0", label="label",
                                            status="source", links=[["label", "notices/file.txt"]],
                                            payload="server/offline/cryptography-current.whl", attention=[],
                                            note="", location="original"))
    rows = notices._linked_rows(report, service, "c" * 64)
    assert len(rows) == 192 and "server/offline" not in str(rows)
    for row in rows:
        assert row["sha256"] == ({"서버 내장 명세": "a", "학생 실습실": "b"}.get(row["group"], "c") * 64)
        assert row["notices"] == ["notices/file.txt"]
    report["components"][-1]["payload"] = "unrelated"
    with pytest.raises(ValueError, match="prior evidence"):
        notices._linked_rows(report, service, "c" * 64)
