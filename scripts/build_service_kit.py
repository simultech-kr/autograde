"""Assemble a single-edition offline maintenance ZIP from verified, fixed school trial media."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_attachment_check as check, build_attachment_rehearsal as rehearsal
from scripts import build_attachment_update as update
from scripts.build_readiness_update import _archive
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import attachment_guide as guide, attachment_release as release
from scripts.qa_files import _cli_path, _read, _require

EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
ERROR = "기존 학교판과 같은 에디션의 원본, 점검 도구와 출력 위치를 확인하세요."
MAX = 36 << 20


def name(edition):
    _require(edition in EDITIONS, ERROR)
    return f"Autograde-Service-{update.LABEL}-{edition}"


def _verified(path, pin, limit):
    data = _read(path, limit)
    _require(sha256(data).hexdigest() == pin, ERROR)
    return data


def contents(media, edition):
    folder = name(edition)
    # Read only fixed, allowlisted names. Never copy the operator's working directory,
    # offline kit, institution credentials, report files, personal data or signing material.
    installer = f"Autograde-Portal-Review-{update.LABEL}/candidate/portal/Autograde-Portal-{edition}.zip"
    updater = f"{update.FOLDER}/{update.NAME}"
    data = {installer: _verified(media / installer, release.INSTALLERS[edition, 2], 34 << 20),
            updater: _verified(media / updater, update.PIN, 2 << 20),
            rehearsal.NAME: _verified(media / rehearsal.NAME, rehearsal.PIN, 1 << 20)}
    _require(data[updater] == update.package() and rehearsal.PIN == guide.REHEARSAL, ERROR)
    grading = _verified(media / (check.NAME + ".zip"), guide.DIAGNOSTIC, 1 << 20)
    _require(grading == check.assemble()[0], ERROR)
    with ZipFile(BytesIO(grading)) as source:
        for entry in (check.PROGRAM, "check_transfers.py", "START.txt", "SHA256SUMS"):
            key = f"{check.NAME}/{entry}"
            data[key] = source.read(key)
    for page in ("START.html", "Mac.html"):
        data[page] = guide.page(mac=page == "Mac.html", pin=update.PIN, release=release,
                                bundled_edition=edition)
    data["README.txt"] = f"""Autograde · {EDITIONS[edition]} · 기관 내 시험용
학교판 {release.COMMITS[1][:12]} → 연습 ZIP 전송 개선판 {update.LABEL}

1. 공급자에게 별도로 받은 전체 ZIP의 SHA-256과 대조합니다.
2. 새 경로에 한 번만 압축을 풉니다. 압축 안의 서버 ZIP은 그대로 둡니다.
3. {folder} 폴더로 이동합니다.
   Mac은 shasum -a 256 -c SHA256SUMS, Ubuntu는 sha256sum -c SHA256SUMS를 실행합니다.
   모두 OK일 때만 다음 단계로 넘어가세요. 누락이나 불일치가 있으면 배포 원본을 확인합니다.
4. Apple Silicon Mac은 Mac.html, Ubuntu 24.04는 START.html을 엽니다.
   설치 경로와 압축을 푼 자료 폴더를 지정하고 안내대로 빌드 연습부터 진행하세요.

설치 소유자만 사용하세요. 에디션 변경, 신규 설치와 운영 배포에는 사용할 수 없습니다.
기존 학교판의 같은 기종·에디션용 오프라인 캐시 또는 수령한 Portal-Offline.pyz가 필요합니다.
기존 수령 폴더에 이 자료를 추가하지 마세요. 기존 학교판 원본과 백업을 유지하세요.
""".encode()
    data["SHA256SUMS"] = "".join(
        f"{sha256(raw).hexdigest()}  {key}\n" for key, raw in sorted(data.items())).encode()
    return data


def build(media, edition, output, *, verify=False):
    folder = name(edition)
    _require(media.is_absolute() and media.resolve(strict=True) == media and output.is_absolute()
             and output.parent.resolve(strict=True) == output.parent and output.name == folder + ".zip", ERROR)
    data = contents(media, edition)
    raw = _archive({folder + "/" + key: body for key, body in data.items()})
    _require(0 < len(raw) <= MAX, ERROR)
    if not verify:
        _require(not os.path.lexists(output), ERROR)
        with TemporaryDirectory(dir=output.parent, prefix=".service-") as tmp:
            path = Path(tmp) / output.name
            _write(path, raw)
            _require(_read(path, MAX) == raw, ERROR)
            _publish(path, output)
    _require(_read(output, MAX) == raw, ERROR)
    return dict(edition=edition, filename=output.name, sha256=sha256(raw).hexdigest(), bytes=len(raw),
                items=len(data), verified=True, source=release.COMMITS[1], target=release.COMMITS[2],
                installer=release.INSTALLERS[edition, 2], rehearsal=rehearsal.PIN,
                diagnostic=guide.DIAGNOSTIC, updater=update.PIN, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--edition", required=True, choices=EDITIONS)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.media, args.edition, args.output, verify=args.check), sort_keys=True))
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile):
        cli.error(ERROR)
