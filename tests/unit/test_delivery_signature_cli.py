"""Native OpenSSH round trips with disposable keys and synthetic handoff files."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
from types import SimpleNamespace

import pytest


SSH = "/usr/bin/ssh-keygen"
pytestmark = pytest.mark.skipif(os.name != "posix" or not Path(SSH).is_file(), reason="Needs OpenSSH on POSIX")
MODULE = Path(__file__).resolve().parents[2] / "scripts/delivery_signature/verify.py"
cli = runpy.run_path(str(MODULE))
verify = cli["verify"]
main = cli["main"]
EVALUATION = "autograde-evaluation-v1@simultech-kr"
PRACTICE = "autograde-practice-v1@simultech-kr"


def encode(items):
    return (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=items),
                       separators=(",", ":"), sort_keys=True) + "\n").encode()


@pytest.fixture
def delivery(tmp_path):
    root = tmp_path.resolve() / "비공개 학교 ; $(untrusted)"
    root.mkdir()
    public, signature = root / "key.pub", root / "release.json.sig"
    artifact = root / "Autograde-Test-R9.7.zip"
    content = b"archives are not opened or executed"
    artifact.write_bytes(content)
    entry = dict(name=artifact.name, size=len(content), sha256=sha256(content).hexdigest(),
                 audience="instructor", release="R9.7")
    another = dict(entry, name="Signal-Practice.html", audience="student")
    data = encode([entry, another])

    def ssh(*args, stdin=None):
        return subprocess.run([SSH, *args], cwd=root, input=stdin, timeout=12, check=True,
                              capture_output=True, env={"HOME": str(root), "LC_ALL": "C"}).stdout

    for key in ("key", "unrelated"):
        ssh("-q", "-t", "ed25519", "-N", "", "-C", "private-comment", "-f", key)
    fingerprint = ssh("-lf", "key.pub").decode().split()[1]

    def sign(data, namespace=EVALUATION, key="key", options=()):
        signed = ssh("-Y", "sign", "-n", namespace, "-f", key, *options, stdin=data)
        signature.write_bytes(signed)
        return signed

    sign(data)
    args = dict(signature=signature, public_key=public, fingerprint=fingerprint, artifact=artifact, audience="instructor")
    flags = [value for k, v in args.items() for value in ("--" + k.replace("_", "-"), str(v))]
    return SimpleNamespace(root=root, data=data, args=args, flags=flags, sign=sign, entry=entry,
                           artifact=artifact, public=public, signature=signature, fingerprint=fingerprint)


def test_native_signature_and_independent_fingerprint(delivery, capsys):
    d = delivery
    assert verify(d.data, **d.args) == d.entry
    d.public.write_bytes(d.public.read_bytes().replace(b"private-comment\n", b"other comment\r\n"))
    d.signature.write_bytes(d.signature.read_bytes().replace(b"\n", b"\r\n"))
    assert main(d.data, d.flags) == 0
    output = capsys.readouterr()
    assert not output.err and d.artifact.name in output.out and "교수자" in output.out
    assert d.root.name not in output.out and d.fingerprint not in output.out and "other comment" not in output.out


@pytest.mark.parametrize("namespace,practice", [(PRACTICE, False), (EVALUATION, True), ("file", False)])
def test_wrong_channel_and_replay_are_denied(delivery, namespace, practice):
    d = delivery
    d.sign(d.data, namespace)
    with pytest.raises(ValueError):
        verify(d.data, **d.args, practice=practice)


def test_practice_never_says_publisher_was_authenticated_and_cannot_be_selected_by_argv(delivery, capsys):
    d = delivery
    d.sign(d.data, PRACTICE)
    assert main(d.data, d.flags, practice=True) == 0
    output = capsys.readouterr().out
    assert "연습용" in output and "실제 배포자를 확인할 수 없습니다" in output
    with pytest.raises(SystemExit) as exc:
        main(d.data, [*d.flags, "--practice"])
    assert exc.value.code == 2


def test_signed_bytes_must_match_exactly_even_when_json_parses_identically(delivery):
    d = delivery
    with pytest.raises(ValueError):
        verify(d.data + b" ", **d.args)
    d.sign(d.data, key="unrelated")
    with pytest.raises(ValueError):
        verify(d.data, **d.args)
    d.public.write_bytes((d.root / "unrelated.pub").read_bytes())
    with pytest.raises(ValueError):
        verify(d.data, **d.args)


@pytest.mark.parametrize("fingerprint", ["", "*", "SHA256:", "SHA256:" + "X"*43, "sha256:" + "A"*43,
                                          "SHA256:" + "A"*43 + "=", "SHA256:한글"])
def test_missing_or_incorrect_trust_anchor(delivery, fingerprint):
    with pytest.raises(ValueError):
        verify(delivery.data, **dict(delivery.args, fingerprint=fingerprint))


@pytest.mark.parametrize("change", [
    lambda key: key + key,
    lambda key: b'command="untrusted" ' + key,
    lambda key: key.replace(b"ssh-ed25519", b"ssh-rsa"),
    lambda key: key.replace(b"private-comment", b"comment\x00extra"),
    lambda key: b"ssh-ed25519 " + b"A"*68,
    lambda key: b"\n" + key,
    lambda key: key + b"extra",
    lambda key: key + b"x"*4096,
])
def test_malformed_key_never_reaches_subprocess(delivery, monkeypatch, change):
    d = delivery
    d.public.write_bytes(change(d.public.read_bytes()))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("invalid key passed to OpenSSH"))
    with pytest.raises(ValueError):
        verify(d.data, **d.args)


@pytest.mark.parametrize("cause", ["broken", "trailing", "two", "bad-header", "signature-bit", "invalid-format",
                                    "truncated", "wrong-hash"])
def test_invalid_or_out_of_profile_signature(delivery, cause):
    d = delivery
    raw = d.signature.read_bytes()
    lines = raw.splitlines()
    payload = b64decode(b"".join(lines[1:-1]))
    if cause == "wrong-hash":
        d.sign(d.data, options=("-O", "hashalg=sha256"))
    else:
        bad = {
            "broken": b"\x00",
            "trailing": raw + b"junk",
            "two": raw + raw,
            "bad-header": raw.replace(b"BEGIN", b"OTHER"),
            "signature-bit": b"\n".join([lines[0], b64encode(payload[:-1] + bytes([payload[-1] ^ 1])), lines[-1]]),
            "invalid-format": b"\n".join([lines[0], b64encode(payload + b"extra"), lines[-1]]),
            "truncated": raw[:-8],
        }[cause]
        d.signature.write_bytes(bad)
    with pytest.raises(ValueError):
        verify(d.data, **d.args)


def test_asserts_recipient_size_and_basename_before_accepting_any_payload(delivery):
    d = delivery
    with pytest.raises(ValueError):
        verify(d.data, **dict(d.args, audience="student"))
    renamed = d.root / "Unknown.zip"
    renamed.write_bytes(d.artifact.read_bytes())
    with pytest.raises(ValueError):
        verify(d.data, **dict(d.args, artifact=renamed))
    for altered in (b"", b"x"*d.entry["size"], b"x"*(d.entry["size"]+1)):
        d.artifact.write_bytes(altered)
        with pytest.raises(ValueError):
            verify(d.data, **d.args)


def test_streamed_full_and_chunk_hashes_are_both_checked(delivery):
    d = delivery
    data = b"a" * (8 << 20) + b"tail"
    d.artifact.write_bytes(data)
    chunks = [sha256(data[:-4]).hexdigest(), sha256(data[-4:]).hexdigest()]
    complete = dict(d.entry, sha256=sha256(data).hexdigest(), chunks=chunks, size=len(data))
    signed = encode([complete])
    d.sign(signed)
    assert verify(signed, **d.args) == complete
    for patch in ({"chunks": chunks[::-1]}, {"chunks": []}, {"sha256": "0"*64}):
        invalid = encode([dict(complete, **patch)])
        d.sign(invalid)
        with pytest.raises(ValueError):
            verify(invalid, **d.args)


@pytest.mark.parametrize("field", ["signature", "public_key", "artifact"])
@pytest.mark.parametrize("kind", ["folder", "symlink", "hardlink", "fifo", "parent"])
def test_regular_single_files_only(delivery, field, kind):
    d = delivery
    path = d.args[field]
    if kind == "parent":
        alias = d.root.parent / "linked-parent"
        alias.symlink_to(d.root, target_is_directory=True)
        d.args[field] = alias / path.name
    else:
        moved = path.rename(path.with_name("other"))
        if kind == "folder":
            path.mkdir()
        elif kind == "symlink":
            path.symlink_to(moved)
        elif kind == "hardlink":
            os.link(moved, path)
        else:
            os.mkfifo(path)
    with pytest.raises(ValueError):
        verify(d.data, **d.args)


def test_replaced_during_digest_verification_is_not_the_verified_artifact(delivery, monkeypatch):
    d = delivery
    original = os.fdopen
    swapped = []

    def replace(fd, *args, **kwargs):
        handle = original(fd, *args, **kwargs)
        if not swapped and os.path.samestat(os.fstat(fd), d.artifact.stat()):
            saved = d.artifact.rename(d.root / "backup")
            d.artifact.write_bytes(saved.read_bytes())
            swapped.append(True)
        return handle

    monkeypatch.setattr(os, "fdopen", replace)
    with pytest.raises(ValueError):
        verify(d.data, **d.args)
    assert swapped


def test_signed_manifest_still_requires_reviewed_shape(delivery):
    d = delivery
    invalid = [
        b'{"secret":"private-comment"}', b"\xff", d.data.replace(b"false", b"true"),
        d.data.replace(b'"size":', b'"size":42,"size":'), encode([d.entry, d.entry]),
        encode([d.entry, dict(d.entry, name="../bad")]),
        encode([dict(d.entry, size=True)]), encode([dict(d.entry, extra=23)]),
    ]
    for manifest in invalid:
        d.sign(manifest)
        with pytest.raises(ValueError):
            verify(manifest, **d.args)


def test_cli_rejects_missing_arguments_duplicates_and_abbreviations_without_leaks(delivery, capsys):
    d = delivery
    for flags in (d.flags[:-2], [*d.flags, "--fingerprint", "extra-secret"],
                  ["--sig", *d.flags[1:]], [*d.flags[:-1], "extra-secret"]):
        with pytest.raises(SystemExit) as exc:
            main(d.data, flags)
        assert exc.value.code == 2
    d.signature.rename(d.root / "hidden")
    assert main(d.data, d.flags) == 1
    output = capsys.readouterr().err
    assert all(word not in output for word in ("extra-secret", str(d.root), d.fingerprint, "private-comment"))


def test_subprocess_never_receives_user_paths_environment_or_agent(delivery, monkeypatch):
    d = delivery
    run = subprocess.run
    recorded = []
    monkeypatch.setenv("SSH_AUTH_SOCK", "unwanted")
    monkeypatch.setenv("SSH_ASKPASS", "unwanted")
    monkeypatch.setenv("PATH", "/not-used")

    def inspect(cmd, **options):
        assert cmd[0] == SSH and cmd[1:3] == ["-Y", "verify"] and not options.get("shell")
        assert options["input"] == d.data
        assert set(options["env"]) == {"LC_ALL", "HOME"}
        folder = Path(options["cwd"])
        recorded.append(folder)
        assert not (folder.stat().st_mode & 0o077)
        assert b"private-comment" not in (folder / "allowed").read_bytes()
        assert not any(str(d.root) in item for item in cmd)
        return run(cmd, **options)

    monkeypatch.setattr(subprocess, "run", inspect)
    assert verify(d.data, **d.args) == d.entry
    assert recorded and not recorded[0].exists()
