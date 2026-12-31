"""Stage the private, relocatable HTTPS proxy for the Apple Silicon bicycle demo."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory

if __package__:
    from . import build_mac_trial as native
else:
    import build_mac_trial as native


INPUTS = Path(__file__).resolve().parents[1] / ".cache/mac-trial-native-15"
# Keep the nginx executable and dylibs at the same relative depth as in
# build_mac_trial.libraries. The dylibs' own @rpath entries are their IDs.
SYSTEM = "/usr/lib/libSystem.B.dylib"
LINKS = {
    "libexec/nginx": {SYSTEM, "/usr/lib/libz.1.dylib", "@loader_path/../lib/libpcre2-8.0.dylib",
                      "@loader_path/../lib/libcrypto.4.dylib", "@loader_path/../lib/libssl.4.dylib"},
    "lib/libpcre2-8.0.dylib": {SYSTEM, "@rpath/libpcre2-8.0.dylib"},
    "lib/libcrypto.4.dylib": {SYSTEM, "@rpath/libcrypto.4.dylib"},
    "lib/libssl.4.dylib": {SYSTEM, "@rpath/libssl.4.dylib", "@loader_path/libcrypto.4.dylib"},
}
NOTICES = {"notices/private-nginx/SOURCES.json"} | {
    f"notices/private-nginx/{package}/{item}"
    for package, (_, items) in native.BOTTLES.items() for item in items
    if not item.startswith(("bin/", "lib/"))
}
EXPECTED = NOTICES | set(LINKS) | {"bin/nginx"}
# Avoid the bottle's Homebrew defaults, including the error log before -c is read.
# The demo renderer supplies private PID/log/temp paths and a per-session leaf key.
ENTRY = b"""#!/bin/sh
set -eu
case "${1-}" in
    -v|-V) [ "$#" -eq 1 ] || exit 2 ;;
    -t|-T) [ "${2-}" = -p ] && [ "${4-}" = -c ] || exit 2 ;;
    -p) [ "${3-}" = -c ] || exit 2 ;;
    *) exit 2 ;;
esac
dir=$(CDPATH= cd -P "$(/usr/bin/dirname "$0")/.." && pwd -P)
exec /usr/bin/env -i PATH=/usr/bin:/bin LANG=C OPENSSL_CONF=/dev/null OPENSSL_MODULES="$dir/lib" \\
    "$dir/libexec/nginx" -e stderr "$@"
"""


def _check_links(name: str, output: str) -> None:
    dependencies = [line.strip().split(" (compatibility version", 1)[0]
                    for line in output.splitlines()[1:]]
    if len(dependencies) != len(LINKS[name]) or set(dependencies) != LINKS[name]:
        raise ValueError(f"시연 프록시 라이브러리 경로가 다릅니다. {name}")


def _verify(root: Path) -> dict[str, str]:
    targets = native.compat.audit_tree(root)
    if targets.keys() != LINKS.keys():
        raise ValueError("시연 프록시의 arm64 실행 파일과 라이브러리를 확인하세요.")
    for name in LINKS:
        binary = root / name
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", binary], check=True, timeout=20)
        _check_links(name, subprocess.check_output(["/usr/bin/otool", "-L", binary], text=True, timeout=20))
    probe = subprocess.run([root / "bin/nginx", "-V"], cwd=root, env={"PATH": "/usr/bin:/bin"},
                           check=True, capture_output=True, timeout=15)
    if not all(field in probe.stderr for field in
               (b"nginx/1.31.10", b"OpenSSL 4.1.0", b"--with-http_ssl_module")):
        raise ValueError("시연 프록시 HTTPS 지원 또는 버전을 확인하세요.")
    return targets


def stage(dest: Path) -> dict:
    """Publish a new private tree only after the pinned inputs and final layout pass."""
    dest = dest.absolute()
    if os.path.lexists(dest) or dest.parent.resolve(strict=True) != dest.parent:
        raise ValueError("새 시연 프록시 폴더가 필요합니다.")
    if (platform.system(), platform.machine()) != ("Darwin", "arm64") or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac 일반 계정에서 준비하세요.")
    if INPUTS.is_symlink() or INPUTS.resolve(strict=True) != INPUTS:
        raise ValueError("시연 프록시 원본 폴더를 확인하세요.")

    with TemporaryDirectory(dir=dest.parent, prefix=".bicycle-proxy-") as temp:
        root = Path(temp) / "proxy"
        root.mkdir(mode=0o700)
        hashes = {}

        def add(name, data, executable=False):
            if name == ".local/nginx/commands/nginx":
                name, data = "bin/nginx", ENTRY
            elif name == ".local/nginx/bin/nginx":
                name = "libexec/nginx"
            elif name.startswith(".local/nginx/lib/"):
                name = name.removeprefix(".local/nginx/")
            if name not in EXPECTED or not data or name in hashes:
                raise ValueError("시연 프록시 구성 목록에 오류가 있습니다.")
            path = root / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            path.chmod(0o700 if executable else 0o600)
            hashes[name] = sha256(data).hexdigest()

        # The shared builder authenticates each bottle before reading members,
        # relocates all four Mach-O files, ad hoc signs and validates the result.
        native.libraries(INPUTS, add)
        if hashes.keys() != EXPECTED:
            raise ValueError("시연 프록시 실행 파일 또는 고지 파일이 누락되었습니다.")
        targets = _verify(root)
        if os.path.lexists(dest):
            raise ValueError("시연 프록시 폴더가 이미 있습니다.")
        root.rename(dest)
    return dict(executable="bin/nginx", macos_targets=targets, sha256=hashes,
                components=list(native.BOTTLES), signature="ad-hoc", production_approved=False)
