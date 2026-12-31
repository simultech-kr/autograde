"""Regression coverage for the publisher's proof kit and role boundary."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_feedback_receipt as builder
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="publisher requires Ubuntu or macOS")


@pytest.mark.parametrize("version,digest", [
    (builder.RELEASE, "dba453e88977ab95bccc16d6dde5fee8783e71f28df1c1c01b3f61b8681c3f3b"),
    (builder.catalog.GUIDED, "87d9a3ca3c0f7897968b4e79920bcc3435dd07dab4ac2789ed0285e6be65931c"),
])
def test_archived_verification_tool_is_reproducible(tmp_path, version, digest):
    files = builder.receipt_files(version)
    page = files["VERIFY.html"].decode()
    if version == builder.catalog.GUIDED:
        assert "파일의 SHA-256" in page and "배포 목록의 SHA-256" not in page
    archive = tmp_path / "checker.zip"
    summary = builder._publish_zip(archive, lambda z: builder._write_archive(z, files))
    assert summary["archive_sha256"] == digest


@pytest.fixture
def corpus(tmp_path, monkeypatch, request):
    version = getattr(request, "param", builder.RELEASE)
    base = tmp_path.resolve()
    root = base / "originals"
    rows, specs = [], []
    for role, relative, _, _ in builder.catalog._pins(version)[0]:
        path = root / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        payload = ("fixture:" + path.name).encode()
        path.write_bytes(payload)
        digest = sha256(payload).hexdigest()
        specs.append((role, relative, len(payload), digest))
        rows.append(dict(name=path.name, release=version, audience=role, size=len(payload), sha256=digest))
    raw = (json.dumps(dict(artifacts=rows, schema="autograde.delivery.v1", production_approved=False),
                      sort_keys=True, indent=2) + "\n").encode("ascii")
    if version == builder.RELEASE:
        monkeypatch.setattr(builder.catalog, "_FILES", tuple(specs))
        monkeypatch.setattr(builder.catalog, "_SERVER", "")
        monkeypatch.setattr(builder.catalog, "MANIFEST_SHA256", sha256(raw).hexdigest())
    else:
        monkeypatch.setattr(builder.catalog, "_GUIDED_FILES", tuple(specs))
        monkeypatch.setattr(builder.catalog, "_GUIDED_CHUNKS", {})
        monkeypatch.setattr(builder.catalog, "GUIDED_MANIFEST_SHA256", sha256(raw).hexdigest())
    return root, base / "검증 도구", version


def test_verifier_reproducible_and_self_contained(corpus):
    root, folder, _ = corpus
    summary = builder.prepare(root, folder)
    assert not summary["signed"] and not summary["production_approved"]
    assert builder.prepare(root, folder, check=True) == summary
    kit = folder.with_suffix(".zip")
    result = builder.prepare(root, kit)
    assert result == builder.prepare(root, kit, check=True)
    assert result["archive_sha256"] == sha256(kit.read_bytes()).hexdigest()
    expected = {p.name:p.read_bytes() for p in folder.iterdir()}
    assert set(expected) == {"delivery.json","SHA256SUMS","README.md","VERIFY.html","Autograde-Verify.pyz"}
    with ZipFile(kit) as z:
        assert len(z.namelist()) == 5
        assert {name:z.read(name) for name in z.namelist()} == expected
    with ZipFile(BytesIO(expected["Autograde-Verify.pyz"])) as cli:
        assert cli.read("verifier.py") == (builder.HERE / "delivery_signature/verify.py").read_bytes()
    html = expected["VERIFY.html"].decode()
    assert all(word not in html for word in ("unsafe-inline", "unsafe-eval", "@@", str(root)))
    for tag in ("script","style"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", html, flags=re.S)
        assert builder.view._pin(source) in html
    with pytest.raises(ValueError):
        builder.prepare(root, kit)
    kit.write_bytes(kit.read_bytes() + b"extra")
    with pytest.raises(ValueError):
        builder.prepare(root, kit, check=True)


@pytest.mark.parametrize("corpus", [builder.catalog.GUIDED], indirect=True)
def test_guided_cli_uses_only_the_selected_version_and_never_the_legacy_kit(corpus, capsys):
    root, target, release = corpus
    args = ["--artifacts", str(root), "--output", str(target)]
    choose = ["--release", release]
    for option in ([], ["--release", "R10.49.16"], ["--release", "R10.49.18"],
                   [*choose, *choose], [*choose, "--release", "R10.49.16"]):
        with pytest.raises(SystemExit):
            builder.main(["prepare", *args, *option])
        assert not target.exists()
    for command in ("prepare", "check"):
        builder.main([command, *choose, *args])
        report = json.loads(capsys.readouterr().out)
        assert report["release"] == release and report["artifacts"] == 11
        assert not report["production_approved"] and not report["signed"]
    html = (target / "VERIFY.html").read_text()
    assert all(label in html for label in (release, '"workshop.html"', "수업 체험", "기관 검토 자료 2판"))
    assert "@@" not in html and "R10.49.16" not in html
    assert release in (target / "README.md").read_text()
    with pytest.raises(ValueError):
        builder.check_receipt(target, builder.RELEASE)
    with pytest.raises(ValueError):
        builder.view.render((target / "delivery.json").read_bytes(), builder.RELEASE)
    for version in builder.catalog.RELEASES:
        previous = root / ("Autograde-Python-Classroom-" + version)
        previous.mkdir(exist_ok=True)
        with pytest.raises(ValueError, match="바깥에"):
            builder.prepare(root, previous / "new.zip", release=release)
    workshop = root / builder.catalog.paths(release)["workshop.html"]
    workshop.rename(root / "Autograde-Python-Feedback-Workshop-R10.49.17.html")
    with pytest.raises(ValueError, match="workshop.html"):
        builder.prepare(root, target, release=release, check=True)


@pytest.mark.parametrize("change", ["extra", "replace", "symlink", "missing", "other-root"])
def test_kit_cannot_be_replaced_even_with_local_hashes(corpus, change):
    root, folder, _ = corpus
    builder.prepare(root, folder)
    file = folder / "VERIFY.html"
    if change == "extra":
        (folder / "copied.key").write_bytes(b"not a key")
    elif change == "replace":
        file.write_bytes(b"fake")
        (folder / "SHA256SUMS").write_text(f"{sha256(b'fake').hexdigest()}  VERIFY.html\n")
    elif change == "symlink":
        original = file.rename(root / file.name)
        file.symlink_to(original)
    elif change == "missing":
        file.unlink()
    else:
        folder = root / "alias"
        folder.symlink_to(file.parent, target_is_directory=True)
    with pytest.raises(ValueError):
        builder.prepare(root, folder, check=True)


def test_does_not_write_into_source_or_unpacked_review(corpus):
    root, _, _ = corpus
    student = root / builder.catalog.PATHS["Autograde-Student-Bicycle.zip"]
    review = root / "Autograde-Python-R10.49.16-review-v2"
    review.mkdir()
    for location in (student.parent, review):
        with pytest.raises(ValueError):
            builder.prepare(root, location / "new.zip")
        assert not (location / "new.zip").exists()


@pytest.mark.parametrize("field,value", [("release", "R10.49.15"), ("audience", "anonymous"),
                                          ("size", 40 << 20), ("chunks", ["x"])])
def test_offline_render_enforces_same_schema_and_chunks(field, value):
    manifest = json.loads(builder.catalog.pinned_manifest())
    manifest["artifacts"][0][field] = value
    with pytest.raises(ValueError):
        builder.view.render(json.dumps(manifest).encode())


@pytest.fixture
def issuer(corpus):
    root, folder, release = corpus
    builder.prepare(root, folder, release=release)
    if not Path("/usr/bin/ssh-keygen").exists():
        pytest.skip("requires local OpenSSH")
    parent = folder.parent

    def openssh(*opts, data=b""):
        return subprocess.run(["/usr/bin/ssh-keygen", *opts], input=data, capture_output=True, check=True,
                              env={"HOME":str(parent),"LC_ALL":"C","SSH_ASKPASS_REQUIRE":"never"},
                              cwd=parent, timeout=10).stdout

    openssh("-q","-t","ed25519","-C","fixture comment","-N","","-f","sample")
    fingerprint = openssh("-lf","sample.pub","-E","sha256").split()[1].decode()
    manifest = (folder / "delivery.json").read_bytes()
    for filename, namespace, data in (
        ("valid",builder.delivery.EVALUATION,manifest),
        ("wrong-context",builder.delivery.PRACTICE,manifest),
        ("other-manifest",builder.delivery.EVALUATION,manifest + b" "),
    ):
        (parent / filename).write_bytes(openssh("-Y","sign","-n",namespace,"-f","sample",data=data))
    (parent / "sample").unlink()
    return dict(receipt=folder,artifacts=root,audience="student",output=parent / builder.packet_name("student", release),
                release=release,
                signature=parent / "valid",public_key=parent / "sample.pub",fingerprint=fingerprint)


@pytest.mark.parametrize("bad", ["wrong-context", "other-manifest", "fingerprint", "pub", "role", "renamed",
                                 "alias", "clobber", "unrelated-original"])
def test_failed_auth_or_bad_inputs_cannot_create_an_outgoing_packet(issuer, bad):
    output = issuer["output"]
    if bad in {"wrong-context","other-manifest"}:
        issuer["signature"] = output.parent / bad
    elif bad == "fingerprint":
        issuer["fingerprint"] = "SHA256:" + "X" * 43
    elif bad == "pub":
        issuer["public_key"].write_text("bad")
    elif bad == "role":
        issuer["audience"] = "instructor"
    elif bad == "renamed":
        issuer["output"] = output.with_name("student.zip")
    elif bad == "alias":
        link = output.parent / "link"
        link.symlink_to(issuer["signature"])
        issuer["signature"] = link
    elif bad == "clobber":
        output.write_bytes(b"keep")
    else:
        unrelated = issuer["artifacts"] / builder.catalog.PATHS["Feedback-Check.pyz"]
        unrelated.unlink()
    with pytest.raises(ValueError):
        builder.packet(**issuer)
    if bad == "clobber":
        assert output.read_bytes() == b"keep"
    else:
        assert not issuer["output"].exists()


def test_changed_student_data_after_set_check_cannot_be_packed(issuer, monkeypatch):
    authenticate = builder._authenticate

    def change_after_check(*args):
        result = authenticate(*args)
        student = issuer["artifacts"] / builder.catalog.PATHS["Autograde-Student-Bicycle.zip"]
        student.write_bytes(b"X" * student.stat().st_size)
        return result

    monkeypatch.setattr(builder, "_authenticate", change_after_check)
    with pytest.raises(ValueError, match="묶는 동안"):
        builder.packet(**issuer)
    assert not issuer["output"].exists()


def test_packet_only_has_one_role_and_proof_no_keys_or_comments(issuer):
    report = builder.packet(**issuer)
    assert report["signed"] and report["signature_scope"] == "delivery.json" and not report["production_approved"]
    assert report == builder.packet(**issuer,check=True)
    assert report["artifacts"] == ["Autograde-Student-Bicycle.zip"]
    with ZipFile(issuer["output"]) as archive:
        assert sorted(archive.namelist()) == [
            "delivery.json", "delivery.json.sig", "files/Autograde-Student-Bicycle.zip", "signer.pub"]
        assert b"fixture comment" not in archive.read("signer.pub")
    with issuer["output"].open("ab") as stream:
        stream.write(b".")
    with pytest.raises(ValueError):
        builder.packet(**issuer, check=True)


@pytest.mark.parametrize("corpus", [builder.catalog.GUIDED], indirect=True)
@pytest.mark.parametrize("audience,count", [("student", 1), ("instructor", 4), ("institution", 6)])
def test_guided_issuer_can_only_pack_the_matching_release_and_audience(issuer, audience, count):
    release = builder.catalog.GUIDED
    target = issuer["output"].with_name(builder.packet_name(audience, release))
    issuer.update(audience=audience, output=target)
    with pytest.raises(ValueError, match="파일명"):
        builder.packet(**{**issuer, "release": builder.RELEASE})
    assert not target.exists()
    result = builder.packet(**issuer)
    assert result == builder.packet(**issuer, check=True)
    assert result["release"] == release and result["audience"] == audience
    assert not result["production_approved"] and len(result["artifacts"]) == count
    assert ("workshop.html" in result["artifacts"]) == (audience == "instructor")
    with ZipFile(target) as z:
        assert sorted(name for name in z.namelist() if name.startswith("files/")) == sorted(
            "files/" + name for name in result["artifacts"])
        for name in result["artifacts"]:
            assert z.read("files/" + name) == ("fixture:" + name).encode()

