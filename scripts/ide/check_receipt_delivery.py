"""Match either or both 0.5.46 review kits to the repository record, without extraction or execution."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require
from scripts.ide.build_macos_seat import Extension
from scripts.ide.check_macos_progress import BUILTIN, _compare, _contents
from scripts.ide.package_macos_seat import TOOLS, ZIP
from scripts.qa_files import _cli_path, _read

RELEASE = Extension.RECOVERY
MAC_PIN = "0ecfa4d7f97cd17a687711eda10fa2d625408dcd81b3ccc4f59ecacccde79e6a"
MAC = f"Autograde-IDE-Mac-{RELEASE.version}-{MAC_PIN[:8]}"
VS = Path(RELEASE.file)
RECORD = ROOT / "docs/testing/assets/seat164/media.sha256"
KITS = {
    "mac": (MAC, ZIP, MAC_PIN, BUILTIN, (
        "START.html", "mac-build.json", "mac-check/ad-hoc-demo.cdhash", *("mac-check/" + t for t in TOOLS))),
    "vscode": (VS.parent.name, VS.name, RELEASE.pin, "extension/", ("README.txt",)),
}


def inspect(media, kind, record):
    folder, archive, pin, prefix, extras = KITS[kind]
    kit = media / folder
    # Resolve only fixed names. The recipient's manifest is data, never an instruction to open a path.
    with _regular(kit / archive) as (stream, size):
        _require(0 < size <= 2 << 30 and file_digest(stream, "sha256").hexdigest() == pin, archive)
        stream.seek(0)
        content = _contents(stream, prefix, version=RELEASE.version)
    sums = {archive: pin}
    for name in extras:
        sums[name] = sha256(_read(kit / name, 1 << 20)).hexdigest()
    expected = "".join(f"{digest}  {name}\n" for name, digest in sorted(sums.items())).encode()
    _require(_read(kit / "SHA256SUMS", 4096) == expected, "SHA256SUMS")
    sums["SHA256SUMS"] = sha256(expected).hexdigest()
    for name, digest in sums.items():
        _require(record.count(f"{digest}  {folder}/{name}") == 1, name)
    return content


def verify(media, edition):
    kinds = list(KITS) if edition == "both" else [edition]
    record = _read(RECORD, 8192).decode("ascii").splitlines()
    found = {}
    for kind in kinds:
        try:
            found[kind] = inspect(media, kind, record)
        except (OSError, ValueError, BadZipFile) as error:
            label = "Mac 공용 실습실" if kind == "mac" else "일반 VS Code"
            raise ValueError(f"{label} 폴더의 설치 파일과 안내서, 점검 파일을 다시 대조하세요.") from error
    if len(kinds) == 2:
        _compare(found["mac"], found["vscode"])
    return dict(extension=RELEASE.version, verified=kinds, runtime_files={k: len(v[1]) for k, v in found.items()},
                compared=len(kinds) == 2, production_approved=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--edition", choices=("both", *KITS), default="both")
    args = cli.parse_args()
    try:
        print(json.dumps(verify(args.media, args.edition), sort_keys=True))
    except (OSError, ValueError) as exc:
        cli.exit(1, f"설치 보류 · {exc}\n" if isinstance(exc, ValueError) else "저장소의 대조 기록을 확인하세요.\n")
