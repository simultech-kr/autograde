"""Check one institution's .62 source and three .63 ZIPs without staging or opening archives."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom62 as classroom, build_lookup_continuity as final
from scripts.delivery_signature.verify import _regular, _select
from scripts.portal_compact.rebuild import _pins
from scripts.portal_update import lookup_install as release
from scripts.qa_files import _cli_path, _read, _require


def _source(previous, edition, target):
    _require(edition in classroom.EDITIONS and target in classroom.TARGETS,
             "로그인 방식과 원본 서버의 OS·CPU를 확인하세요.")
    name = classroom.filename(target, edition)
    compact = f"Autograde-Compact-{edition}-{target}.zip"
    _require(previous.name in (name, compact), f"기존 설치 원본은 {name} 또는 {compact} 한 개를 지정하세요.")
    if previous.name == compact:
        return _pins(release.previous)[compact], None
    listing = _read(classroom.DELIVERY, 16 << 10)
    _require(sha256(listing).hexdigest() == classroom.DELIVERY_PIN, ".62 배포 목록을 확인하세요.")
    item = _select(listing, name, "institution")
    _require(item["release"] == release.previous.VERSION, ".62 설치 원본의 버전을 확인하세요.")
    return item["sha256"], item["size"]


def check(media, previous, *, edition, target):
    media, previous = _cli_path(media), _cli_path(previous)
    old_pin, old_size = _source(previous, edition, target)
    archives = {
        release.UPDATE: (release.DELIVERIES[release.UPDATE], 21090422),
        final.REPLACEMENT + ".zip": (release.REPLACEMENT_ZIP_PIN, 5403039),
        final.NAME: (final.ARCHIVE_PIN, 255154),
    }
    batch = [(media / Path(name).stem / name, pin, size) for name, (pin, size) in archives.items()]
    batch.append((previous, old_pin, old_size))
    checked, total = {}, 0
    # Keep every descriptor open until the last digest is computed. _regular
    # rechecks the inode, links, size and timestamps on leaving each context.
    with ExitStack() as stack:
        for path, expected, length in batch:
            try:
                stream, size = stack.enter_context(_regular(path))
                _require(0 < size <= 200 << 20 and (length is None or size == length), "크기 불일치")
                digest, remaining = sha256(), size
                while remaining:
                    data = stream.read(min(remaining, 1 << 20))
                    _require(data, "읽기 중단")
                    digest.update(data)
                    remaining -= len(data)
                _require(not stream.read(1) and digest.hexdigest() == expected, "원본 불일치")
            except (OSError, ValueError):
                raise ValueError(f"{path.name} 파일의 위치, 링크 여부, 크기와 SHA-256을 확인하세요.") from None
            checked[path.name] = expected
            total += size
    return dict(checked=True, release=release.VERSION, edition=edition, target=target,
                sha256=checked, bytes_checked=total, signed=False, production_approved=False,
                publisher_verified=False, installation_tested=False, restore_tested=False)


def main(argv=None):
    cli = ArgumentParser(description="기관 서버 복원 준비물 네 개의 원본 지문 대조 · 압축 해제와 설치 없음",
                         allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path, help=".63 갱신·교체·최종 백업 ZIP 폴더의 상위 경로")
    cli.add_argument("--previous", required=True, type=_cli_path, help=".62 통합 설치 ZIP 또는 server/의 Compact ZIP")
    cli.add_argument("--edition", required=True, choices=classroom.EDITIONS)
    cli.add_argument("--target", required=True, choices=classroom.TARGETS)
    args = cli.parse_args(argv)
    try:
        result = check(**vars(args))
    except ValueError as error:
        cli.exit(1, f"원본 대조 중단 · {error}\n")
    except (OSError, KeyError, RuntimeError):
        cli.exit(1, "원본 대조 중단 · 검사 중 파일이 바뀌었거나 배포 목록을 읽을 수 없습니다.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
