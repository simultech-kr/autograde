"""R10.49.47 포털 신규 설치판 두 개와 갱신판에서 내부 개발용 공통 소스 426개를 검증합니다.

같은 폴더의 python_source_4930.py와 python_source_base_4940.json을 사용합니다.
기본 검사는 ZIP 속 코드를 실행하지 않습니다. --rebuild는 검증한 설치 입력으로
서버 wheel과 잠금 목록을 다시 만들고 두 서버 압축 파일의 재조립 지문을 확인합니다.
설치 안내, 학생 실습 ZIP과 발행 기록은 원본을 사용합니다. 배포 도구와 Git 이력,
기관 설정, 수업 데이터는 복원 범위에서 제외됩니다.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import ModuleType
from zipfile import BadZipFile, ZipFile


VERSION = "R10.49.47"
ENGINE = "63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538"
OPERATORS = {
    "standard": (10279191, "8af20338e72eed3e6daa53b92dce4b0f1f0b4ceaa8ba6e1e57f62502dbebabcb"),
    "google": (10293882, "23bd05535cc909e940e0f4d074176d2863332d95c591494f80c8a274d80a34fb"),
}
UPDATE = (20769603, "220b636b1585f068f1250e76688b9f6fd684c5779aeb481fefe4d9fd72e88b1f")
SERVERS = {
    "standard": (10274733, "1134fe3d9aa662795943a47bfca6edfbe95e9067460bc92c3c32b66a0ac14217"),
    "google": (10289430, "0b98252089fa1a788d77adc7b0972619cbf75e7ccf865a968661cc69907ef26e"),
}

# Both .40 and .47 refer to the same development commit. Keep only additional
# differences. None denotes an input absent from that commit, not an empty file.
EXTRA_BASE_BLOBS = {
    "src/autograde/course_privacy_files.py": "d5134d6deb4a83e056959052acd162a6206fb9a6",
    "src/autograde/instructor_score_picker.py": None,
    "src/autograde/instructor_teaching.py": "4dad6982c0a2f1b748880b5fd7b4bd65b7c27bdf",
    "src/autograde/instructor_term_import.py": "83ead3dabb6b9982ba766c0b23df91215d58ea28",
    "src/autograde/instructor_term_import_browser.py": "7915ce8df00de1d0228f66267c15c87245d5c88c",
    "src/autograde/python_score_catalog.py": None,
    "src/autograde/python_term_archive.py": "dd5415cf1261ff151400d407c66e9bf3b5b9265d",
    "src/autograde/python_term_import.py": "da8c19c96ae68cd84af39e97dfb50e93e430d5b5",
    "src/autograde/web_theme.py": "04faa432478d7950b72165ebcf0cef11cabde4c0",
    "src/autograde/web_tokens.css": "ad2f5dd2d8b2b07c4080aa9d08c618a86d11cdaf",
    "src/autograde/workshops/python_score_catalog.json": None,
    "web/src/app/layout.tsx": "00ce0a394e72ba7cb3e02ec4c5f17c08b2de7566",
    "web/src/components/InstructorUI.tsx": "4c6035b1f670c7348e14c5d0dd042c55ade9c276",
    "web/src/components/PortalLocation.tsx": "af6162609e768ad413a27a09b24d506c03e34f58",
    "web/src/components/SkipToContent.tsx": None,
    "web/src/components/instructor-ui.module.css": "62772bf298731eb234c3661f973bd7559c7dc4ef",
    "web/src/components/portal-location.module.css": "08fd3c6c551b5e4f1a4e3dc497f5b171ff26f201",
    "web/src/features/portal-preview/PortalPreview.tsx": "93bb2cd533d5cca6facf9796155befa8668d1568",
    "web/src/features/portal-preview/portal-preview.module.css": "6be3939e5ba7824a4081cae653e57a8bed6c2f42",
}


def load_engine():
    """Load a private copy of the fixed reader after verifying its bytes."""
    path = Path(__file__).resolve().with_name("python_source_4930.py")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64 << 10:
            raise ValueError("Invalid recovery engine")
        code = stream.read((64 << 10) + 1)
    if hashlib.sha256(code).hexdigest() != ENGINE:
        raise ValueError("Changed recovery engine")
    engine = ModuleType("_portal_source_4947")
    engine.__file__ = str(path)
    exec(compile(code, str(path), "exec"), vars(engine))
    release = engine.Edition(VERSION, SERVERS, 429, engine.TRANSFER.baseline,
                             engine.TRANSFER.baseline_sha256, dict(matched=209, modified=166, missing=51))
    baseline = engine.baseline

    def portal_baseline(files, selected):
        engine.require(selected == release and EXTRA_BASE_BLOBS.keys() <= files.keys(),
                       "복원할 포털 소스와 기준 파일 목록이 일치하지 않습니다.")
        return baseline(files, selected) | EXTRA_BASE_BLOBS

    engine.baseline = portal_baseline
    return engine, release


def _verified_zip(engine, path, identity, label):
    size, pin = identity
    data = engine.read(path, size)
    engine.require(len(data) == size and engine.sha(data) == pin,
                   f"{label} ZIP의 크기 또는 SHA-256이 발행 기록과 다릅니다.")
    return ZipFile(io.BytesIO(data))


def review(engine, release, portal, update):
    # Verify the complete envelopes first, including launchers and documentation.
    # Only the two fixed archive names enter our private, short-lived directory.
    with TemporaryDirectory(prefix="ag-portal-source-") as tmp:
        stage = Path(tmp).resolve() / "server"
        payloads = {}
        with _verified_zip(engine, update, UPDATE, "갱신판") as patch:
            for edition, identity in OPERATORS.items():
                name = edition + ".tar.gz"
                with _verified_zip(engine, portal / f"Autograde-Portal-{edition}.zip", identity, edition) as package:
                    server = package.read(name)
                engine.require((len(server), engine.sha(server)) == SERVERS[edition]
                               and server == patch.read("server/" + name),
                               f"{edition} 신규 설치와 갱신에 사용된 서버가 다릅니다.")
                payloads[name] = server
        engine.write_new(stage, payloads)
        source, kits = engine.reviewed_sources(stage, release)
    for kit in kits.values():
        metadata = json.loads(kit["RELEASE.json"])
        engine.require(metadata["schema"] == "autograde.python-installation.v1"
                       and metadata["wheel_sha256"] == engine.sha(kit["source/" + engine.WHEEL])
                       and metadata["requirements_sha256"] == engine.sha(kit["source/" + engine.LOCK]),
                       "설치 파일의 서버 또는 의존성 지문이 다릅니다.")
    return source, kits


def verify(engine, release, args):
    source, kits = review(engine, release, args.portal, args.update)
    files = engine.restored_files(source, kits, release)
    result = dict(ok=True, version=VERSION, trial=True, production_approved=False,
                  source_files=len(source), base_commit=engine.BASE, modified=True,
                  base_comparison=release.counts, inventory_sha256=engine.sha(files["inventory.json"]),
                  operator_sha256={k: v[1] for k, v in OPERATORS.items()}, update_sha256=UPDATE[1],
                  server_sha256={k: v[1] for k, v in SERVERS.items()}, same_update_targets=True,
                  restored_files_checked=False, build=None)
    if args.repository:
        commit, tree = engine.git_tree(args.repository, source, release)
        comparison = engine.compare(source, tree, commit)
        result["head_comparison"] = {k: v for k, v in comparison.items() if k != "differences"}
        if args.require_head and not comparison["all_release_inputs_match"]:
            result.update(ok=False, error="Git HEAD가 설치 입력과 다릅니다. 복원과 빌드를 중단했습니다.")
            return result
    if args.check:
        engine.check_directory(args.check, files)
        result["restored_files_checked"] = True
    if args.rebuild:
        result["build"] = engine.rebuild(source, kits, args.setuptools, args.npm_cache, release)
    if args.output:
        engine.write_new(args.output, files)
        engine.check_directory(args.output, files)
        result["restored_files_checked"] = True
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--portal", required=True, type=Path, help="표준판·Google 연동판 포털 ZIP이 든 폴더")
    parser.add_argument("--update", required=True, type=Path, help="R10.49.47 포털 갱신 ZIP")
    parser.add_argument("--repository", type=Path, help="Git HEAD의 파일과 추가 대조")
    parser.add_argument("--require-head", action="store_true", help="HEAD와 공통 소스가 모두 일치해야 진행")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="새 폴더에 공통 소스와 검증 목록 복원")
    mode.add_argument("--check", type=Path, help="기존 복원 폴더의 전체 파일 검사")
    parser.add_argument("--rebuild", action="store_true", help="임시 공간에서 오프라인으로 Python과 Next.js 빌드")
    parser.add_argument("--setuptools", type=Path, help="setuptools 84.2.1 wheel")
    parser.add_argument("--npm-cache", type=Path, help="실행 장비의 npm 오프라인 캐시")
    args = parser.parse_args(argv)
    if args.require_head and not args.repository:
        parser.error("--require-head에는 --repository가 필요합니다.")
    if bool(args.setuptools) != args.rebuild or bool(args.npm_cache) != args.rebuild:
        parser.error("--rebuild, --setuptools, --npm-cache를 함께 지정하세요.")
    try:
        engine, release = load_engine()
    except (OSError, ValueError):
        result = dict(ok=False, production_approved=False, error="원본 python_source_4930.py를 확인하세요.")
    else:
        try:
            result = verify(engine, release, args)
        except (OSError, ValueError, KeyError, RuntimeError, tarfile.TarError, BadZipFile) as exc:
            message = str(exc) if isinstance(exc, engine.Stop) else (
                "두 설치 ZIP, 갱신 ZIP, python_source_base_4940.json과 지정한 경로를 확인하세요.")
            result = dict(ok=False, production_approved=False, error=message)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False), file=sys.stdout if result["ok"] else sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
