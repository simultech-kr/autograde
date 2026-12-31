"""Build a reviewed Ubuntu installer or a single verified offline runtime."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_operations as release, build_ubuntu_install as template
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import offline_inputs as source
from scripts.ubuntu_release import DEFAULT as RELEASE, PROFILES, resolve
from scripts.qa_files import _cli_path, _read, _require


NAME = "Autograde-Install.pyz"
RUNTIME = "Autograde-Runtime-{}.zip"
PINS = {
    "amd64": "e3463bc0922df25fef0bb55b0c114eb2bc1acfd53d30e19b1443e1441759c73c",
    "arm64": "ec88a5af27e884dd67f7fe8cde2c252799795b03dbea2b4aeb7bb52802d240f5",
}
SERVER_PINS = resolve(RELEASE).servers
BASE = "3f3ddc4a771806473b20ae23aa6a7e41074f7d963960da258ebea8982e87567b"
ERROR = "검토한 설치 도구, 서버 배포본과 CPU별 런타임 원본을 확인하세요."


def _bundle(files):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, body in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, body)
    return out.getvalue()


def runtime(media: Path, arch: str) -> bytes:
    """Select only the two independently pinned payloads. Never import the historical checker."""
    _require(arch in PINS and source.RELEASE == "08ca712571a0", ERROR)
    pattern = "Autograde-Check-ubuntu-{}.pyz"
    path = media / ("Autograde-Ubuntu-Check-" + source.RELEASE) / pattern.format(arch)
    actual, (grader, packages) = source._read_media(
        path, pattern, source.CHECKERS, 192 << 20,
        [("grader.pyz", source.GRADERS), ("packages.zip", source.PACKAGES)])
    contents = _bundle({"grader.pyz": grader, "packages.zip": packages})
    _require(actual == arch and sha256(contents).hexdigest() == PINS[arch], ERROR)
    return contents


def _inputs(code, profile):
    # Replace the complete release and media allowlists. Do not offer a
    # fallback to an earlier ZIP, an operator-provided hash or an old checker.
    start, tail = code.split('RELEASE = "', 1)
    _, body = tail.split("GRADERS = {", 1)
    pins = dict(RELEASE=profile.release, ARCHIVES=dict(profile.archives), SERVERS=dict(profile.servers), RUNTIMES=PINS)
    values = "".join(f"{name} = {json.dumps(value, sort_keys=True)}\n" for name, value in pins.items())
    text = start.replace("08ca712571a0", profile.release) + values + "GRADERS = {" + body
    text = text.replace("CHECKERS", "RUNTIMES").replace("Autograde-Check-ubuntu-{}.pyz", RUNTIME)
    # Reject extra members independently of the pinned outer digest.
    text = text.replace("            selected = []", """
            if pins is RUNTIMES:
                _require(bundle.namelist() == ["grader.pyz", "packages.zip"], "런타임의 파일 목록을 확인하세요.")
            selected = []""")
    return text


def build(*, release=RELEASE) -> bytes:
    """Specialize the reviewed installer in memory without changing its historical sources."""
    profile = resolve(release)
    profile.check_evidence()
    original = template.build()
    _require(sha256(original).hexdigest() == BASE, ERROR)
    with ZipFile(BytesIO(original)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    for part in ("inputs", "install"):
        path = f"scripts/portal_installer/offline_{part}.py"
        text = files[path].decode()
        if part == "inputs":
            text = _inputs(text, profile)
        else:
            text = text.replace("Ubuntu 24.04 기관 평가판", f"Ubuntu 24.04 기관 평가판 {release}")
        text = text.replace("checker", "runtime").replace("검사기를", "런타임을").replace("검사기", "런타임")
        _require("08ca712571a0" not in text and "Autograde-Check" not in text and "CHECKERS" not in text, ERROR)
        compile(text, path, "exec", dont_inherit=True)
        files[path] = text.encode()
    data = _bundle(files)
    _require(sha256(data).hexdigest() == profile.installer, ERROR)
    return data


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    dest = cli.add_mutually_exclusive_group(required=True)
    dest.add_argument("--output", type=_cli_path)
    dest.add_argument("--verify", type=_cli_path)
    cli.add_argument("--release", choices=PROFILES, default=RELEASE)
    cli.add_argument("--arch", choices=sorted(PINS))
    cli.add_argument("--media", type=_cli_path, help="런타임 원본이 있는 배포 자료 상위 폴더")
    args = cli.parse_args()
    if bool(args.arch) != bool(args.media):
        cli.error("런타임 생성과 확인에는 --media와 --arch를 함께 지정하세요.")
    name = RUNTIME.format(args.arch) if args.arch else NAME
    target = args.output or args.verify
    _require(target.name == name and target.parent.resolve(strict=True) == target.parent, ERROR)
    data = runtime(args.media, args.arch) if args.arch else build(release=args.release)
    if args.output:
        _write(target, data)
    _require(_read(target, len(data)) == data, ERROR)
    print(sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
