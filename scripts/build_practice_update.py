"""Build the R10.49.40 → .41 same-edition classroom update and interruption recovery kit."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_transfer_update as previous
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked, read_file


ARCHIVE = "Autograde-Python-Update-R10.49.41.zip"
TRANSITION = "autosave-r10.49.40-r10.49.41"
TARGET = {
    "standard": "a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741",
    "google": "2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68",
}
RELEASES = {
    **{k: v for k, v in previous.RELEASES.items() if v[1] == 40},
    '16feab0dec5cc30ed7dcd773616a7e0b81e751fc27c708cbe70f1e0283e74264': ("standard", 41),
    '0dd25e77b9076399296ce938f6db891f4837eddf79292bba475fcfaab02ca5c3': ("google", 41),
}
PAYLOADS = {
    **{k: v for k, v in previous.PAYLOADS.items() if k[1] == 40},
    ("standard", 41): "d2f852f55799d9c45412333a05853b10a274be9defd9c5e01f1c420887bb9bc7",
    ("google", 41): "643d073ddd074f9dc1158e9afe7a035301b15d8952e3482a87da7e016bb92ab9",
}

# Reuse the issued switcher, including its preflight, backup checks, data
# verification and crash journal. Require the exact inputs reviewed for .40.
ORIGINAL = {
    "maintain.py": "035ada5ef7f3a5110eddd33f09cd123af1ea3a9b62d71aa8054bc90f225c4064",
    "proxy-review.py": "bf10bc4fc04c8a16fef2145470438539f806348a0c042c32287bdff7ffea03f2",
    "scripts/deploy/upgrade_release.py": "d9643da19d093347fbdb4483990bc2f95f0001f3c3e3ea2186f266d2888a2836",
    "scripts/deploy/upgrade_web.py": "5b1e1550b088319c15eb46b7a903cd34ffee9fa73a9df3212c128ca770e7aee3",
}


def _policy(text):
    registrations = text[text.index("RELEASES = "):text.index("def _review(")]
    text = replace_once(text, registrations, f'''RELEASES = {RELEASES!r}
PAYLOADS = {PAYLOADS!r}


def transition(start):
    if type(start) is not int or start != 40:
        raise ValueError("같은 판의 R10.49.40 설치본과 백업을 확인하세요.")
    return "{TRANSITION}"


''')
    for old, new in (
        ("R10.49.39 → R10.49.40", "R10.49.40 → R10.49.41"),
        ("R10.49.39 또는 R10.49.40", "R10.49.40 또는 R10.49.41"),
        ("end != 40", "end != 41"),
        ("같은 판의 R10.49.40으로만", "같은 판의 R10.49.41로만"),
    ):
        text = replace_once(text, old, new)
    return text


def _launcher(text, pins):
    registrations = text[text.index("TRANSFER = "):text.index("def read_file(")]
    text = replace_once(text, registrations,
                        f"AUTOSAVE = {TARGET!r}\nMANIFESTS = {RELEASES!r}\nTOOLS = {pins!r}\n\n\n")
    for old, new in (
        ("R10.49.39 또는 R10.49.40", "R10.49.40 또는 R10.49.41"),
        ("TRANSFER.get(edition)", "AUTOSAVE.get(edition)"),
        ("return 40", "return 41"),
        ("version not in (39, 40) or target != 40", "version not in (40, 41) or target != 41"),
        ("먼저 같은 판의 R10.49.39를", "먼저 같은 판의 R10.49.40을"),
        ("if target != 40:", "if target != 41:"),
        ("R10.49.40용 도구", "R10.49.41용 도구"),
        ("proxy-review.py와 실제 설정에서 다른 수업의 과제 가져오기와 성적표 경로를 확인하세요.",
         "proxy-review.py와 실제 설정에서 학생의 서버 임시본 경로를 확인하세요."),
        ("제출·점수·성적표를 대조하고 백업 복원을 점검한 뒤 모의 분반에서 비공개 초안 복사를 확인하세요.",
         "제출·점수·성적표·임시본을 대조하고 백업 복원을 점검한 뒤 모의 분반에서 학생 본인 확인과 자동 저장을 시험하세요."),
    ):
        text = replace_once(text, old, new)
    return text


def install_tool(folder):
    previous.install_tool(folder)
    original = {name: checked(folder / name, pin).decode() for name, pin in ORIGINAL.items()}
    release = "scripts/deploy/upgrade_release.py"
    text = replace_once(original[release], "→ R10.49.40'", "→ R10.49.41'")
    text = replace_once(text, "for v in (39,)", "for v in (40,)")
    (folder / release).write_bytes(text.encode())
    policy = "scripts/deploy/upgrade_web.py"
    (folder / policy).write_bytes(_policy(original[policy]).encode())
    proxy = replace_once(original["proxy-review.py"], "R10.49.40 gradebook and assignment routes",
                         "R10.49.41 gradebook, assignment and private draft routes")
    proxy = replace_once(proxy, "    report = dict(status=status, changes=changes,", '''
    message += " 학생 계정에서 POST /student/api/course/{course}/assignments/{assignment}/practice-draft를 점검하세요."
    report = dict(status=status, changes=changes, practice_draft_route=route,''')
    (folder / "proxy-review.py").write_bytes(proxy.encode())
    tools = folder / "scripts/deploy"
    pins = {p.name: sha256(read_file(p)).hexdigest() for p in sorted(tools.iterdir())}
    (folder / "maintain.py").write_bytes(_launcher(original["maintain.py"], pins).encode())
    for name in ORIGINAL:
        compile(read_file(folder / name), name, "exec")


def build(server: Path, output: Path):
    return previous.bundle(server, output, installer=install_tool, targets=TARGET, filename=ARCHIVE,
                           guide=ROOT / "scripts/practice_update_guide.md")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True, help="R10.49.41 server folder")
    parser.add_argument("--output", type=Path, required=True, help="New ZIP path")
    args = parser.parse_args()
    try:
        print(build(args.server, args.output), args.output.name)
    except (OSError, ValueError) as error:
        parser.error(str(error))
