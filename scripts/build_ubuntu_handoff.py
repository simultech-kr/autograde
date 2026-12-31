"""Prepare one Ubuntu installation handout from verified media; the catalog needs no staging copies."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_delivery_signature as signatures
from scripts import build_retry_field as field
from scripts.delivery_signature import verify as trust
from scripts.delivery_signature.verify import _CHUNK, _regular, _select
from scripts.institution_receiving.receive import _write, destination
from scripts.portal_installer.ubuntu_handout import render
from scripts.qa_files import _cli_path, _read, _require

EDITIONS = ("standard", "google")
ARCHES = ("amd64", "arm64")
VERSION = field.RELEASE
VERIFY_FILES = ("delivery.json", "VERIFY.html", "Verify.pyz", "SHA256SUMS")
BLOCK = 1 << 20


class Fingerprint:
    """An unseekable ZIP sink keeps catalog and exported ZIP bytes identical."""

    def __init__(self, target=None):
        self.target, self.size = target, 0
        self.full, self.partial, self.chunks = sha256(), sha256(), []

    def write(self, data):
        if self.target is not None:
            _require(self.target.write(data) == len(data), "저장 장치의 여유 공간을 확인하세요.")
        self.full.update(data)
        rest = memoryview(data)
        while rest:
            part = rest[:_CHUNK - self.size % _CHUNK]
            self.partial.update(part)
            self.size += len(part)
            rest = rest[len(part):]
            if self.size % _CHUNK == 0:
                self.chunks.append(self.partial.hexdigest())
                self.partial = sha256()
        return len(data)

    def flush(self):
        if self.target is not None:
            self.target.flush()

    def item(self, name):
        last = [self.partial.hexdigest()] if self.size % _CHUNK else []
        return dict(name=name, audience="institution", release=VERSION, size=self.size,
                    sha256=self.full.hexdigest(), chunks=self.chunks + last)


def filename(edition, arch, *, offline=False):
    _require(edition in EDITIONS and arch in ARCHES, "설치판과 대상 장비의 CPU를 확인하세요.")
    prefix = "Autograde-Ubuntu-Offline" if offline else "Autograde-Ubuntu"
    return f"{prefix}-{VERSION}-{edition}-{arch}.zip"


def _member(archive, name, source, size):
    info = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    info.file_size = size
    digest = sha256()
    with archive.open(info, "w") as out:
        left = size
        while left:
            part = source.read(min(BLOCK, left))
            _require(part, "배포 원본을 모두 읽을 수 없습니다.")
            out.write(part)
            digest.update(part)
            left -= len(part)
        _require(not source.read(1), "배포 원본 크기가 변경됐습니다.")
    return digest.hexdigest()


def _sums(pins):
    return "".join(f"{pins[k]}  {k}\n" for k in sorted(pins)).encode()


def assemble(media, edition, arch, target=None, *, offline=False):
    """Stream already compressed inputs. No source tree, credentials or other edition enter this ZIP."""
    name = filename(edition, arch, offline=offline)
    server = media / field.FOLDER / f"Autograde-Portal-{edition}.zip"
    tool = media / ("Autograde-Ubuntu-Check-" + VERSION) / field.app.PACKAGE.format(arch)
    first, second = field.app.PINS[edition], field.PINS[arch]
    if offline:
        from scripts import build_ubuntu_install as launcher
        from scripts.portal_installer.offline_handout import render as guide
        new = launcher.build()
        html = guide(edition, arch, first, second, sha256(new).hexdigest()).encode()
    else:
        html = render(edition, arch, first, second).encode()
    sink = Fingerprint(target)
    with ZipFile(sink, "w") as archive:
        pins = {"START.html": _member(archive, "START.html", BytesIO(html), len(html))}
        for path, limit, expected in ((server, 34 << 20, first), (tool, field.app.LIMIT, second)):
            with _regular(path) as (stream, size):
                _require(0 < size <= limit, f"{path.name} 크기가 다릅니다.")
                pins[path.name] = _member(archive, path.name, stream, size)
                _require(pins[path.name] == expected, f"{path.name} 원본의 지문이 다릅니다.")
        if offline:
            pins[launcher.NAME] = _member(archive, launcher.NAME, BytesIO(new), len(new))
        sums = _sums(pins)
        _member(archive, "SHA256SUMS", BytesIO(sums), len(sums))
    return sink.item(name)


def manifest(media, *, offline=False):
    items = [assemble(media, ed, cpu, offline=offline) for ed in EDITIONS for cpu in ARCHES]
    return (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=items),
                       sort_keys=True, indent=2) + "\n").encode()


def _files(raw):
    files = {"delivery.json": raw, "VERIFY.html": signatures._page(raw, institution_only=True),
             "Verify.pyz": signatures._terminal(raw, False)}
    files["SHA256SUMS"] = _sums({name: sha256(body).hexdigest() for name, body in files.items()})
    return files


def _folder(folder):
    _require(folder.is_absolute() and folder.resolve(strict=True) == folder and folder.is_dir(),
             "링크가 없는 실제 폴더를 지정하세요.")


def _outside_inputs(media, folder, *extra):
    sources = (media / field.FOLDER, media / ("Autograde-Ubuntu-Check-" + VERSION), *extra)
    _require(not any(parent.samefile(source) for source in sources for parent in (folder, *folder.parents)),
             "설치 원본과 검증 도구 폴더 밖의 경로를 사용하세요.")


def _verify_catalog(output, files):
    _folder(output)
    _require({p.name for p in output.iterdir()} == set(VERIFY_FILES)
             and all(_read(output / name, 1 << 20) == expected for name, expected in files.items()),
             "배포 목록·확인 도구·원본이 일치하지 않습니다.")


def catalog(media, output, *, check, offline=False):
    _folder(output.parent)
    if not check:
        _outside_inputs(media, output.parent)
        _require(not os.path.lexists(output), "새 목록 폴더를 지정하세요.")
    files = _files(manifest(media, offline=offline))
    if not check:
        with destination(output, media / field.FOLDER) as stage:
            for name, data in files.items():
                _write(stage / name, data)
            _verify_catalog(stage, files)
    _verify_catalog(output, files)
    return sha256(files["delivery.json"]).hexdigest()


def verify(artifact, item):
    _require(artifact.name == item["name"], "배포 파일 이름을 확인하세요.")
    _verify_bytes(artifact, item)


def _verify_bytes(artifact, item):
    result = Fingerprint()
    with _regular(artifact) as (stream, size):
        _require(size == item["size"], "기록한 ZIP 크기와 다릅니다.")
        while block := stream.read(BLOCK):
            result.write(block)
    _require(result.item(item["name"]) == item, "기록한 ZIP 지문과 다릅니다.")


def pack(media, catalog_dir, directory, edition, arch, *, check=False, approved=None, offline=False):
    name = filename(edition, arch, offline=offline)
    _folder(directory)
    _folder(catalog_dir)
    _outside_inputs(media, directory, catalog_dir)
    dest = directory / name
    _require(check or not os.path.lexists(dest), "이미 같은 이름의 파일이 있습니다. 덮어쓰지 않습니다.")
    raw = _read(catalog_dir / "delivery.json", 1 << 20)
    _require(approved is None or raw == approved, "서명 확인 후 배포 목록이 변경됐습니다.")
    item = _select(raw, name, "institution")
    _require(item["release"] == VERSION and "chunks" in item, "해당 설치판의 배포 목록을 사용하세요.")
    options = {"offline": True} if offline else {}
    if check:
        _require(assemble(media, edition, arch, **options) == item, "선택한 설치판과 배포 목록이 다릅니다.")
        verify(dest, item)
        return item
    # Only the new temporary file is removed on error. A link atomically claims a
    # previously unused final name, so concurrent packers cannot replace each other.
    with NamedTemporaryFile(dir=directory, prefix=".autograde-pack-", suffix=".part") as tmp:
        _require(assemble(media, edition, arch, tmp, **options) == item, "선택한 설치판과 배포 목록이 다릅니다.")
        tmp.flush()
        os.fsync(tmp.fileno())
        _verify_bytes(Path(tmp.name), item)
        _require(_read(catalog_dir / "delivery.json", 1 << 20) == raw, "작성 중 배포 목록이 변경됐습니다.")
        _require(os.path.samestat(os.fstat(tmp.fileno()), os.lstat(tmp.name)), "임시 파일이 변경됐습니다.")
        os.link(tmp.name, dest, follow_symlinks=False)
    verify(dest, item)
    return item


def issue(media, catalog_dir, directory, edition, arch, *, signature, public_key, fingerprint, offline=False):
    """Create a private three-file handoff. The supplier signs offline, outside this program."""
    name = filename(edition, arch, offline=offline)
    _folder(directory.parent)
    _require(not os.path.lexists(directory), "기존 전달 폴더와 다른 새 경로를 지정하세요.")
    _outside_inputs(media, directory.parent, catalog_dir)
    # Authenticate the whole catalog before writing any files.
    pin = catalog(media, catalog_dir, check=True, offline=offline)
    raw = _read(catalog_dir / "delivery.json", 1 << 20)
    _require(sha256(raw).hexdigest() == pin, "검증 중 배포 목록이 변경됐습니다.")
    key = trust._public_key(_read(public_key, 4096), fingerprint)
    proof = trust._signature(_read(signature, 4096), key, signatures.EVALUATION)
    trust._authenticate(raw, proof, key, signatures.EVALUATION)
    expected = _select(raw, name, "institution")
    # Publish the whole folder together. Strip the local account or e-mail comment.
    with destination(directory, catalog_dir) as stage:
        _write(stage / "publisher.pub", b"ssh-ed25519 " + b64encode(key) + b"\n")
        _write(stage / "delivery.json.sig", proof)
        item = pack(media, catalog_dir, stage, edition, arch, approved=raw, offline=offline)
        _require(item == expected == trust.verify(
            raw, stage / "delivery.json.sig", stage / "publisher.pub", fingerprint,
            stage / name, "institution"), "전달용 파일이 승인한 설치판과 다릅니다.")
        _require({p.name for p in stage.iterdir()} == {"publisher.pub", "delivery.json.sig", name},
                 "전달 폴더에는 서명과 공개키, 선택한 ZIP만 있어야 합니다.")
    return item


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("catalog", "pack", "issue"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--media", required=True, type=_cli_path)
        cmd.add_argument("--catalog", required=True, type=_cli_path)
        cmd.add_argument("--offline-install", action="store_true", help="실제 서버 설치까지 지원하는 오프라인 구성")
        if name == "issue":
            cmd.add_argument("--signature", type=_cli_path, required=True)
            cmd.add_argument("--public-key", type=_cli_path, required=True)
            cmd.add_argument("--fingerprint", required=True, help="별도로 확인한 배포자 공개키 지문")
        else:
            cmd.add_argument("--check", action="store_true", help="기존 결과만 대조합니다.")
        if name in ("pack", "issue"):
            cmd.add_argument("--edition", required=True, choices=EDITIONS)
            cmd.add_argument("--arch", required=True, choices=ARCHES)
            cmd.add_argument("--directory", required=True, type=_cli_path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.action == "catalog":
            pin = catalog(args.media, args.catalog, check=args.check, offline=args.offline_install)
            print(pin, "delivery.json", sep="  ")
        elif args.action == "issue":
            row = issue(args.media, args.catalog, args.directory, args.edition, args.arch, offline=args.offline_install,
                        signature=args.signature, public_key=args.public_key, fingerprint=args.fingerprint)
            print(row["sha256"], row["name"], sep="  ")
            print("평가판 서명 대조 완료 · 지정한 폴더에 저장했습니다. 외부 전송과 기관 승인은 별도입니다.")
            return
        else:
            row = pack(args.media, args.catalog, args.directory, args.edition, args.arch,
                       check=args.check, offline=args.offline_install)
            print(row["sha256"], row["name"], sep="  ")
        print("내부 평가용 · 파일 대조 완료 · 배포자 서명과 기관 승인은 별도로 확인하세요.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
