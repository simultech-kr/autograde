"""Release pairing and audience boundaries, using only temporary synthetic ZIPs."""
import io
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

builder = SimpleNamespace(**run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_portal_delivery.py")))


def archive(files):
    raw = io.BytesIO()
    with ZipFile(raw, "w") as out:
        for path, body in files.items():
            out.writestr(path, body)
    return raw.getvalue()


def examples(tmp_path, monkeypatch, release, omit=None):
    pins = builder.RELEASES[release]
    public = archive({"Autograde-Python-Lab.html": b"practice"})
    preview = {path: b"faculty" for path in builder.PREVIEWS[release] if path != omit}
    preview["student/" + pins["student"][0]] = public
    for role, data in (("instructor", archive(preview)), ("institution", b"setup"), ("student", public)):
        name = pins[role][0]
        monkeypatch.setitem(pins, role, (name, len(data), sha256(data).hexdigest()))
        if role != "student":
            (tmp_path / name).write_bytes(data)
    return tuple(tmp_path / pins[key][0] for key in ("instructor", "institution"))


@pytest.mark.parametrize("release,total", [("R10.33", 23), ("R10.34", 27), ("R10.34.1", 28),
                                           ("R10.35", 29), ("R10.35.1", 29), (builder.UBUNTU, 29),
                                           (builder.UBUNTU_AMD64, 29)])
def test_reviewed_pair_keeps_the_student_artifact_public_only(tmp_path, monkeypatch, release, total):
    teacher, it = examples(tmp_path, monkeypatch, release)
    output = tmp_path / "handoff"
    result = builder.build(teacher, it, output)
    assert result == builder.check(output)
    assert result["release"] == release and result["files"] == total
    assert not result["publisher_signed"] and not result["production_approved"]
    manifest = json.loads((output / "verification/delivery.json").read_bytes())
    assert {item["release"] for item in manifest["artifacts"]} == {release}
    student, = (output / "student").iterdir()
    with ZipFile(student) as lab:
        assert lab.namelist() == ["Autograde-Python-Lab.html"]
        assert lab.read(lab.namelist()[0]) == b"practice"
    (output / "student" / "answer.py").write_bytes(b"faculty")
    with pytest.raises(ValueError):
        builder.check(output)


def test_server_target_is_bound_to_both_sides_of_the_handoff(tmp_path, monkeypatch):
    linux = builder.RELEASES[builder.UBUNTU]
    mac = builder.RELEASES["R10.35.1"]
    assert all(linux[key] == mac[key] for key in ("student", "instructor"))
    assert linux["institution"][2] != mac["institution"][2]
    teacher, it = examples(tmp_path, monkeypatch, builder.UBUNTU)
    output = tmp_path / "handoff"
    builder.build(teacher, it, output)
    for page in ("START.html", "verification/VERIFY.html"):
        content = (output / page).read_text()
        assert "Ubuntu 24.04 LTS ARM64" in content and "x86-64" in content
        assert "Apple Silicon" not in content and mac["institution"][0] not in content
        assert it.name in content and "{{" not in content
    raw = (output / "verification/delivery.json").read_bytes()
    assert builder.verifier.CLI["_select"](raw, it.name, "institution")["release"] == builder.UBUNTU
    with pytest.raises(ValueError):
        builder.verifier.CLI["_select"](raw, mac["institution"][0], "institution")
    it.rename(tmp_path / mac["institution"][0])
    with pytest.raises(ValueError):
        builder.build(teacher, tmp_path / mac["institution"][0], tmp_path / "wrong")
    assert not (tmp_path / "wrong").exists()


def test_ssh_verifier_and_receiver_select_the_same_ubuntu_cpu(tmp_path, monkeypatch):
    release = builder.UBUNTU_AMD64
    linux = builder.RELEASES[release]
    arm = builder.RELEASES[builder.UBUNTU]
    assert release == "R10.35.1-ubuntu-amd64"
    assert linux["institution"] == (
        "Autograde-Portal-R10.35-ubuntu-amd64.zip", 55947300,
        "3f067c5bf608667d64594e30abdd111eaa0c4ce4f67f5f304c7ed34aa01baeb4",
    )
    assert all(linux[key] == arm[key] for key in ("student", "instructor"))
    assert linux["institution"][2] != arm["institution"][2]
    teacher, it = examples(tmp_path, monkeypatch, release)
    output = tmp_path / "handoff"
    result = builder.build(teacher, it, output, server_uname="x86_64")
    assert result == builder.check(output, server_uname="x86_64")
    assert result["files"] == 29 and result["release"] == release
    assert not result["publisher_signed"] and not result["production_approved"]
    for page in ("START.html", "verification/VERIFY.html"):
        content = (output / page).read_text()
        assert "Ubuntu 24.04 LTS x86-64 (amd64)" in content
        assert all(word in content for word in ("uname -m", "x86_64", "aarch64", it.name))
        assert ("python3 -ISB check-ubuntu.py" in content) == (page == "verification/VERIFY.html")
        assert all(word not in content for word in ("Apple Silicon", "Linux ARM64 채점기", arm["institution"][0], "{{"))
    raw = (output / "verification/delivery.json").read_bytes()
    assert {item["release"] for item in json.loads(raw)["artifacts"]} == {release}
    assert builder.verifier.CLI["_select"](raw, it.name, "institution")["release"] == release
    with pytest.raises(ValueError):
        builder.verifier.CLI["_select"](raw, arm["institution"][0], "institution")
    # Same teaching ZIP, but renaming a server ZIP cannot authorize that CPU.
    it.rename(tmp_path / arm["institution"][0])
    with pytest.raises(ValueError):
        builder.build(teacher, tmp_path / arm["institution"][0], tmp_path / "wrong")
    assert not (tmp_path / "wrong").exists()


@pytest.mark.parametrize("release,server", [
    ("R10.35.1", "arm64"), (builder.UBUNTU, "aarch64"), (builder.UBUNTU_AMD64, "x86_64"),
])
def test_explicit_server_uname_rejects_mismatch_at_every_step(tmp_path, monkeypatch, release, server):
    teacher, it = examples(tmp_path, monkeypatch, release)
    output = tmp_path / "handoff"
    result = builder.build(teacher, it, output, server_uname=server)
    assert builder.check(output) == builder.check(output, server_uname=server) == result
    for wrong in {"arm64", "aarch64", "x86_64", "amd64", "i686", ""} - {server}:
        with pytest.raises(ValueError, match="uname -m"):
            builder.build(teacher, it, tmp_path / "wrong", server_uname=wrong)
        assert not (tmp_path / "wrong").exists()
        with pytest.raises(ValueError, match="uname -m"):
            builder.check(output, server_uname=wrong)
        with pytest.raises(ValueError, match="uname -m"):
            builder.check_signed(output, None, None, "", server_uname=wrong)


def test_rejects_mixed_or_renamed_release_before_writing_files(tmp_path, monkeypatch):
    older, old_it = examples(tmp_path, monkeypatch, "R10.33")
    current, new_it = examples(tmp_path, monkeypatch, "R10.34")
    output = tmp_path / "handoff"
    for pair in ((older, new_it), (current, old_it)):
        with pytest.raises(ValueError, match="같은 버전"):
            builder.build(*pair, output)
    current.write_bytes(older.read_bytes())
    with pytest.raises(ValueError):
        builder.build(current, new_it, output)
    assert not output.exists()


def test_faculty_portal_requires_both_the_tour_and_its_server(tmp_path, monkeypatch):
    old, old_it = examples(tmp_path, monkeypatch, "R10.34.1")
    teacher, it = examples(tmp_path, monkeypatch, "R10.35", "PORTAL-TOUR.html")
    output = tmp_path / "handoff"
    for pair in ((old, it), (teacher, old_it)):
        with pytest.raises(ValueError, match="같은 버전"):
            builder.build(*pair, output)
    with pytest.raises(ValueError, match="파일 구성"):
        builder.build(teacher, it, output)
    assert not output.exists()


@pytest.mark.parametrize("name", ["browser-ready", "browser-setup", "receipt-recovery", "score-start"])
def test_setup_and_recovery_screens_are_required(tmp_path, monkeypatch, name):
    teacher, it = examples(tmp_path, monkeypatch, "R10.34", "samples/" + name + ".png")
    with pytest.raises(ValueError, match="파일 구성"):
        builder.build(teacher, it, tmp_path / "handoff")


def test_faculty_bundle_requires_authoring_and_rejects_the_old_student_lab(tmp_path, monkeypatch):
    assert builder.RELEASES["R10.34.1"]["institution"] == builder.RELEASES["R10.34"]["institution"]
    assert builder.RELEASES["R10.34.1"]["student"] != builder.RELEASES["R10.34"]["student"]
    output = tmp_path / "handoff"
    teacher, it = examples(tmp_path, monkeypatch, "R10.34.1", "MAKE-LESSON.html")
    with pytest.raises(ValueError, match="파일 구성"):
        builder.build(teacher, it, output)
    teacher, it = examples(tmp_path, monkeypatch, "R10.34.1")
    monkeypatch.setitem(builder.RELEASES["R10.34.1"], "student", builder.RELEASES["R10.34"]["student"])
    with pytest.raises(ValueError, match="크기 또는 내용"):
        builder.build(teacher, it, output)
    assert not output.exists()
