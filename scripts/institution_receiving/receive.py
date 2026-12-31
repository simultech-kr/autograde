"""Verify an independent evaluation manifest before copying the seven reviewed files."""
from base64 import b64encode
from contextlib import ExitStack, contextmanager
import ctypes
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

if __package__:
    from scripts.delivery_signature import verify as verifier
else:  # Module embedded in the independent zipapp
    import verifier

RELEASE = "R10.49.50"
NAMESPACE = "autograde-evaluation-v1@simultech-kr"
HEAD = {"delivery.json", "publisher.pub", "delivery.json.sig"}
PIN = "f9e671f5cacee5bd5f2abcf774f8d330aabca5710e605e708859b5798bdc82e6"


def items(raw):
    verifier._require(sha256(raw).hexdigest() == PIN, "검증 도구의 기관 평가 목록을 확인하세요.")
    entries = json.loads(raw)["artifacts"]
    rows = [verifier._select(raw, row["name"], "institution") for row in entries]
    verifier._require(len(rows) == 7 and all(row["release"] == RELEASE and "chunks" in row for row in rows),
                      "같은 판의 기관 평가 파일 목록이 필요합니다.")
    return rows


def _directory(folder, expected, subdir=None):
    error = "전달 폴더의 파일 이름과 개수, 링크 여부를 확인하세요. 다른 자료는 별도로 보관하세요."
    before = folder.lstat()
    verifier._require(stat.S_ISDIR(before.st_mode) and folder.resolve(strict=True) == folder, error)
    seen = {}
    for entry in folder.iterdir():
        info = entry.lstat()
        if entry.name == subdir:
            verifier._require(stat.S_ISDIR(info.st_mode), error)
        else:
            verifier._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, error)
            if entry.name == ".DS_Store":
                continue
        verifier._require(entry.name in expected, error)
        seen[entry.name] = verifier._stamp(info)
    verifier._require(seen.keys() == expected, error)
    return verifier._stamp(before), seen


