"""Reconstruct development 86 from the private .62 Git archive and four reviewed source paths."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_python_institution as builder
from scripts import build_receipt_source as source
from scripts.build_compact_portal import archive, encode, sums
from scripts.maintenance import qa_run
from scripts.qa_files import _read, _require
from scripts.receipt_source import institution, repository as repo


NAME = "Autograde-Development-86-Source-Delta.zip"
CHANGES = frozenset(f"src/autograde/platform_{name}.py" for name in ("http", "portal", "service", "state"))
MANIFEST = "manifest.json"


def _snapshot(root, previous):
    selected, _, _ = builder.snapshot(root, trial=True)
    _require(set(selected) == {n for n in previous if builder.deploy._source_name(n)},
             "서버 빌드 파일 목록이 변경됐습니다.")
    current, files = {}, {}
    for name, pin in previous.items():
        raw = _read(root / name, 5 << 20)
        digest = repo.digest(raw)
        _require(selected.get(name, digest) == digest, "검사 중 빌드 입력이 변경됐습니다.")
        current[name] = digest
        if digest != pin:
            _require(name in CHANGES, "허용 범위 밖의 서버 입력이 변경됐습니다.")
            compile(raw, name, "exec")
            files[name] = raw
    _require(files.keys() == CHANGES, "개발 86의 네 파일 모두 기준본과 달라야 합니다.")
    return current, files


def _manifest(previous, current):
    return dict(schema="autograde.development.source-delta.v1", development=86, internal_only=True,
                base_release=repo.RELEASE, base_source_zip_sha256=institution.PRIVATE,
                base_commit=repo.REFERENCE["commit"], base_inputs_sha256=repo.LIST_PIN,
                inputs_sha256=repo.digest(sums(current)), inputs=len(current),
                unchanged=len(current) - len(CHANGES),
                changes={name: dict(previous_sha256=previous[name], sha256=current[name]) for name in sorted(CHANGES)},
                signed=False, production_approved=False, redistribution_approved=False)


def _write(path, raw):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())


def _reconstruct(restored, target, raw, previous, current):
    """Only copy known paths. No executable code or path selection from the delta."""
    target.mkdir(mode=0o700)
    with ZipFile(BytesIO(raw)) as z:
        _require(sorted(z.namelist()) == sorted(CHANGES | {MANIFEST})
                 and all(i.file_size <= 5 << 20 for i in z.infolist()), "변경 묶음 구성이 다릅니다.")
        delta = {name: z.read(name) for name in CHANGES}
        expected = archive({**delta, MANIFEST: encode(_manifest(previous, current))})
        _require(raw == expected, "변경 묶음 또는 지문 목록이 다릅니다.")
    for name, pin in previous.items():
        original = repo.pinned(restored / name, 5 << 20, pin)
        data = delta.get(name, original)
        _require(repo.digest(data) == current[name], "복원한 입력이 현재 소스와 다릅니다.")
        path = target / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o700 if repo.mode(name) == "100755" else 0o600)
    rebuilt = repo.history._files(target)
    _require({name: (mode, repo.digest(body)) for name, (mode, body) in rebuilt.items()} ==
             {name: (repo.mode(name), digest) for name, digest in current.items()},
             "복원한 전체 파일과 실행 권한이 다릅니다.")


def run(media, output):
    _require(media.is_absolute() and media.is_dir() and media.resolve() == media, "원본의 실제 절대 경로를 지정하세요.")
    original = media / Path(source.NAME).stem / source.NAME
    with qa_run.attempt(output, media) as (work, report):
        package = source.check_zip(repo.pinned(original, 8 << 20, institution.PRIVATE))
        listing = package[repo.LIST]
        previous = repo.entries(listing)
        _require(_read(source.SOURCE / repo.LIST, 64 << 10) == listing, "서버 입력 기준본이 변경됐습니다.")
        current, changes = _snapshot(ROOT, previous)
        bundle = work / repo.BUNDLE
        _write(bundle, package[repo.BUNDLE])
        restored = repo.restore(bundle, listing, work, repo.REFERENCE)
        manifest = _manifest(previous, current)
        raw = archive({**changes, MANIFEST: encode(manifest)})
        _reconstruct(restored, work / "reconstructed", raw, previous, current)
        repo.verify_tree(restored, listing)
        repo.pinned(original, 8 << 20, institution.PRIVATE)
        _require(_snapshot(ROOT, previous) == (current, changes), "재현 중 작업본이 변경됐습니다.")
        _write(output / NAME, raw)
        _require(_read(output / NAME, 24 << 20) == raw, "저장한 변경 묶음이 다릅니다.")
        total = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(manifest, archive=NAME, sha256=repo.digest(raw), archive_bytes=len(raw),
                      passed=True, temporary_file_bytes=total)
    return json.loads(_read(output / "summary.json", 32 << 10))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=Path, help="기존 내부 소스 ZIP 상위 배포 경로")
    parser.add_argument("--output", required=True, type=Path, help="새 내부 전용 폴더의 절대 경로")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(run(args.media, args.output), sort_keys=True))
    except (ValueError, RuntimeError, OSError, BadZipFile, SyntaxError, KeyError, KeyboardInterrupt) as exc:
        parser.exit(1, f"개발용 소스 대조 중단 ({type(exc).__name__}). 생성된 시험 파일을 보존합니다.\n")
