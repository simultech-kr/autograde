"""Offline recipient check against a fixed manifest embedded by the delivery builder.

OpenSSH verifies signatures. This module never imports the delivery or opens its
archive. An independent fingerprint is mandatory even when a .pub is supplied.
"""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from contextlib import contextmanager
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile


_CHUNK = 8 << 20
_RECIPIENTS = {"instructor": "교수자", "student": "학생", "institution": "기관 담당자"}
_MANIFEST = "검증 도구의 배포 목록을 확인하세요."
_FILE = "파일 경로와 읽기 권한을 확인하세요. 링크나 변경 중인 파일은 검사할 수 없습니다."
_KEY = "Ed25519 공개키와 별도 경로로 받은 SHA256 지문을 확인하세요."
_SIGNATURE = "배포 목록의 서명을 확인할 수 없습니다. 검증 도구와 서명 파일, 배포 구분을 확인하세요."
_CONTENT = "파일의 크기 또는 SHA-256이 다릅니다. 파일을 열지 말고 배포 담당자에게 문의하세요."


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs), _MANIFEST)
    return fields


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)


def _select(manifest, filename, audience):
    _require(isinstance(manifest, bytes) and 0 < len(manifest) <= 1 << 20, _MANIFEST)
    try:
        data = json.loads(manifest.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError(_MANIFEST) from None
    _require(type(data) is dict and set(data) == {"schema", "production_approved", "artifacts"}
             and data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False
             and type(data["artifacts"]) is list and 1 <= len(data["artifacts"]) <= 256, _MANIFEST)
    items, names = {}, set()
    fields = {"name", "sha256", "size", "audience", "release"}
    for item in data["artifacts"]:
        _require(type(item) is dict and set(item) in (fields, fields | {"chunks"}), _MANIFEST)
        name, size = item["name"], item["size"]
        _require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,254}", name)
                 and name.casefold() not in names and _digest(item["sha256"])
                 and type(size) is int and 0 < size <= 8 << 30
                 and isinstance(item["audience"], str) and item["audience"] in _RECIPIENTS
                 and isinstance(item["release"], str)
                 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", item["release"]), _MANIFEST)
        if "chunks" in item:
            chunks = item["chunks"]
            _require(type(chunks) is list and len(chunks) == (size + _CHUNK - 1) // _CHUNK
                     and all(_digest(chunk) for chunk in chunks), _MANIFEST)
        names.add(name.casefold())
        items[name] = item
    _require(filename in items, "배포 목록에 있는 원래 파일 이름을 사용하세요.")
    _require(items[filename]["audience"] == audience, "선택한 수령 대상과 파일이 일치하지 않습니다.")
    return items[filename]


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def _regular(path):
    path = Path(path).absolute()
    _require(path.anchor == "/" and ".." not in path.parts
             and all(stat.S_ISDIR(p.lstat().st_mode) for p in reversed(path.parents)), _FILE)
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, _FILE)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        _require(_stamp(before) == _stamp(os.fstat(stream.fileno())), _FILE)
        yield stream, before.st_size
        _require(_stamp(before) == _stamp(os.fstat(stream.fileno())) == _stamp(path.lstat()), _FILE)


def _read(path):
    with _regular(path) as (stream, size):
        _require(0 < size <= 4096, _FILE)
        data = stream.read(size + 1)
        _require(len(data) == size, _FILE)
        return data


def _wire(data):
    return len(data).to_bytes(4, "big") + data


def _decode(encoded, message):
    try:
        raw = b64decode(encoded, validate=True)
    except ValueError:
        raise ValueError(message) from None
    _require(b64encode(raw) == encoded, message)
    return raw


def _public_key(data, fingerprint):
    match = re.fullmatch(rb"ssh-ed25519[ \t]+([a-zA-Z0-9+/]{68})(?:[ \t]+[^\x00-\x1f\x7f]*)?(?:\r?\n)?", data)
    _require(match and isinstance(fingerprint, str) and re.fullmatch(r"SHA256:[a-zA-Z0-9+/]{43}", fingerprint), _KEY)
    blob = _decode(match[1], _KEY)
    _require(blob == _wire(b"ssh-ed25519") + _wire(blob[-32:]), _KEY)
    actual = b"SHA256:" + b64encode(sha256(blob).digest()).rstrip(b"=")
    _require(hmac.compare_digest(actual, fingerprint.encode("ascii")), _KEY)
    return blob


