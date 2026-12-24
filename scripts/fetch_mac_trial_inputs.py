"""Developer-only fetch of the reviewed macOS 15 arm64 bottles and CPython.

The Finder installer and the trial itself never call this module. No Homebrew
installation, account credentials or local bottle metadata are needed.
"""
from __future__ import annotations

import argparse
from hashlib import file_digest
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .build_mac_trial import BOTTLES, runtime
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from build_mac_trial import BOTTLES, runtime
    finally:
        sys.path.pop(0)


def sources():
    yield runtime.ARTIFACT, runtime.ORIGIN, runtime.ARCHIVE_SHA256
    for prefix, (pin, _) in BOTTLES.items():
        project = prefix.split("/")[0].replace("@", "/")
        url = f"https://ghcr.io/v2/homebrew/core/{project}/blobs/sha256:{pin}"
        yield "trial--" + prefix.replace("/", "--") + ".arm64_sequoia.bottle.tar.gz", url, pin


def fetch(url, destination):
    args = ["/usr/bin/curl", "-q", "--fail", "--silent", "--show-error", "--location",
            "--proto", "=https", "--proto-redir", "=https", "--max-filesize", str(64 << 20),
            "--max-time", "180", "--retry", "2"]
    if url.startswith("https://ghcr.io/v2/homebrew/core/"):
        # GHCR's public, anonymous Homebrew bottle request.
        args += ["--header", "Authorization: Bearer QQ=="]
    subprocess.run([*args, "--output", destination, url], stdin=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=600)


def verify(path, pin):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 64 << 20:
        raise ValueError(f"원본 파일과 경로를 확인하세요. {path.name}")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != pin:
            raise ValueError(f"SHA-256 불일치로 중단했습니다. 기존 파일을 보존합니다. {path.name}")


def prepare(folder: Path, *, offline: bool):
    if not offline:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("실제 입력 폴더를 지정하세요.")
    for name, url, pin in sources():
        artifact = folder / name
        if not offline and not os.path.lexists(artifact):
            with TemporaryDirectory(dir=folder) as staging:
                proposed = Path(staging) / name
                fetch(url, proposed)
                verify(proposed, pin)
                os.link(proposed, artifact)
        verify(artifact, pin)
        print(f"{pin}  {name}", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--offline", action="store_true", help="기존 원본만 검사합니다.")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        prepare(args.output, offline=args.offline)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except (subprocess.SubprocessError, OSError):
        raise SystemExit("원본을 준비할 수 없습니다. 연결과 저장 위치를 확인한 뒤 같은 명령을 다시 실행하세요.") from None
