"""Offline entry point embedded in each operator ZIP. Never starts services."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


EDITION = "@EDITION@"
DIGEST = "@DIGEST@"
ROOT = "Autograde-Institution-Python"


def verified_server(bundle, edition, digest):
    with ZipFile(bundle) as zipped:
        servers = [f for f in zipped.infolist() if f.filename.endswith(".tar.gz")]
        if (len(servers) != 1 or servers[0].filename != edition + ".tar.gz"
                or servers[0].file_size > 32 << 20):
            raise ValueError("선택한 판의 서버 파일이 하나만 있어야 합니다.")
        data = zipped.read(servers[0])
    if sha256(data).hexdigest() != digest:
        raise ValueError("서버 파일이 원본과 다릅니다. 수령한 ZIP의 SHA-256을 다시 확인하세요.")
    files = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        for part in tar:
            path = PurePosixPath(part.name)
            if (not part.isfile() or len(path.parts) < 2 or path.parts[0] != ROOT or ".." in path.parts
                    or path.as_posix() != part.name or "\\" in part.name):
                raise ValueError("설치본에 허용되지 않는 경로가 있습니다.")
            key = path.relative_to(ROOT).as_posix()
            if key in files:
                raise ValueError("설치 파일이 중복되었습니다.")
            files[key] = tar.extractfile(part).read()
    sums = "".join(sha256(files[n]).hexdigest() + "  " + n + "\n"
                   for n in sorted(files) if n != "SHA256SUMS")
    if files.get("SHA256SUMS") != sums.encode() or "START-HERE.md" not in files:
        raise ValueError("내부 파일 목록이 설치본과 일치하지 않습니다.")
    info = json.loads(files.get("RELEASE.json", b"{}"))
    if (info.get("trial") is not True or info.get("production_approved") is not False
            or info.get("google_client_available", False) is not (edition == "google")):
        raise ValueError("기관 평가판 종류가 일치하지 않습니다.")
    return files


def prepare(files, output):
    target = output.absolute()
    if (target.parent.resolve(strict=True) != target.parent or not target.parent.is_dir()
            or os.path.lexists(target) or target.name in ("", ".", "..")):
        raise ValueError("기존 폴더와 연결 경로는 사용할 수 없습니다. 새 폴더 이름을 지정하세요.")
    with TemporaryDirectory(dir=target.parent) as scratch:
        stage = Path(scratch) / ROOT
        for name, content in files.items():
            path = stage / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(content)
            path.chmod(0o700 if name.endswith(".sh") else 0o600)
        # Claim an exclusive directory, so even an empty directory created
        # during the check cannot be silently replaced.
        target.mkdir(mode=0o700)
        stage.rename(target / ROOT)
    return target / ROOT / "START-HERE.md"


def main():
    parser = argparse.ArgumentParser(description="Autograde 기관 평가판 · 파일 검증 및 새 폴더 준비")
    parser.add_argument("--prepare", type=Path, help="검증 후 새 폴더에 설치 자료를 준비합니다.")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        files = verified_server(Path(sys.argv[0]), EDITION, DIGEST)
        label = "표준판" if EDITION == "standard" else "Google 연동판"
        print(f"{label} · 서버 파일 {len(files)}개 검증 완료")
        if args.prepare:
            guide = prepare(files, args.prepare)
            print(f"설치 자료 준비 완료 · 다음 안내서  {guide}")
        print("서버 설치·실행과 네트워크 설정 변경은 수행하지 않았습니다.")
    except (OSError, ValueError, BadZipFile, tarfile.TarError, EOFError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
