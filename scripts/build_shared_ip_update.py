"""Build the same-edition R10.49.41 → .42 shared-classroom update and recovery kit."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_practice_update as previous
from scripts.build_transfer_update import bundle
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked, read_file


ARCHIVE = "Autograde-Python-Update-R10.49.42.zip"
TRANSITION = "shared-ip-r10.49.41-r10.49.42"
TARGET = {
    "standard": "e4bfc2f1e842cab9924b2c996986f4f122d73ea5d6263f2e98d7e12ffc2a999e",
    "google": "80143ae75a5498bdc3275f9410b32f4950b3371c2f22c4bfac61e00a73dd3544",
}
RELEASES = {
    **{k: v for k, v in previous.RELEASES.items() if v[1] == 41},
    "5dc468881038d3ce524146958099850e00cec1e7989569a2746d476142a730ea": ("standard", 42),
    "e5570920b5e1b39b1bb65910e69812cb90e4fb6ada78bdde1e2599ee41856b0d": ("google", 42),
}
PAYLOADS = {
    **{k: v for k, v in previous.PAYLOADS.items() if k[1] == 41},
    ("standard", 42): "46a594f1c7309d1a69bf26a09aff70b843563b21df39196fd461ed47c4c3baff",
    ("google", 42): "0cd5fe2b6281a931573174f6c3a2d59a7c0bc9b70c4f1060f29e1e04f1d27e7e",
}

# Rebuild the last released tool in an empty private directory. Reject silent
# changes in the switcher, its crash journal or its pinned proxy renderer.
PORTAL = "proxy/config/nginx-autograde-portal.conf.example"
PORTAL_42 = "2bd48e1512a6a762312d1e7c332bf4eecd31b69ddf31d9e3120ccfd646831d10"
ORIGINAL = {
    "maintain.py": "e08a696cf2c1b6a219aaa3bfade034028aa662bd29dfba5d60b49365527f7e65",
    "proxy-review.py": "268ac90a2d9450729a86ef46b94dbbff2e1d72ccf924337011070147ccea6c46",
    "proxy/config/nginx-autograde-next.locations.conf.example": "f5571cd9b457499dd9bdd3d73187a194f84739f49a2c20d7e639c20ae6b6975a",
    PORTAL: "0b2036d95e8108be417e206f122a88ce38204f481ff80b477d66ede756ed140c",
    "proxy/deployment_config.py": "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
    "scripts/deploy/upgrade_compatibility.py": "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938",
    "scripts/deploy/upgrade_release.py": "8312c638e1af2d06b49029add3d5baee85dabbeb9ec11c988a32d5810468999e",
    "scripts/deploy/upgrade_tree.py": "fbfade14b6e9f3f66e7f693a5c6312cb2984bfe18c6f7f871d96d00e1294eec0",
    "scripts/deploy/upgrade_web.py": "0d0269d077a3e9ce0be4e3815e5a1b8d16081a36a194854e4932732b5611a4c8",
}


def _policy(text):
    registrations = text[text.index("RELEASES = "):text.index("def _review(")]
    text = replace_once(text, registrations, f'''RELEASES = {RELEASES!r}
PAYLOADS = {PAYLOADS!r}


def transition(start):
    if type(start) is not int or start != 41:
        raise ValueError("같은 판의 R10.49.41 설치본과 백업을 확인하세요.")
    return "{TRANSITION}"


''')
    for old, new in (
        ("R10.49.40 → R10.49.41", "R10.49.41 → R10.49.42"),
        ("R10.49.40 또는 R10.49.41", "R10.49.41 또는 R10.49.42"),
        ("end != 41", "end != 42"),
        ("같은 판의 R10.49.41로만", "같은 판의 R10.49.42로만"),
    ):
        text = replace_once(text, old, new)
    return text


def _launcher(text, pins):
    registrations = text[text.index("AUTOSAVE = "):text.index("def read_file(")]
    text = replace_once(text, registrations,
                        f"SHARED_IP = {TARGET!r}\nMANIFESTS = {RELEASES!r}\nTOOLS = {pins!r}\n\n\n")
    for old, new in (
        ("R10.49.40 또는 R10.49.41", "R10.49.41 또는 R10.49.42"),
        ("AUTOSAVE.get(edition)", "SHARED_IP.get(edition)"),
        ("return 41", "return 42"),
        ("version not in (40, 41) or target != 41", "version not in (41, 42) or target != 42"),
        ("먼저 같은 판의 R10.49.40을", "먼저 같은 판의 R10.49.41을"),
        ("if target != 41:", "if target != 42:"),
        ("R10.49.41용 도구", "R10.49.42용 도구"),
        ("proxy-review.py와 실제 설정에서 학생의 서버 임시본 경로를 확인하세요.",
         "proxy-review.py로 임시 저장 전용 요청 한도를 검토하고 실제 Nginx에서 적용 여부를 확인하세요."),
        ("모의 분반에서 학생 본인 확인과 자동 저장을 시험하세요.",
         "모의 분반에서 같은 IP로 자동 저장과 자리 교대를 시험하세요."),
    ):
        text = replace_once(text, old, new)
    return text


def install_tool(folder):
    previous.install_tool(folder)
    if {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} != ORIGINAL.keys():
        raise ValueError("기준 갱신 도구의 파일 목록을 확인하세요.")
    original = {name: checked(folder / name, pin).decode() for name, pin in ORIGINAL.items()}
    release = "scripts/deploy/upgrade_release.py"
    text = replace_once(original[release], "→ R10.49.41'", "→ R10.49.42'")
    text = replace_once(text, "for v in (40,)", "for v in (41,)")
    (folder / release).write_bytes(text.encode())
    policy = "scripts/deploy/upgrade_web.py"
    (folder / policy).write_bytes(_policy(original[policy]).encode())
    tools = folder / "scripts/deploy"
    pins = {p.name: sha256(read_file(p)).hexdigest() for p in sorted(tools.iterdir())}
    (folder / "maintain.py").write_bytes(_launcher(original["maintain.py"], pins).encode())

    from scripts import shared_ip_proxy_review
    shared_ip_proxy_review.install(folder)
    checked(folder / PORTAL, PORTAL_42)
    for name in ORIGINAL:
        if name.endswith(".py"):
            compile(read_file(folder / name), name, "exec")


def build(server: Path, output: Path):
    return bundle(server, output, installer=install_tool, targets=TARGET, filename=ARCHIVE,
                  guide=ROOT / "scripts/shared_ip_update_guide.md")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True, help="R10.49.42 server folder")
    parser.add_argument("--output", type=Path, required=True, help="New ZIP path")
    args = parser.parse_args()
    try:
        print(build(args.server, args.output), args.output.name)
    except (OSError, ValueError) as error:
        parser.error(str(error))
