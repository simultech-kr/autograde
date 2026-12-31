"""Compare two superseded Mac preview expansions to retained ZIPs. Read-only by default."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.ide import check_receipt_delivery as delivery
from scripts.maintenance import verified_builds as builds
from scripts.qa_files import _read, _require


# No discovery. In particular, never accept dist/Autograde IDE.app, an
# incomplete expansion, another OS, a new build checkpoint or a loose ZIP.
PREVIEWS = {
    "mac-classroom-0.5.23": ("0.5.23", "2ccb27be3e8b94f77511422c5510faade83f391b5dc9917687e91a8ce61c0998"),
    "local-practice-0.5.25": ("0.5.25", "415988eac3f708f979b323537f68917be09e0bf951871312130afec7c3976b3a"),
}
APP = builds.APP
ARCHIVE = APP + ".zip"
SUMS = ARCHIVE + ".sha256"
CHANGED = "원본 또는 검사 기록이 변경됐습니다."
LATEST = "최신 Mac 시험판과 검증 기록을 확인하세요."


def _current(root, now):
    """Require the complete 0.5.46 delivery and matching recorded build result."""
    media = root.parent / "output"
    folder, archive, pin, _, extras = delivery.KITS["mac"]
    proof = root / "docs/testing/assets/seat164/mac.json"
    files = [delivery.RECORD, proof, *(media / folder / name for name in (archive, "SHA256SUMS", *extras))]
    markers = {path: builds.regular(path, 2 << 30, now) for path in files}
    result = json.loads(_read(proof, 65536), object_pairs_hook=_unique)
    checked = delivery.verify(media, "mac")
    _require(checked["extension"] == result["extension"] == "0.5.46" and result["passed"] is True
             and result["scratch_removed"] is True and result["production_approved"] is False
             and result["archive_sha256"] == pin and result["zip_bytes"] == markers[media / folder / archive][3],
             LATEST)
    return markers


def _old(root, path, cutoff):
    _require(path.parent == root / "dist" and path.name in PREVIEWS, "정리 범위 밖")
    builds.protected_check(root, path / APP)
    _require(not any(os.path.lexists(base / flag) for base in (root, path.parent)
                     for flag in (".keep", ".building")), "보존 표시")
    allowed = {APP, ARCHIVE, SUMS}
    if path.name == "local-practice-0.5.25":
        allowed.add("autograde-vscode-0.5.25.vsix")
    names = set(os.listdir(path))
    _require({APP, ARCHIVE, SUMS} <= names <= allowed, "누락된 파일 또는 별도 보관 자료")
    markers = {path / name: builds.regular(path / name, 2 << 30, cutoff) for name in names - {APP}}
    pin = PREVIEWS[path.name][1]
    _require(_read(path / SUMS, 256) == f"{pin}  {ARCHIVE}\n".encode(), "ZIP 확인값 불일치")
    return markers


def _inspect(path, cutoff):
    version, pin = PREVIEWS[path.name]
    with _regular(path / ARCHIVE) as (stream, _):
        _require(file_digest(stream, "sha256").hexdigest() == pin, "ZIP 손상")
        stream.seek(0)
        with ZipFile(stream) as bundle:
            package = bundle.getinfo(delivery.BUILTIN + "package.json")
            _require(package.file_size <= 128 << 10 and
                     json.loads(bundle.read(package), object_pairs_hook=_unique)["version"] == version,
                     "내장 확장 버전 불일치")
            snapshot, size = builds.inspect_tree(path / APP, cutoff, bundle)
            # Original expansions must match even the archived symlink modes.
            _require(all(item.external_attr >> 16 == snapshot[item.filename.rstrip("/")][2]
                         for item in bundle.infolist() if not item.filename.startswith("__MACOSX/")),
                     "파일 권한 불일치")
    return snapshot, size


def _process(root, path, apply, now):
    cutoff = now - builds.AGE
    target = path / APP
    old = _old(root, path, cutoff)
    builds.idle(target)
    builds.check_metadata(target)
    current = _current(root, now)
    snapshot, size = _inspect(path, cutoff)
    markers = {**old, **current}
    builds.inspect_tree(target, cutoff, previous=snapshot)
    _require(_old(root, path, cutoff) == old and
             all(builds.regular(file, 2 << 30, now) == stamp for file, stamp in markers.items()), CHANGED)
    builds.idle(target)
    if apply:
        # The successor may be less than one day old. The old ZIP and every
        # app entry already passed the age check and retain exact timestamps.
        builds.retire(target, snapshot, markers, now)
    return size


def sweep(root, *, apply=False):
    _require(root.is_absolute() and root.resolve(strict=True) == root, "실제 저장소 경로가 필요합니다.")
    rows = []
    for name in PREVIEWS:
        path = root / "dist" / name
        try:
            if not os.path.lexists(root / "dist"):
                continue
            builds.folder(root, root / "dist")
            if not os.path.lexists(path):
                continue
            builds.folder(root, path)
            if not os.path.lexists(path / APP):
                continue
            with builds.exclusive(path):
                size = _process(root, path, apply, time.time())
            row = dict(trial=name, status="removed" if apply else "verified", bytes=size)
        except builds.ReviewRequired as error:
            row = dict(trial=name, status="review_required", folder=str(error))
        except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, BadZipFile) as error:
            row = dict(trial=name, status="retained",
                       reason=str(error) if type(error) is ValueError else type(error).__name__)
        rows.append(row)
    return rows


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--apply", action="store_true", help="두 검토판 중 원본 및 최신판과 대조한 전개본만 정리합니다.")
    args = cli.parse_args()
    if not (sys.platform == "darwin" and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error("Mac의 일반 사용자 계정에서 python3.12 -ISB로 실행하세요.")
    reports = sweep(ROOT, apply=args.apply)
    print(json.dumps(reports, ensure_ascii=False, sort_keys=True, indent=2))
    if any(r["status"] in ("retained", "review_required") for r in reports):
        raise SystemExit(1)
