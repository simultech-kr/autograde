"""Synthetic institution deliveries with disposable OpenSSH signatures."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from scripts.portal_installer import prebuilt_intake as api

pytestmark = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="POSIX recipient")
RELEASE = "7b9bba1fb0d4"
STANDARD, GOOGLE = "standard-amd64", "google-amd64"
SCOPE = "autograde-evaluation-v1@simultech-kr"


@pytest.fixture
def desk():
    with TemporaryDirectory(prefix="ag-qa-prebuilt-") as temp:
        yield Path(temp).resolve()


def digest(body):
    return sha256(body).hexdigest()


def group(choice, *names):
    files = {name: f"{choice} {name}".encode() for name in names}
    files["SHA256SUMS"] = "".join(f"{digest(body)}  {name}\n" for name, body in sorted(files.items())).encode()
    return files


def parts(choice):
    edition, arch = choice.split("-")
    original = group(choice, "START.html", "Autograde-Install.pyz", f"Autograde-Portal-{edition}.zip",
                     f"Autograde-Runtime-{arch}.zip", f"Autograde-Ubuntu-Operations-{RELEASE}.zip")
    tools = {}
    for folder, files in (("web", group(choice, "Autograde-Web.pyz", "START.html", "result.json")),
                          ("audit", group(choice, "Autograde-Check-Web.pyz", "START.html"))):
        tools.update({f"{folder}/{name}": data for name, data in files.items()})
    return original, tools


def bundle(files, defect=None):
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.external_attr = (stat.S_IFREG | (0o600 if "/" in name else 0o644)) << 16
            if name == "web/START.html":
                if defect == "link":
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                elif defect == "executable":
                    info.external_attr = (stat.S_IFREG | 0o755) << 16
                elif defect == "compressed":
                    info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
        if defect == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr("web/START.html", files["web/START.html"])
    return buf.getvalue()


def sign(desk, delivery, raw, scope):
    def ssh(*args, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], input=data, cwd=desk, capture_output=True,
                              env={"HOME": str(desk), "LC_ALL": "C"}, timeout=15, check=True).stdout

    key = desk / "publisher"
    ssh("-q", "-t", "ed25519", "-N", "", "-C", "qa-only", "-f", key)
    try:
        proof = ssh("-Y", "sign", "-n", scope, "-f", key, data=raw)
        public = key.with_suffix(".pub").rename(delivery / "publisher.pub")
        (delivery / "delivery.json.sig").write_bytes(proof)
        return ssh("-l", "-f", public).decode().split()[1]
    finally:
        key.unlink()


def issue(desk, selected=STANDARD, defect=None):
    delivery = desk / "delivery"
    delivery.mkdir(mode=0o700)
    profiles, rows = {}, []
    for choice in (STANDARD, GOOGLE):
        members, tools = parts(choice)
        profiles[choice] = {key: {n: digest(b) for n, b in files.items()}
                            for key, files in (("members", members), ("tools", tools))}
        if choice == selected:
            if defect == "member":
                members["START.html"] = b"changed guide"
            elif defect == "other_tools":
                tools = parts(GOOGLE)[1]
            elif defect == "traversal":
                tools["../outside"] = tools.pop("audit/START.html")
            elif defect == "missing_audit":
                del tools["audit/SHA256SUMS"]
        for label, files in (("Classroom", members), ("Web-Tools", tools)):
            name = f"Autograde-{label}-{RELEASE}-{choice}.zip"
            body = bundle(files, defect if choice == selected and files is tools else None)
            rows.append(dict(name=name, audience="institution", release=RELEASE, size=len(body),
                             sha256=digest(body), chunks=[digest(body)]))
            if choice == selected:
                (delivery / name).write_bytes(body)
    if defect == "chunk":
        rows[1]["chunks"] = ["0" * 64]
    elif defect == "whole":
        rows[0]["sha256"] = "0" * 64
    elif defect == "audience":
        rows[1]["audience"] = "student"
    elif defect == "release":
        rows[0]["release"] = "previous"
    elif defect == "partial_list":
        rows = rows[:2]

    def catalog(items):
        return json.dumps(dict(schema="autograde.delivery.v1", production_approved=False,
                               artifacts=items), sort_keys=True).encode() + b"\n"

    raw = catalog(rows)
    signed = raw
    if defect == "old_signature":
        servers = rows[::2]
        signed = catalog(servers + [dict(row, name=row["name"].replace("amd64", "arm64")) for row in servers])
    scope = "autograde-practice-v1@simultech-kr" if defect == "practice" else SCOPE
    pin = sign(desk, delivery, signed, scope)
    return SimpleNamespace(raw=raw, profiles=profiles, expect=selected, fingerprint=pin, delivery=delivery)


def reject(desk, request, *, check=True):
    before = set(desk.iterdir())
    output = desk / "prepared"
    for target in ([None, output] if check else [output]):
        with pytest.raises((OSError, ValueError)):
            api.receive(**vars(request), output=target)
        assert set(desk.iterdir()) == before
        assert not os.path.lexists(output)


@pytest.mark.parametrize("choice", [STANDARD, GOOGLE])
def test_check_never_opens_zip_and_prepare_preserves_both_packages(desk, monkeypatch, choice):
    order = issue(desk, choice)
    originals = {p: p.read_bytes() for p in order.delivery.iterdir()}
    output = desk / "prepared"
    with monkeypatch.context() as patch:
        patch.setattr(ZipFile, "__init__", lambda *_a, **_kw: pytest.fail("opened ZIP during check"))
        checked = api.receive(**vars(order))
    assert set(desk.iterdir()) == {order.delivery}
    prepared = api.receive(**vars(order), output=output)
    for result, action in ((checked, "check"), (prepared, "prepare")):
        assert result["ok"] is True and result["action"] == action
        assert result["signature_verified"] is True and result["production_approved"] is False
        assert result["installed"] is False and result["edition"] + "-" + result["arch"] == choice
        assert result["manifest_sha256"] == digest(order.raw) and result["publisher_fingerprint"] == order.fingerprint
        assert result["artifacts"] == {p.name: digest(data) for p, data in originals.items() if p.suffix == ".zip"}
    members, tools = parts(choice)
    expected = {**{f"kit/{n}": data for n, data in members.items()}, **tools}
    assert {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob("*") if p.is_file()} == expected
    assert {p.name for p in output.iterdir()} == {"kit", "web", "audit"}
    assert all(not p.is_symlink() and not p.stat().st_mode & 0o077 for p in (output, *output.rglob("*")))
    assert {p: p.read_bytes() for p in order.delivery.iterdir()} == originals
    marker = output / "keep"
    marker.write_bytes(b"operator")
    with pytest.raises((OSError, ValueError)):
        api.receive(**vars(order), output=output)
    assert marker.read_bytes() == b"operator"


@pytest.mark.parametrize("defect", ["chunk", "whole", "audience", "release", "partial_list", "old_signature", "practice"])
def test_exact_signed_institution_catalog_and_both_hashes_required(desk, defect):
    reject(desk, issue(desk, defect=defect))


@pytest.mark.parametrize("change", ["wrong_choice", "pin", "original_only", "swap", "extra", "alias",
                                    "signature", "original", "tools"])
def test_rechecks_delivery_even_after_successful_check(desk, change):
    order = issue(desk)
    assert api.receive(**vars(order))["ok"]
    original, tools = sorted(order.delivery.glob("*.zip"))
    if change == "wrong_choice":
        order.expect = GOOGLE
    elif change == "pin":
        order.fingerprint = "SHA256:" + "A" * 43
    elif change == "original_only":
        tools.unlink()
    elif change == "swap":
        first = original.read_bytes()
        original.write_bytes(tools.read_bytes())
        tools.write_bytes(first)
    elif change == "extra":
        (order.delivery / "delivery.json").write_bytes(order.raw)
    elif change == "alias":
        tools.symlink_to(tools.rename(desk / "borrowed"))
    else:
        target = {"signature": order.delivery / "delivery.json.sig", "original": original, "tools": tools}[change]
        body = bytearray(target.read_bytes())
        body[len(body) // 2] ^= 1
        target.write_bytes(body)
    reject(desk, order)


@pytest.mark.parametrize("defect", ["member", "other_tools", "traversal", "missing_audit", "duplicate",
                                    "link", "executable", "compressed"])
def test_even_signed_archives_must_match_independent_member_pins_and_layout(desk, defect):
    order = issue(desk, defect=defect)
    assert api.receive(**vars(order))["ok"]
    reject(desk, order, check=False)


def test_paths_must_be_absolute_and_outside_the_delivery(desk, monkeypatch):
    order = issue(desk)
    monkeypatch.chdir(desk)
    for output in (Path("prepared"), order.delivery / "prepared"):
        with pytest.raises((OSError, ValueError)):
            api.receive(**vars(order), output=output)
        assert not os.path.lexists(output)
    order.delivery = Path("delivery")
    reject(desk, order)


@pytest.mark.parametrize("target", ["kit/START.html", "web/START.html", "publisher.pub"])
def test_change_during_staging_aborts_before_publication(desk, monkeypatch, target):
    order = issue(desk)
    sync = os.fsync
    changed = []

    def alter(fd):
        sync(fd)
        if not changed:
            for staged in desk.rglob("kit/START.html"):
                stage = staged.parent.parent
                if len(list(stage.glob("*/*"))) == 13:
                    path = (order.delivery if target == "publisher.pub" else stage) / target
                    path.write_bytes(b"changed in transit")
                    changed.append(path)

    monkeypatch.setattr(os, "fsync", alter)
    reject(desk, order, check=False)
    assert len(changed) == 1
