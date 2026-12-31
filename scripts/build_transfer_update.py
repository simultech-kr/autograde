"""Build the edition-locked R10.49.39 → .40 maintenance kit.

Use the verified .39 launcher and deployment code without altering the old
distributions. Only the source/target policy and the operator text change.
The installer still stages, compares the backup twice, journals every rename
and restores the previous runtime on an interrupted switch.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom_update as previous
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked, read_file
from scripts.classroom_performance_upgrade import RELEASES as ISSUED, PAYLOADS as OLD_PAYLOADS
from scripts.classroom_transfer_policy import TRANSFER as TARGET


ARCHIVE = "Autograde-Python-Update-R10.49.40.zip"
TRANSITION = "transfer-r10.49.39-r10.49.40"
RELEASES = {
    **{k: v for k, v in ISSUED.items() if v[1] == 39},
    "a1fec708df8d311e751a783eeff27cb28ec5754ffaf6e4263bf0792184fdf090": ("standard", 40),
    "0c21d21f96fe0311a7aaa31ddb795016e844dfde5a9a84ed4d8f03dff3275815": ("google", 40),
}
PAYLOADS = {
    **{k: v for k, v in OLD_PAYLOADS.items() if k[1] == 39},
    ("standard", 40): "438a8b93209d83cec94ec7df2765d1119303fbebaa5c951f211ca94babb7be58",
    ("google", 40): "a78a50374c2530e21881aa7b24b154788acc7aaf8c66fdf98a2608b7d417a0c0",
}
# These are the reviewed files in the issued .39 kit, not the installed school.
ORIGINAL = {
    "maintain.py": "965d128c3b490f74297f4453e488b1a42231faa25dff846a1fd949bd3a4061fc",
    "scripts/deploy/upgrade_release.py": "e914780655918be680a4366a65647c5a548b5e9e4b8698236e54871c93f23cbe",
    "scripts/deploy/upgrade_web.py": "ee79011fe933c5110511b1c3e04fec6d771b7829adccd69d9037b88705034914",
    "proxy-review.py": "dc7a75e0a685b451571993e1b4960fadc63d704adec11b9d71fea702336a9d93",
}


def _policy(text):
    # Retain the exact tree, source and wheel checks. An older .38 tree is
    # valid for the previous updater only and cannot enter this release.
    text = replace_once(text, text[:text.index("import json")],
                        '"""R10.49.39 → R10.49.40 same-edition compatibility."""\n')
    text = replace_once(text, text[text.index("RELEASES = "):text.index("def _review(")], f'''RELEASES = {RELEASES!r}
PAYLOADS = {PAYLOADS!r}


def transition(start):
    if type(start) is not int or start != 39:
        raise ValueError("같은 판의 R10.49.39 설치본과 백업을 확인하세요.")
    return "{TRANSITION}"


''')
    text = replace_once(text, "R10.49.38 또는 R10.49.39", "R10.49.39 또는 R10.49.40")
    text = replace_once(text, "end != 39", "end != 40")
    return replace_once(text, "같은 판의 R10.49.39로만", "같은 판의 R10.49.40으로만")


def _launcher(text, pins):
    text = replace_once(text, text[text.index("PERFORMANCE = "):text.index("def read_file(")],
                        f"TRANSFER = {TARGET!r}\nMANIFESTS = {RELEASES!r}\nTOOLS = {pins!r}\n\n\n")
    for old, new in (
        ("R10.49.38 또는 R10.49.39", "R10.49.39 또는 R10.49.40"),
        ("PERFORMANCE.get(edition)", "TRANSFER.get(edition)"),
        ("return 39", "return 40"),
        ("if version not in (38, 39) or target != 39:",
         "if type(version) is not int or type(target) is not int or version not in (39, 40) or target != 40:"),
        ("먼저 같은 판의 R10.49.38을", "먼저 같은 판의 R10.49.39를"),
        ("if target != 39:", "if target != 40:"),
        ("R10.49.39용 도구", "R10.49.40용 도구"),
        ("proxy-review.py로 성적표 엑셀 경로를 확인하세요.",
         "proxy-review.py와 실제 설정에서 다른 수업의 과제 가져오기와 성적표 경로를 확인하세요."),
        ("기존 과제로 재제출한 뒤 이번 점수와 이전 최고점, 성적표 공개 내역, 백업 복원을 대조하세요.",
         "제출·점수·성적표를 대조하고 백업 복원을 점검한 뒤 모의 분반에서 비공개 초안 복사를 확인하세요."),
    ):
        text = replace_once(text, old, new)
    return text


def install_tool(folder):
    """Assemble the standalone CLI only inside a fresh private staging tree."""
    if os.path.lexists(folder) or folder.parent.resolve(strict=True) != folder.absolute().parent:
        raise ValueError("새 갱신 도구 폴더가 필요합니다.")
    previous.install_tool(folder, target=39)
    original = {name: checked(folder / name, pin).decode() for name, pin in ORIGINAL.items()}
    release = "scripts/deploy/upgrade_release.py"
    text = replace_once(original[release], "→ R10.49.39'", "→ R10.49.40'")
    text = replace_once(text, "for v in (38,)", "for v in (39,)")
    (folder / release).write_bytes(text.encode())
    policy = "scripts/deploy/upgrade_web.py"
    (folder / policy).write_bytes(_policy(original[policy]).encode())
    proxy = replace_once(original["proxy-review.py"], "R10.49.39 gradebook routes",
                         "R10.49.40 gradebook and assignment routes")
    proxy = replace_once(proxy, "    report = dict(status=status, changes=changes,", '''
    message += " /courses/{course}/instructor/assignments/from-course의 GET과 POST를 모의 분반에서 확인하세요."
    report = dict(status=status, changes=changes, assignment_transfer_route=route,''')
    (folder / "proxy-review.py").write_bytes(proxy.encode())
    tools = folder / "scripts/deploy"
    pins = {p.name: sha256(read_file(p)).hexdigest() for p in sorted(tools.iterdir())}
    (folder / "maintain.py").write_bytes(_launcher(original["maintain.py"], pins).encode())
    for name in ORIGINAL:
        compile(read_file(folder / name), name, "exec")


def build(server: Path, output: Path):
    """Publish only after both exact .40 servers and the complete ZIP pass verification."""
    return bundle(server, output, installer=install_tool, targets=TARGET, filename=ARCHIVE,
                  guide=ROOT / "scripts/transfer_update_guide.md")


def bundle(server, output, *, installer, targets, filename, guide):
    """Share the archive writer, never the edition policy, between maintenance kits."""
    server, output = server.absolute(), output.absolute()
    if set(targets) != {"standard", "google"} or Path(filename).name != filename:
        raise ValueError("갱신 ZIP 이름과 두 설치판의 기준값을 확인하세요.")
    if (output.suffix != ".zip" or os.path.lexists(output)
            or output.parent.resolve(strict=True) != output.parent):
        raise ValueError("기존 폴더에 새 ZIP 이름을 지정하세요.")
    with TemporaryDirectory(dir=output.parent) as stage:
        root = Path(stage) / "tool"
        installer(root)
        files = {p.relative_to(root).as_posix(): read_file(p) for p in root.rglob("*") if p.is_file()}
        for edition, digest in targets.items():
            name = f"{edition}.tar.gz"
            files["server/" + name] = checked(server / name, digest, 16 << 20)
        files["README.md"] = read_file(guide)
        files["SHA256SUMS"] = "".join(
            f"{sha256(data).hexdigest()}  {key}\n" for key, data in sorted(files.items())
        ).encode()
        archive = Path(stage) / filename
        with ZipFile(archive, "x") as zip_out:
            for key, data in sorted(files.items()):
                item = ZipInfo(key)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                zip_out.writestr(item, data)
        archive.chmod(0o600)
        with ZipFile(archive) as package:
            if package.namelist() != sorted(files) or any(package.read(k) != v for k, v in files.items()):
                raise ValueError("갱신 도구와 생성된 ZIP을 대조하세요.")
        digest = sha256(archive.read_bytes()).hexdigest()
        os.link(archive, output)
    return digest


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True, help="R10.49.40 server folder")
    parser.add_argument("--output", type=Path, required=True, help="New ZIP path")
    options = parser.parse_args()
    try:
        print(build(options.server, options.output), options.output.name)
    except (OSError, ValueError) as error:
        parser.error(str(error))