def _signature(data, key, namespace):
    # Restrict the envelope to the same SSHSIG profile as the offline browser.
    # OpenSSH performs the cryptographic check over the exact manifest bytes.
    data = data.replace(b"\r\n", b"\n")
    match = re.fullmatch(rb"-----BEGIN SSH SIGNATURE-----\n((?:[A-Za-z0-9+/=]+\n)+)-----END SSH SIGNATURE-----\n?", data)
    _require(match, _SIGNATURE)
    raw = _decode(match[1].replace(b"\n", b""), _SIGNATURE)
    expected = (b"SSHSIG" + (1).to_bytes(4, "big") + _wire(key) + _wire(namespace.encode("ascii"))
                + _wire(b"") + _wire(b"sha512") + _wire(_wire(b"ssh-ed25519") + _wire(raw[-64:])))
    _require(raw == expected, _SIGNATURE)
    return data.removesuffix(b"\n") + b"\n"


def _authenticate(manifest, signed, key, namespace):
    # Do not pass the caller's public key comment, paths, environment, or
    # agent socket to OpenSSH. Verify only immutable snapshots of both inputs.
    with tempfile.TemporaryDirectory(prefix="autograde-verify-") as folder:
        root = Path(folder).resolve(strict=True)
        (root / "allowed").write_bytes(b"publisher ssh-ed25519 " + b64encode(key) + b"\n")
        (root / "signature").write_bytes(signed)
        try:
            completed = subprocess.run(
                ["/usr/bin/ssh-keygen", "-Y", "verify", "-f", "allowed", "-I", "publisher",
                 "-n", namespace, "-s", "signature"], input=manifest, cwd=root,
                env={"HOME": str(root), "LC_ALL": "C"}, timeout=15, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("OpenSSH의 ssh-keygen 서명 검증 기능을 실행할 수 없습니다.") from None
        _require(completed.returncode == 0, _SIGNATURE)


def _check_content(path, item):
    with _regular(path) as (stream, size):
        _require(size == item["size"], _CONTENT)
        digest = sha256()
        for index, start in enumerate(range(0, size, _CHUNK)):
            expected = min(_CHUNK, size - start)
            part = stream.read(expected)
            _require(len(part) == expected, _CONTENT)
            if "chunks" in item:
                _require(sha256(part).hexdigest() == item["chunks"][index], _CONTENT)
            digest.update(part)
        _require(not stream.read(1) and digest.hexdigest() == item["sha256"], _CONTENT)


def verify(manifest: bytes, signature: Path, public_key: Path, fingerprint: str,
           artifact: Path, audience: str, *, practice=False) -> dict:
    """Verify one audience-bound delivery. Practice is fixed at build time."""
    _require(os.name == "posix" and type(practice) is bool, "Ubuntu 또는 macOS에서 검증 도구를 실행하세요.")
    namespace = "autograde-practice-v1@simultech-kr" if practice else "autograde-evaluation-v1@simultech-kr"
    try:
        item = _select(manifest, Path(artifact).name, audience)
        key = _public_key(_read(public_key), fingerprint)
        signed = _signature(_read(signature), key, namespace)
        _authenticate(manifest, signed, key, namespace)
        _check_content(artifact, item)
    except (OSError, TypeError, RuntimeError, UnicodeError):
        raise ValueError(_FILE) from None
    return item


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "필수 항목을 한 번씩 입력하고 수령 대상을 확인하세요.\n")


def main(manifest: bytes, argv=None, *, practice=False) -> int:
    label = "서명 검증 연습용" if practice else "기관 평가판"
    parser = _Parser(allow_abbrev=False, description=f"Autograde {label} · 오프라인 배포 파일 확인")
    parser.add_argument("--signature", type=Path, help="배포 목록의 SSH 서명 파일", action="append", required=True)
    parser.add_argument("--public-key", type=Path, help="배포자 Ed25519 공개키 파일", action="append", required=True)
    parser.add_argument("--fingerprint", help="별도 경로로 확인한 SHA256 공개키 지문", action="append", required=True)
    parser.add_argument("--artifact", type=Path, help="확인할 배포 파일", action="append", required=True)
    parser.add_argument("--audience", choices=tuple(_RECIPIENTS), help="수령 대상", action="append", required=True)
    args = vars(parser.parse_args(argv))
    if any(len(values) != 1 for values in args.values()):
        parser.error("duplicate argument")
    try:
        result = verify(manifest, **{k: v[0] for k, v in args.items()}, practice=practice)
    except ValueError as exc:
        print(f"{label} 확인 실패 · {exc}", file=sys.stderr)
        return 1
    print(f'{label} 확인 완료 · {_RECIPIENTS[result["audience"]]} · {result["release"]} · {result["name"]}')
    print("연습용 키의 결과로 실제 배포자를 확인할 수 없습니다." if practice else
          "배포자 서명과 파일이 일치합니다. 정식 배포 승인은 별도입니다.")
    return 0
