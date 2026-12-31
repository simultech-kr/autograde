"""Build or verify the Ubuntu offline lab helper. The setup and dependency ZIPs are unchanged."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

if __package__:
    from . import build_python_acceptance as build
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_python_acceptance as build
    finally:
        sys.path.pop(0)


def archive(root=build.ROOT):
    payload = {name + ".py": build._source(root, "scripts/" + name + ".py") for name in
               ("ubuntu_lab_4919", "ubuntu_readiness_4919", "prepare_offline_classroom")}
    # The R20 registry adds two entries. Reproduce the published R19 input
    # only for that exact change, checking both the input and the result.
    current = payload["prepare_offline_classroom.py"]
    if sha256(current).hexdigest() == "25df2c36f9527e42fb07b4ed4dd8a74e7ebcbc65c9e2255260ec6d86283fbd09":
        payload["prepare_offline_classroom.py"] = (
            current[:current.index(b"WEB_4920 = ")] + b"WEB_RELEASES = {\n"
            + current[current.index(b'    "R10.49.19-standard": WebRelease('):])
    if sha256(payload["prepare_offline_classroom.py"]).hexdigest() != (
            "5097b15a649a93efd315da19e58e0af4387b7e141c6ac800c0717cb9f3d4338f"):
        raise ValueError("기관 설치 ZIP에 포함한 오프라인 도구 원본을 확인하세요.")
    payload["__main__.py"] = payload.pop("ubuntu_lab_4919.py")
    return build._archive(payload)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args()
    target = (args.output or args.check).absolute()
    if target.suffix != ".pyz" or target.parent.resolve(strict=True) != target.parent:
        parser.error("실제 폴더 아래 .pyz 경로를 지정하세요.")
    data = archive()
    if args.check:
        if (target.is_symlink() or not target.is_file() or target.stat().st_size != len(data)
                or target.read_bytes() != data):
            parser.error("배포본과 도구 내용이 다릅니다.")
    else:
        with target.open("xb") as stream:
            stream.write(data)
    print(sha256(data).hexdigest(), target.name)


if __name__ == "__main__":
    os.umask(0o077)
    main()
