"""Recreate one issued R10.49.61 server ZIP offline, without a .60 installation.

The .61 update supplies the server. The compact builder checks the original
.50 and .18 offline dependencies. Only the selected installation is published.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_compact_portal as compact, build_server_delivery as server
from scripts.check_ide_update import _archives
from scripts.delivery_signature.verify import _regular, _require
from scripts.institution_receiving import receive
from scripts.maintenance.qa_run import attempt
from scripts.portal_update import ide_release as spec
from scripts.qa_files import _cli_path, _read


NUMBER = 61
EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
ASSETS = ROOT / "docs/testing/assets/compact61"


def _names(edition, target):
    _require(edition in EDITIONS and target in TARGETS, "설치판과 대상 장비를 확인하세요.")
    return (f"Autograde-Compact-{edition}-{target}.zip",
            f"Autograde-Server-{spec.VERSION}-{edition}-{target}.zip")


def _pins():
    """The compact builder's single-profile SHA256SUMS is not the published index."""
    indexes = []
    for i, (path, pin) in enumerate((("SHA256SUMS", spec.SUMS_PIN), ("delivery.sha256", spec.DELIVERY_PIN))):
        raw = _read(ASSETS / path, 4096)
        _require(sha256(raw).hexdigest() == pin, f"{path} 지문이 다릅니다.")
        rows = dict((name, value) for value, name in (line.split("  ") for line in raw.decode("ascii").splitlines()))
        expected = {_names(ed, cpu)[i] for ed in EDITIONS for cpu in TARGETS}
        _require(rows.keys() == expected | {"START.html"} and compact.sums(rows) == raw,
                 f"{path}에 설치본 6개의 원본 목록이 필요합니다.")
        del rows["START.html"]
        indexes.append(rows)
    inner, outer = indexes
    _require({**outer, spec.UPDATE: spec.DELIVERIES[spec.UPDATE]} == spec.DELIVERIES,
             "발행한 통합 설치본과 배포 목록이 일치하지 않습니다.")
    return inner, outer


def assemble(media, scratch, *, edition, target):
    """Build in the private attempt directory. Leave even a mismatched candidate there."""
    inner, name = _names(edition, target)
    pins, deliveries = _pins()
    preview, kits = scratch / "preview", scratch / "kits"
    preview.mkdir(mode=0o700)
    for selected, data in _archives(media, spec):
        if selected == edition:
            receive._write(preview / f"Autograde-Operations-{edition}-trial.tar.gz", data)
    compact.build(media, preview, kits, release_number=NUMBER, edition=edition, target=target)
    raw, info = server.assemble(kits, pins, server.commands(NUMBER), edition, target, release=spec)
    receive._write(scratch / name, raw)
    _require(info["files"][inner] == pins[inner] and info["sha256"] == deliveries[name]
             and sha256(raw).hexdigest() == deliveries[name], "다시 만든 통합 설치본이 발행 원본과 다릅니다.")
    return dict(file=name, sha256=deliveries[name], size=len(raw), compact_sha256=pins[inner],
                update_sha256=spec.DELIVERIES[spec.UPDATE], release=spec.VERSION,
                edition=edition, target=target, signed=False, redistribution_approved=False,
                production_approved=False)


def rebuild(media, output, *, edition, target, verify_only=False):
    """Publish one verified ZIP or keep only the check records for a trial."""
    _, name = _names(edition, target)
    media, output = _cli_path(media), _cli_path(output)
    _require(media.is_dir() and media.resolve(strict=True) == media, "배포 원본의 실제 폴더를 지정하세요.")
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
             and not any(parent.samefile(media) for parent in output.parents),
             "배포 원본 밖에 아직 없는 새 출력 폴더를 지정하세요.")
    with attempt(output, media) as (scratch, result):
        parent = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            work = scratch.lstat()
            report = assemble(media, scratch, edition=edition, target=target)
            candidate = scratch / name
            with _regular(candidate) as (stream, size):
                _require(0 < size <= 160 << 20 and size == report["size"] and report["file"] == name
                         and file_digest(stream, "sha256").hexdigest() == spec.DELIVERIES[name] == report["sha256"],
                         "저장한 설치본의 크기 또는 지문이 다릅니다.")
                verified = os.fstat(stream.fileno())
            _require(os.path.samestat(output.lstat(), os.fstat(parent)) and os.path.samestat(scratch.lstat(), work)
                     and os.path.samestat(candidate.lstat(), verified), "검사한 설치본 또는 출력 경로가 바뀌었습니다.")
            if not verify_only:
                # Atomic no-replace rename. A partial ZIP is never visible at its final name.
                receive._publish(candidate, output / name)
                os.fsync(parent)
                _require(os.path.samestat((output / name).lstat(), verified), "게시한 파일이 교체되었습니다.")
            temp_bytes = sum(p.stat().st_size for p in scratch.rglob("*") if not p.is_symlink() and p.is_file())
            result.update(report, passed=True, zip_retained=not verify_only, temporary_file_bytes=temp_bytes)
        finally:
            os.close(parent)
    return dict(result, scratch_removed=True)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--edition", required=True, choices=EDITIONS)
    cli.add_argument("--target", required=True, choices=TARGETS)
    cli.add_argument("--output", required=True, type=_cli_path)
    cli.add_argument("--verify-only", action="store_true",
                     help="일치 확인 후 시험용 ZIP까지 정리하고 검증 기록만 보관합니다.")
    args = cli.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12) or os.name != "posix" or os.geteuid() == 0:
        cli.error("일반 계정에서 Python 3.12를 사용하세요.")
    os.umask(0o077)
    try:
        report = rebuild(**vars(args))
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile) as exc:
        cli.exit(1, f"재조립 중단 · {exc}\n생성된 작업 폴더는 확인을 위해 보존됩니다.\n")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
