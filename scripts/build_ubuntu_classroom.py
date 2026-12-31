"""Package a small self-contained checker pinned to one institutional ZIP."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys

if __package__:
    from . import build_python_acceptance as build
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_python_acceptance as build
    finally:
        sys.path.pop(0)


DEFAULT = "R10.49.5"
# The reviewed R10.49.11 rebuild used the R10.49.13 offline installer. Keep
# its input as inert text, independent of the live installer and local output
# folders. Verify the complete tool too, in case a shared module changes.
_REBUILT_4911_SHA256 = "55d4d5160b731668a1b5396f70f8bc9f4fcbf7d96688cf30a77d08d84b0f4b82"
RELEASES = {
    "R10.49.20": "32b1256b8437acbdf025f48c4011188704e25a15daabc138679a70fa48f4a748",
    "R10.49.19": "25cbeaec2074ee8781d4ede9c932d82ab0338614d114555fce3dedbfe626c4a0",
    "R10.49.18": "7f27bac5d1f5c5ad040d967f1df5a602a316104cf147dd203d17d95e85e7a346",
    "R10.49.17": "99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b",
    "R10.49.16": "6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59",
    "R10.49.15": "e98f58b706138c4d56ad8f2a3d37572fc16d6d757ab5fbc86464075cf37b4573",
    "R10.49.14": "f9c5bbdf85e75cc0fe49191e82df46e52339a850b68ca85baac229a31451537d",
    "R10.49.13": "8365cb9051fafb7b869ca4c04c97ffc6536e4eaf4db9199904c548f5251b42f5",
    "R10.49.11": "72b8c04a1135c7e122524ac5a122ee4ea4cd3c5ff995943a43e38158450d6ea7",
    "R10.49.5": "fc556854ea495dc9ede30e8b0de337bfd0773e3bc24879b62882ce6cbe3e3d38",
    "R10.49.6": "676bfaa95c6f4a68346f3b3d1abb9322f0cd4bc1e14288cd5929d1d83a388113",
    "R10.49.7": "bc054b4faa02172619280ddf296106ae6ab883b4c4547841d79edd629e885424",
    "R10.49.9": "93d243954398bb6efc8c25dc903555f86953d76b84287d9dd5d97ea926acc367",
    "R10.49.10": "53d49d48e144152ac10e82009f1185119951eaf1ef35dfb3d5a3b22b594c6fef",
}


def archive(release=DEFAULT):
    pin = RELEASES.get(release)
    if not pin or not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError(f"{release} 기관 ZIP의 검증된 SHA-256이 필요합니다.")
    files = {name + ".py": build._source(build.ROOT, f"scripts/{name}.py") for name in (
        "ubuntu_classroom", "check_ubuntu_host", "classroom_trial",
        "ubuntu_rehearsal_report", "python_capacity_review")}
    installer = ("scripts/ubuntu_classroom_sources/R10.49.11/prepare_offline_classroom.py.txt"
                 if release == "R10.49.11" else "scripts/prepare_offline_classroom.py")
    files["prepare_offline_classroom.py"] = build._source(build.ROOT, installer)
    files["__main__.py"] = files.pop("ubuntu_classroom.py")
    files["_ubuntu_handoff.py"] = f"RELEASE = {release!r}\nPIN = {pin!r}\n".encode("ascii")
    raw = build._archive(files)
    if release == "R10.49.11" and sha256(raw).hexdigest() != _REBUILT_4911_SHA256:
        raise ValueError("R10.49.11 Ubuntu 점검기가 검토한 재빌드본과 다릅니다. 보관한 소스와 공통 모듈을 확인하세요.")
    return raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--release", choices=RELEASES, default=DEFAULT)
    args = parser.parse_args()
    path = args.output
    try:
        raw = archive(args.release)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with path.open("xb") as out:
        out.write(raw)
    print(sha256(raw).hexdigest(), path.name)
