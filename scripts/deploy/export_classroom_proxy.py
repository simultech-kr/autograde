"""Export a reviewed standalone proxy pair. Never activate a proxy.

Run on the installation host as its owner with python3 -IB. This independent
tool only authenticates the renderer and two templates it uses. Verify the
institution archive and this tool separately before use.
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
from types import ModuleType
import zipfile


RENDERER = "scripts/deploy/deployment_config.py"
MANIFEST = ".autograde-source-manifest.json"
PORTAL = "config/nginx-autograde-portal.conf.example"
# Both editions share these exact files. Never mix a renderer from
# one generation with the templates of another.
PINS = {
    RENDERER: "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
    PORTAL: "5129fdc363568ddba33600b94ab1f6c45b7307800f67d800d8e056b329ef2837",
    "config/nginx-autograde-next.locations.conf.example": "f5571cd9b457499dd9bdd3d73187a194f84739f49a2c20d7e639c20ae6b6975a",
}
# Existing sites can render the old pair separately for a before/after diff.
R48_PINS = {**PINS, PORTAL: "2bd48e1512a6a762312d1e7c332bf4eecd31b69ddf31d9e3120ccfd646831d10"}
R41_PINS = {**PINS, PORTAL: "0b2036d95e8108be417e206f122a88ce38204f481ff80b477d66ede756ed140c"}
R28_PINS = {**PINS, PORTAL: "0a20e929d70929ec6510ce1b1c7b3bd4fbfe2f097435bcd1f61b3006776009f3"}
R89_PINS = {
    RENDERER: "617c27a64309613be37fe280a4a3572be85d4ca8a1ae38df2f86a2a15bf1c397",
    PORTAL: "5a8f8fe012da17a1103425eceb2a1f871be4fa51a4378940bc97a42da3920b4d",
    "config/nginx-autograde-next.locations.conf.example": "3d46168d2e7ef068133c7ea62d774403d09fed35abb61c0231fb143b61ab28d0",
}
# R8.5 and R8.6 use the same renderer and Next include. A review of an
# older kit must still produce exactly its own portal configuration.
PREVIOUS_PINS = {**R89_PINS, PORTAL: "3e200bfb23bc59a7c7d58e7120bfdb11ef9e0b6b76655eefca387594d0ee963b"}


def _original(path):
    path = Path(path).absolute()
    if path.resolve(strict=True) != path:
        raise ValueError("Use original paths without aliases")
    return path


def _read(path, limit):
    path = _original(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit:
        raise ValueError("Invalid input file")
    with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("Input changed")
        data = stream.read(limit + 1)
    if len(data) != info.st_size:
        raise ValueError("Input changed")
    return data


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def _render(source, profile):
    manifest = json.loads(_read(source / MANIFEST, 1 << 20), object_pairs_hook=_unique)
    pins = next((pair for pair in (PINS, R48_PINS, R41_PINS, R28_PINS, R89_PINS, PREVIOUS_PINS) if type(manifest) is dict
                 and all(manifest.get(k) == v for k, v in pair.items())), None)
    if pins is None:
        raise ValueError("Expected a reviewed set of proxy files")
    inputs = {name: _read(source / name, 128 << 10) for name in pins}
    if any(hashlib.sha256(data).hexdigest() != pins[k] for k, data in inputs.items()):
        raise ValueError("Unexpected renderer or template")

    # Use only the exact pinned bytes. No imports, bytecode caches or second
    # template reads from the candidate directory after digest verification.
    renderer = ModuleType("deployment_config")
    exec(compile(inputs.pop(RENDERER), RENDERER, "exec"), vars(renderer))
    config = renderer.validate_profile(json.loads(
        _read(profile, renderer.MAX_PROFILE_BYTES).decode("utf-8"),
        object_pairs_hook=_unique, parse_constant=renderer._constant))
    root = _original(config["install_dir"])
    if not root.is_dir() or config["deployment"] != "institution":
        raise ValueError("Expected an institution profile and installation directory")

    # zipfile.Path provides the renderer's read_text interface over memory.
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        for name, data in inputs.items():
            archive.writestr(name, data)
        nginx, locations = renderer._render_nginx(config, zipfile.Path(archive), root)
    return root, {"nginx.conf": nginx, "nginx-next.locations.conf": locations}


def export(source: Path, profile: Path, output: Path):
    if os.name != "posix":
        raise ValueError("Run on the installation host")
    source = _original(source)
    output = Path(output).absolute()
    parent = _original(output.parent)
    if not output.name or os.path.lexists(output):
        raise ValueError("Use a new output directory")
    root, files = _render(source, profile)
    # Compare directory identities too, including on case-insensitive volumes.
    if any(path.samefile(root) or path.samefile(source) for path in output.parents):
        raise ValueError("Keep the review outside the installation and source")

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent_fd = os.open(parent, flags)
    try:
        os.mkdir(output.name, 0o700, dir_fd=parent_fd)
        directory = os.open(output.name, flags, dir_fd=parent_fd)
        created = []
        try:
            for name, content in files.items():
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                created.append(name)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(content.encode("utf-8"))
        except BaseException:
            for name in created:
                os.unlink(name, dir_fd=directory)
            os.rmdir(output.name, dir_fd=parent_fd)
            raise
        finally:
            os.close(directory)
    finally:
        os.close(parent_fd)


def main():
    parser = argparse.ArgumentParser(description="기관용 Nginx 설정 두 파일을 검토용으로만 생성합니다.")
    parser.add_argument("--source", required=True, type=Path, help="검증한 배포본의 source 폴더")
    parser.add_argument("--profile", required=True, type=Path, help="설치 시 사용한 deployment.json")
    parser.add_argument("--output", required=True, type=Path, help="설치·배포 경로 밖에 생성할 새 검토 폴더")
    args = parser.parse_args()
    try:
        export(args.source, args.profile, args.output)
    except (OSError, ValueError, RuntimeError, RecursionError):
        print("생성 실패 · 배포본 원본, 설치 프로필, 경로와 권한을 확인하세요. "
              "기존 폴더와 심볼릭 링크는 사용할 수 없습니다.", file=sys.stderr)
        return 1
    print("검토용 nginx.conf와 nginx-next.locations.conf를 만들었습니다. 운영 설정과 실행 상태는 그대로입니다.")
    print("include는 실제 설치 경로를 가리킵니다. 두 파일을 함께 비교하고 기관의 인증서·접근 제한을 유지하세요. "
          "담당자가 최종 설정을 nginx -t로 검증한 뒤 적용하세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