def _file(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb")


def _write(path, data):
    with _file(path) as dest:
        dest.write(data)
        dest.flush()
        os.fsync(dest.fileno())


def _transfer(source, row, dest):
    name = row["name"]
    error = f"{name}의 크기 또는 내용이 다릅니다. 파일을 열지 말고 원본을 다시 받으세요."
    digest = sha256()
    for offset, expected in enumerate(row["chunks"]):
        part = source.read(verifier._CHUNK)
        verifier._require(len(part) == min(verifier._CHUNK, row["size"] - offset * verifier._CHUNK)
                          and sha256(part).hexdigest() == expected, error)
        digest.update(part)
        if dest is not None:
            dest.write(part)
    verifier._require(not source.read(1) and digest.hexdigest() == row["sha256"], error)
    if dest is not None:
        dest.flush()
        os.fsync(dest.fileno())


def inspect_files(raw, source, target=None):
    rows = items(raw)
    names = {row["name"] for row in rows}
    original = _directory(source, names)
    with ExitStack() as stack:
        inputs = [stack.enter_context(verifier._regular(source / row["name"])) for row in rows]
        for row, (stream, size) in zip(rows, inputs, strict=True):
            verifier._require(size == row["size"], f'{row["name"]}의 크기가 다릅니다. 원본을 다시 받으세요.')
            if target is None:
                _transfer(stream, row, None)
            else:
                with _file(target / row["name"]) as dest:
                    _transfer(stream, row, dest)
        if target is not None:
            # Re-read the copy before releasing the source descriptors. This
            # also checks files read first if the medium changed during copy.
            inspect_files(raw, target)
    verifier._require(_directory(source, names) == original, "확인 중 원본 폴더가 변경되었습니다.")
    return rows


def _publish(stage, output):
    # Ordinary os.rename would overwrite an empty folder that appears during the scan.
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(stage), os.fsencode(output)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        code = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        code = libc.renameat2(-100, src, -100, dst, 1)  # RENAME_NOREPLACE
    else:
        raise ValueError("새 폴더에 복사하려면 Ubuntu 또는 macOS의 로컬 디스크를 사용하세요.")
    if code:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


@contextmanager
def destination(output, source):
    if output is None:
        yield None
        return
    output = output.absolute()
    verifier._require(output.parent.resolve(strict=True) == output.parent and not output.is_relative_to(source)
                      and not any(p.samefile(source) for p in output.parents) and not os.path.lexists(output),
                      "원본 밖의 실제 경로에 아직 없는 새 폴더를 지정하세요.")
    with TemporaryDirectory(dir=output.parent, prefix=".ag-receive-") as temp:
        stage = Path(temp) / "review"
        stage.mkdir(mode=0o700)
        yield stage
        _publish(stage, output)


def authorize(raw, proof, public_key, fingerprint):
    key = verifier._public_key(public_key, fingerprint)
    signed = verifier._signature(proof, key, NAMESPACE)
    verifier._authenticate(raw, signed, key, NAMESPACE)
    return {"delivery.json": raw, "publisher.pub": b"ssh-ed25519 " + b64encode(key) + b"\n",
            "delivery.json.sig": signed}


def receive(raw, received, fingerprint, output=None):
    root = received.absolute()
    items(raw)
    original = _directory(root, HEAD | {"artifacts"}, "artifacts")
    with ExitStack() as read_headers:
        header = {}
        for name in sorted(HEAD):
            src, size = read_headers.enter_context(verifier._regular(root / name))
            limit = len(raw) if name == "delivery.json" else 4096
            verifier._require(0 < size <= limit, f"전달받은 {name} 파일의 크기를 확인하세요.")
            header[name] = src.read(size + 1)
            verifier._require(len(header[name]) == size, f"전달받은 {name} 파일이 바뀌었습니다.")
        verifier._require(header["delivery.json"] == raw, "전달받은 목록이 검증 도구의 목록과 다릅니다.")
        authorize(raw, header["delivery.json.sig"], header["publisher.pub"], fingerprint)
        with destination(output, root) as stage:
            target = stage / "artifacts" if stage else None
            if target:
                target.mkdir(mode=0o700)
            rows = inspect_files(raw, root / "artifacts", target)
            read_headers.close()
            verifier._require(_directory(root, HEAD | {"artifacts"}, "artifacts") == original,
                              "확인 중 전달 폴더가 변경되었습니다.")
            receipt = dict(schema="autograde.institution-receipt.v1", release=RELEASE,
                           verified_at_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           artifacts=[{k: v for k, v in row.items() if k != "chunks"} for row in rows],
                           signer_fingerprint=fingerprint, manifest_sha256=sha256(raw).hexdigest(),
                           signature_sha256=sha256(header["delivery.json.sig"]).hexdigest(),
                           signature_verified=True, receipt_signed=False, production_approved=False)
            if stage:
                _write(stage / "receipt.json", (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode())
    return receipt


def main(raw, argv=None):
    os.umask(0o077)
    parser = verifier._Parser(allow_abbrev=False, description="기관 평가판 전체 서명과 파일 7개를 로컬에서 확인합니다.")
    parser.add_argument("--received", type=Path, action="append", required=True, help="발행자가 전달한 폴더")
    parser.add_argument("--fingerprint", action="append", required=True, help="별도 경로로 확인한 공개키 지문")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", action="append", type=Path, help="일치한 파일과 확인 기록을 저장할 새 폴더")
    mode.add_argument("--check", action="store_true", help="복사하지 않고 확인만 합니다.")
    opts = parser.parse_args(argv)
    if any(len(arg) != 1 for arg in [opts.received, opts.fingerprint, opts.output or [None]]):
        parser.error("duplicate option")
    try:
        receive(raw, opts.received[0], opts.fingerprint[0], None if opts.check else opts.output[0])
    except (ValueError, OSError, RuntimeError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "원본과 저장 경로, 빈 공간, 권한을 확인하세요."
        print(f"기관 자료 확인 중단 · {reason}", file=sys.stderr)
        return 1
    print(f"{RELEASE} · 발행자 서명과 파일 7개 일치 · 실수업과 재배포 승인은 별도입니다.")
    if opts.check:
        print("복사하거나 저장하지 않았습니다. 별도로 보관하려면 --output으로 다시 확인하세요.")
    else:
        print("새 폴더에서 artifacts/START.html을 열고 02 설치·갱신 또는 03 실습실 점검을 선택하세요.")
    return 0
