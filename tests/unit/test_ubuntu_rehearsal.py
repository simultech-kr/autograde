"""Exercise the school rehearsal builder without installing or running any input."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_ubuntu_rehearsal as pack
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
amd = pack.amd
ref = pack.reference
release = "R10.43"


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def encoded(obj):
    return json.dumps(obj).encode()


def synthetic(tmp_path, monkeypatch, *, defect="", manual=b"same approved guide from R10.47 archive"):
    tmp_path = tmp_path.resolve()
    wheel = b"current server"
    page = b"practice"
    lab = zipped({ref.PAGE: page})
    monkeypatch.setattr(ref, "PAGE_SHA256", pack.digest(page))
    monkeypatch.setattr(ref, "LAB_SHA256", pack.digest(lab))
    meta = dict(schema="autograde.python-installation.v1", trial=False, modified=defect == "modified",
                production_approved=False, source_commit="a" * 40, wheel_sha256=pack.digest(wheel))
    kit = tmp_path / pack.KIT
    with tarfile.open(kit, "w:gz") as tar:
        for name, content in {
            "RELEASE.json": encoded(meta),
            "START-HERE.md": manual,
            "source/" + ref.LAB: b"wrong lab" if defect == "lab" else lab,
            "source/release/app.whl": b"wrong wheel" if defect == "wheel" else wheel,
        }.items():
            member = tarfile.TarInfo("Autograde-Institution-Python/" + name)
            member.size = len(content)
            tar.addfile(member, io.BytesIO(content))
    runner = tmp_path / pack.RUNNER
    runner.write_bytes(b"never run this")
    monkeypatch.setitem(pack.RELEASES, release, {
        pack.KIT: pack.digest(kit.read_bytes()), pack.RUNNER: pack.digest(runner.read_bytes())})
    monkeypatch.setattr(amd, "IMAGE", pack.digest(b"image"))
    inventory = dict(arch="arm64" if defect == "cpu" else "amd64", os="linux",
                     manifest_sha256=amd.MANIFEST, missing_notices=[])
    grader = zipped({"README.md": b"guide", "inventory.json": encoded(inventory),
                     "python.tar": b"different" if defect == "image" else b"image"})
    monkeypatch.setattr(amd, "PIN", pack.digest(grader))
    monkeypatch.setattr(pack, "PREFLIGHT", pack.digest(b"host"))
    files = {"check-ubuntu.py": b"bad" if defect == "host" else b"host",
             amd.GRADER: grader, "GRADER.md": b"guide", pack.KIT: b"old kit", pack.RUNNER: b"old runner",
             "grading.json": b"old", "installed/inventory.json": b"old", "notices/wheels/foo.txt": b"old"}
    rows = [dict(group="기관 서버", notices=["notices/wheels/foo.txt"])]
    for group, (prefix, _) in pack.SCOPE.copy().items():
        monkeypatch.setitem(pack.SCOPE, group, (prefix, 1))
        path, pin = ((ref.LAB + "!/" + ref.PAGE, ref.PAGE_SHA256) if group == "학생 실습실"
                     else (amd.GRADER + "!/python.tar", amd.IMAGE))
        name = prefix + ("../README.txt" if defect == "path" else "README.txt")
        files[name] = b"original"
        rows.append(dict(group=group, notices=[name], path=path, sha256="wrong" if defect == "row" else pin))
    record = dict(image_platform="linux/amd64", host="Ubuntu-24.04-amd64", components=rows,
                  files={n: pack.digest(data) for n, data in files.items()})
    if defect == "notice":
        files[name] = b"wrong"
    files["review.json"] = encoded(record)
    carrier = tmp_path / "ubuntu.zip"
    carrier.write_bytes(zipped({pack.PREFIX + n: data for n, data in files.items()}))
    monkeypatch.setattr(pack, "CARRIER", pack.digest(carrier.read_bytes()))
    return kit, runner, carrier, tmp_path / "output.zip"


def test_reproducible_rehearsal_has_scoped_notices_and_no_prior_reports(tmp_path, monkeypatch):
    inputs = synthetic(tmp_path, monkeypatch)
    kit, runner, _, target = inputs
    result = pack.build(release, *inputs)
    assert result == pack.build(release, *inputs, verify=True)
    assert result["sha256"] == pack.digest(target.read_bytes()) and target.stat().st_mode & 0o777 == 0o600
    prefix = "Autograde-Rehearsal-R10.43-ubuntu-amd64/"
    with zipfile.ZipFile(target) as z:
        assert all(n.startswith(prefix) for n in z.namelist())
        files = {n.removeprefix(prefix): z.read(n) for n in z.namelist()}
    assert files[pack.KIT] == kit.read_bytes() and files[pack.RUNNER] == runner.read_bytes()
    assert files.pop("SHA256SUMS").decode() == "".join(
        f"{pack.digest(v)}  {k}\n" for k, v in sorted(files.items()))
    record = json.loads(files.pop("rehearsal.json"))
    assert set(files) == {pack.KIT, pack.RUNNER, "check-ubuntu.py", amd.GRADER, "GRADER.md", "START.html",
                          *(prefix + "README.txt" for prefix, _ in pack.SCOPE.values())}
    assert record["files"] == {k: pack.digest(v) for k, v in files.items()}
    assert {r["group"] for r in record["components"]} == pack.SCOPE.keys()
    for data in (record, result):
        assert data["release"] == release and data["evaluation_only"]
        assert data["production_approved"] is data["license_review_complete"] is False
        assert data["publisher_signed"] is data["ubuntu_installation_verified"] is False
    assert b"R10.35" not in files["START.html"]
    with pytest.raises(ValueError):
        pack.build(release, *inputs)
    target.write_bytes(target.read_bytes() + b"tamper")
    with pytest.raises(ValueError):
        pack.build(release, *inputs, verify=True)


@pytest.mark.parametrize("version", ["R10.47", "R10.48", "R10.48.1"])
def test_current_kit_delivers_the_reviewed_room_check_and_its_own_manual(tmp_path, monkeypatch, version):
    manual = f"same approved guide from {version} archive".encode()
    kit, runner, carrier, target = synthetic(tmp_path, monkeypatch, manual=manual)
    monkeypatch.setitem(pack.RELEASES, version, pack.RELEASES[release])
    field = tmp_path.resolve() / pack.FIELD
    field.write_bytes(b"approved field handoff")
    monkeypatch.setattr(pack, "FIELD_SHA", pack.digest(field.read_bytes()))
    with pytest.raises(ValueError, match="--field"):
        pack.build(version, kit, runner, carrier, target)
    with pytest.raises(ValueError, match="--field"):
        pack.build(release, kit, runner, carrier, target, field=field)
    result = pack.build(version, kit, runner, carrier, target, field=field)
    assert result == pack.build(version, kit, runner, carrier, target, verify=True, field=field)
    prefix = f"Autograde-Rehearsal-{version}-ubuntu-amd64/"
    with zipfile.ZipFile(target) as z:
        assert z.read(prefix + pack.FIELD) == field.read_bytes()
        guide = f"INSTALL-{version}.md"
        contents = z.read(prefix + guide)
        if version == pack.PATCH:
            assert contents.endswith(manual)
            for name in ("R10.48", version):
                assert pack.RELEASES[name][pack.KIT].encode() in contents
        else:
            assert contents == manual
        page = z.read(prefix + "START.html").decode()
        assert f'href="{pack.FIELD}" download' in page and 'href="#field"' in page
        assert "R10.44 기준" not in page and "INSTALL-R10.46.md" not in page
        assert "class-report.pyz" in page and guide in page and f"수업 포털 {version}" in page
        record = json.loads(z.read(prefix + "rehearsal.json"))
        assert record["files"][pack.FIELD] == pack.FIELD_SHA
        assert record["files"][guide] == pack.digest(contents)
        if version == "R10.48":
            assert "R10.47에서 갱신" in page and "R10.46에서 갱신" not in page
            assert "INSTALL-R10.47.md" not in page
            inspector = z.read(prefix + pack.INSPECTOR)
            assert pack.digest(inspector) == record["files"][pack.INSPECTOR] == pack.INSPECTOR_SHA
            with zipfile.ZipFile(io.BytesIO(inspector)) as tool:
                assert b"grading-budget-r10.47-r10.48" in tool.read("installation_review/kit.py")
        elif version == pack.PATCH:
            assert "R10.47에서 갱신" not in page and "R10.48.1을 설치" in page
            for label in ("R10.48에서 갱신", "migration_required=false", "취소하면 원래 코드"):
                assert label in page and label.encode() in contents
            inspector = z.read(prefix + pack.INSPECTOR)
            assert pack.digest(inspector) == record["files"][pack.INSPECTOR] == pack.PATCH_INSPECTOR_SHA
            with zipfile.ZipFile(io.BytesIO(inspector)) as tool:
                assert b'RELEASE = "R10.48.1"' in tool.read("installation_review/kit.py")
        else:
            assert "R10.46에서 갱신" in page and "R10.48" not in page
            assert prefix + pack.INSPECTOR not in z.namelist()
    if version in ("R10.48", pack.PATCH):
        with monkeypatch.context() as change:
            change.setattr(pack.packaging, "_application", lambda *a, **kw: b"older inspector")
            with pytest.raises(ValueError, match="설치 대조 도구"):
                pack.build(version, kit, runner, carrier, target, verify=True, field=field)
    field.write_bytes(b"wrong lab")
    with pytest.raises(ValueError, match="SHA-256"):
        pack.build(version, kit, runner, carrier, target, verify=True, field=field)


@pytest.mark.parametrize("defect", ["modified", "lab", "wheel", "cpu", "image", "host", "path", "row", "notice"])
def test_reject_cross_release_or_mismatched_evidence_even_with_outer_pin(tmp_path, monkeypatch, defect):
    inputs = synthetic(tmp_path, monkeypatch, defect=defect)
    with pytest.raises(ValueError):
        pack.build(release, *inputs)
    assert not inputs[-1].exists()


@pytest.mark.parametrize("index", [0, 1, 2])
def test_tampering_rejected_before_processing_input(tmp_path, monkeypatch, index):
    inputs = synthetic(tmp_path, monkeypatch)
    inputs[index].write_bytes(b"unexpected content")
    with pytest.raises(ValueError, match="SHA-256"):
        pack.build(release, *inputs)
    assert not inputs[-1].exists()


def test_no_linked_locations(tmp_path, monkeypatch):
    kit, runner, carrier, target = synthetic(tmp_path, monkeypatch)
    alias = kit.with_suffix(".link")
    alias.symlink_to(kit)
    with pytest.raises(ValueError):
        pack.build(release, alias, runner, carrier, target)
    target.symlink_to(runner)
    with pytest.raises(ValueError):
        pack.build(release, kit, runner, carrier, target)
    assert runner.read_bytes() == b"never run this"


@pytest.mark.parametrize("version", list(pack.RELEASES))
def test_commands_and_csp(version):
    page = pack._page(version).decode()
    assert version in page and not re.search(r"@[A-Z_]+@", page)
    assert ("term_schedule_fresh" in page) == (version != "R10.43")
    script, = re.findall("<script>(.*?)</script>", page, re.S)
    assert "script-src 'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'" in page
    commands = [unescape(s) for s in re.findall("<pre><code>(.*?)</code></pre>", page, re.S)]
    assert len(commands) == (5 if version in ("R10.48", pack.PATCH) else 4)
    for block in commands:
        assert "set -eu" in block and "sha256sum --quiet -c SHA256SUMS" in block
        subprocess.run(["bash", "-n"], input=block, text=True, check=True)
    assert "check-ubuntu.py" in commands[0] and "--install" not in commands[0]
    assert "--verify-only" in commands[0] and "--install" in commands[1] and "--check" in commands[1]
    for arg in (pack.IMAGE, pack.RELEASES[version][pack.KIT], "mktemp -d", "--web-class-size 20",
                '--report "$result/result.json"', "python3.12 -IB " + pack.RUNNER):
        assert arg in commands[2]
    assert "START-HERE.md" in commands[3] and "mktemp -d" in commands[3]
    if version in ("R10.48", pack.PATCH):
        assert f"python3.12 -ISB {pack.INSPECTOR} --kit {pack.KIT}" in commands[4]
        assert '--root "$root" --output "$review/report"' in commands[4]
        for label in ("364개", "전체 채점 시간 부족", "bundle_fixed_stdio_budget_exhausted", "최대 50건",
                      "선택한 접수로 채점 복구", "한 건을 먼저", "답안·복구 확인", "제출·채점 현황"):
            assert label in page
    else:
        assert "bundle_fixed_stdio_budget_exhausted" not in page and pack.INSPECTOR not in page
