"""Prepare an offline verifier and pack one signed classroom audience at a time.

No private key, signing service or publishing step. The issuer provides a
detached OpenSSH signature of exactly the reviewed delivery.json. The kit
for checking the files is obtained independently of the files themselves.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_delivery_signature as delivery
    from scripts import feedback_receipt_manifest as catalog
    from scripts import feedback_receipt_view as view
finally:
    sys.path.pop(0)

VERIFY = delivery.CLI
RELEASE = catalog.RELEASE
AUDIENCES = {"student": "Student", "instructor": "Instructor-Only", "institution": "Institution-Only"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def receipt_files(release=RELEASE):
    raw = catalog.pinned_manifest(release)
    files = {
        "delivery.json": raw,
        "Autograde-Verify.pyz": delivery._terminal(raw, False),
        "VERIFY.html": view.render(raw, release),
        "README.md": view.readme(release),
    }
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode("ascii")
    return files


def _match(path, expected):
    with VERIFY["_regular"](path) as (stream, size):
        _require(size == len(expected) and stream.read(size + 1) == expected,
                 f"검증 도구가 원본과 일치하지 않습니다. {path.name}")


def check_receipt(folder: Path, release=RELEASE):
    files = receipt_files(release)
    _require(folder.is_dir() and not folder.is_symlink() and
             {p.name for p in folder.iterdir()} == files.keys(),
             "검증 폴더의 파일 5개와 추가 파일 여부를 확인하세요.")
    for name, data in files.items():
        _match(folder / name, data)
    return _summary(files, release)


def _summary(files, release):
    return {"release": release, "signed": False, "production_approved": False,
            "artifacts": len(catalog.paths(release)),
            "manifest_sha256": sha256(files["delivery.json"]).hexdigest(),
            "sha256sums": sha256(files["SHA256SUMS"]).hexdigest(),
            "verifier_sha256": sha256(files["VERIFY.html"]).hexdigest(),
            "terminal_sha256": sha256(files["Autograde-Verify.pyz"]).hexdigest()}


def _entry(name):
    entry = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = (stat.S_IFREG | 0o600) << 16
    entry.compress_type = ZIP_STORED
    return entry


def _write_archive(archive, data):
    for name, raw in data.items():
        archive.writestr(_entry(name), raw)


def _target(path):
    path = path.absolute()
    _require(path.parent.resolve(strict=True) == path.parent and not os.path.lexists(path),
             "기존 폴더 아래에 비어 있는 새 경로를 지정하세요.")
    return path


def _publish_zip(target, write, existing=False):
    """Compare a staged archive byte-for-byte without parsing the received ZIP."""
    if not existing:
        target = _target(target)
    with TemporaryDirectory(dir=None if existing else target.parent) as work:
        temporary = Path(work) / "bundle.zip"
        with os.fdopen(os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600), "w+b") as handle:
            with ZipFile(handle, mode="w", allowZip64=False) as archive:
                write(archive)
            size = handle.tell()
            handle.seek(0)
            digest = file_digest(handle, "sha256").hexdigest()
        if existing:
            with VERIFY["_regular"](target) as (stream, actual_size):
                _require(size == actual_size and file_digest(stream, "sha256").hexdigest() == digest,
                         "기준 파일에서 만든 묶음과 다릅니다. 전달을 중단하세요.")
        else:
            os.link(temporary, target)
    return {"archive_sha256": digest, "bytes": size}


def _check_originals(root, release):
    raw = catalog.manifest(root, release)
    _require(raw == catalog.pinned_manifest(release), "배포 원본이 검토한 목록과 다릅니다.")
    return raw


def _separate(root, target):
    # Protect the unpacked catalog too. The catalog ZIP and its sibling
    # directory are both fixed source material for this release.
    protected = {Path(name).parts[0] for version in catalog.RELEASES for name in catalog.paths(version).values()}
    protected.update(Path(name).stem for name in tuple(protected) if name.endswith(".zip"))
    _require(not any(target.resolve().is_relative_to(root.resolve() / name) for name in protected),
             "기존 배포본의 바깥에 저장하세요.")


def prepare(artifacts: Path, output: Path, *, release=RELEASE, check=False):
    _check_originals(artifacts, release)
    _separate(artifacts, output)
    if output.suffix.lower() == ".zip":
        files = receipt_files(release)
        return {**_summary(files, release), **_publish_zip(output, lambda z: _write_archive(z, files), check)}
    if check:
        return check_receipt(output, release)
    output = _target(output)
    files = receipt_files(release)
    output.mkdir(mode=0o700)
    for name, data in files.items():
        with os.fdopen(os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data)
    return check_receipt(output, release)


def _authenticate(raw, signature, public_key, fingerprint):
    key = VERIFY["_public_key"](VERIFY["_read"](public_key), fingerprint)
    proof = VERIFY["_signature"](VERIFY["_read"](signature), key, delivery.EVALUATION)
    VERIFY["_authenticate"](raw, proof, key, delivery.EVALUATION)
    return {"delivery.json": raw, "delivery.json.sig": proof,
            "signer.pub": b"ssh-ed25519 " + b64encode(key) + b"\n"}


def _copy_member(archive, path, entry):
    # Hash the exact bytes copied from the same file descriptor. Artifacts
    # may have changed between the initial set check and this second read.
    error = "묶는 동안 배포 파일이 변경되었습니다. " + entry["name"]
    with VERIFY["_regular"](path) as (stream, size):
        _require(size == entry["size"], error)
        digest = sha256()
        with archive.open(_entry("files/" + entry["name"]), "w") as out:
            for start in range(0, size, VERIFY["_CHUNK"]):
                length = min(VERIFY["_CHUNK"], size - start)
                part = stream.read(length)
                _require(len(part) == length, error)
                digest.update(part)
                out.write(part)
        _require(not stream.read(1) and digest.hexdigest() == entry["sha256"], error)


def packet_name(audience, release=RELEASE):
    _require(audience in AUDIENCES and release in catalog.RELEASES, "평가판과 수령 대상을 확인하세요.")
    return f"Autograde-{release}-{AUDIENCES[audience]}.zip"


def packet(artifacts, receipt, audience, signature, public_key, fingerprint, output, *, release=RELEASE, check=False):
    expected = packet_name(audience, release)
    _require(output.name == expected, "수령 대상에 맞는 파일명을 사용하세요. " + expected)
    _separate(artifacts, output)
    _require(not output.absolute().is_relative_to(receipt.absolute()), "검증 폴더 밖에 묶음을 저장하세요.")
    check_receipt(receipt, release)
    raw = _check_originals(artifacts, release)
    proof = _authenticate(raw, signature, public_key, fingerprint)
    members = [item for item in json.loads(raw)["artifacts"] if item["audience"] == audience]
    locations = catalog.paths(release)
    _require(bool(members), "이 수령 대상에게 전달할 파일이 없습니다.")

    def write(archive):
        _write_archive(archive, proof)
        for member in members:
            _copy_member(archive, artifacts / locations[member["name"]], member)

    archive = _publish_zip(output, write, check)
    return {"release": release, "audience": audience, "signed": True, "production_approved": False,
            "signature_scope": "delivery.json", "artifacts": [item["name"] for item in members], **archive}


def _path(value):
    path = Path(os.path.abspath(value))
    try:
        resolved = Path(value).resolve()
    except (OSError, RuntimeError) as exc:
        raise argparse.ArgumentTypeError("읽을 수 있는 경로를 지정하세요.") from exc
    if path != resolved:
        raise argparse.ArgumentTypeError("링크가 아닌 경로를 지정하세요.")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("prepare", "원본 11개를 대조하고 새 검증 폴더 또는 검증 ZIP을 생성합니다."),
        ("check", "원본 11개와 기존 검증 폴더 또는 검증 ZIP을 대조합니다."),
        ("pack", "외부에서 받은 서명과 공개키를 확인하고 한 대상의 새 ZIP을 생성합니다."),
        ("check-pack", "서명과 원본을 재검사하고 전달할 ZIP 전체를 대조합니다."),
    ):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("--release", choices=catalog.RELEASES, action="append",
                         help=f"검증할 평가판 (기본값 {RELEASE})")
        cmd.add_argument("--artifacts", type=_path, required=True, action="append",
                         help="수업 원본 폴더와 기관 검토 2판 ZIP의 상위 폴더")
        cmd.add_argument("--output", type=_path, required=True, action="append", help="생성하거나 확인할 경로")
        if name.endswith("pack"):
            cmd.add_argument("--receipt", type=_path, required=True, action="append", help="검증 폴더")
            cmd.add_argument("--audience", choices=AUDIENCES, required=True, action="append")
            cmd.add_argument("--signature", type=_path, required=True, action="append", help="delivery.json.sig")
            cmd.add_argument("--public-key", type=_path, required=True, action="append", help="서명자의 Ed25519 공개키")
            cmd.add_argument("--fingerprint", required=True, action="append", help="별도로 확인한 공개키 지문")
    options = vars(parser.parse_args(argv))
    action = options.pop("action")
    if options["release"] is None:
        options["release"] = [RELEASE]
    if any(len(value) != 1 for value in options.values()):
        parser.error("각 항목은 한 번씩만 지정하세요.")
    try:
        operation = packet if action.endswith("pack") else prepare
        summary = operation(**{k: v[0] for k, v in options.items()}, check=action.startswith("check"))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"수업 자료 확인 중단 · {exc}\n")
    print(json.dumps({"ok": True, "action": action, **summary}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
