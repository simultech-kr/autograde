"""Assemble the standalone setup tool for the six verified Python classroom kits."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as bundle
from scripts.build_compact_portal import SUPPORTED_RELEASES, archive, bind_literal, select_release
from scripts.portal_setup import driver, page

VALIDATOR = "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab"
TOOL = "Autograde-Setup.pyz"
ZIP = "Autograde-Server-Setup-" + driver.VERSION + ".zip"


def tool(release_number=51):
    if release_number == 63:
        from scripts.portal_update import lookup_install as release
    elif release_number == 62:
        # Only available via the replacement utility. No stand-alone .62 delivery.
        from scripts.portal_update import receipt_install as release
    else:
        release = select_release(release_number)
    manifests = bundle._read(ROOT / f"docs/testing/assets/compact{release_number}/SHA256SUMS", 4096)
    pin = driver.SUMS_PIN if release_number == 51 else release.SUMS_PIN
    if sha256(manifests).hexdigest() != pin:
        raise ValueError("설치 도구의 원본 지문 목록이 다릅니다.")
    members = {"__main__.py": "portal_setup/main.py",
               "scripts/deploy/deployment_config.py": "deploy/deployment_config.py",
               "scripts/portal_setup/driver.py": "portal_setup/driver.py",
               "scripts/portal_setup/host.py": "portal_setup/host.py",
               "scripts/delivery_signature/verify.py": "delivery_signature/verify.py"}
    files = {"archives.sha256": manifests}
    for member, path in members.items():
        code = bundle._read(ROOT / "scripts" / path, 128 << 10)
        if path == "portal_setup/driver.py":
            code = bind_literal(code, driver.VERSION, release.VERSION)
            code = bind_literal(code, driver.SUMS_PIN, pin)
        compile(code, member, "exec")
        files[member] = code
        for parent in Path(member).parents:
            if parent != Path("."):
                files[(parent / "__init__.py").as_posix()] = b""
    if sha256(files["scripts/deploy/deployment_config.py"]).hexdigest() != VALIDATOR:
        raise ValueError(f"설정 검증기가 {release.VERSION}의 원본과 다릅니다.")
    return archive(files)


def bundled_guide(source, page_name, version=driver.VERSION):
    """Make references clickable only where the generated files exist."""
    content = bundle._read(ROOT / "scripts/portal_setup" / source, 32 << 10).decode("utf-8")
    if version == "R10.49.61":
        content += """

## .61 통합 설치본과 운영 도구

갱신 ZIP에서 안내한 별도 설치 매체가 이 판으로 제공됩니다. 같은 기종·계정 방식의 .61 원본 서버 ZIP과 설치 설정을 보관하세요. .60용 운영 도구는 사용할 수 없습니다.

교체 장비에는 같은 기관 ID, 판과 절대 경로로 새로 설치합니다. 복원 전에는 관리자 생성과 서비스 시작을 하지 않습니다. 중지한 원래 설치의 최신 data 사본과 백업을 각각 보관하고 복원 연습에서 대조하세요. 신청·배정 상태가 다르거나 이력 검증에 실패하면 원본을 지우지 말고 마지막 변경 이후의 백업을 확인하세요.

공식 접수·채점·공개 수와 IDE 저장본·배포 중인 확장 수를 각각 확인하세요. 복원한 뒤에는 중지 상태에서 새 백업과 복원 연습을 마치세요. 시험망에서 기동한 후 관리자 MFA, 학생의 수강 상태와 점수, 미제출 코드, IDE 승인 목록과 실제 채점을 확인하세요.
"""
    for target in (page_name, "SHA256SUMS"):
        pattern = r"\*\*([^*\n]+)\*\*\(`" + re.escape(target) + r"`\)"
        content, count = re.subn(pattern, rf"[\1]({target})", content)
        if not count:
            raise ValueError(f"{source}에 {target} 안내가 없습니다.")
    return content.replace(driver.VERSION, version).encode("utf-8")


def build(output, *, check=False, release_number=51):
    version = select_release(release_number).VERSION
    files = {TOOL: tool(release_number), "START.html": page.render(version),
             "README.md": bundled_guide("README.md", "START.html", version)}
    name = ZIP.replace(driver.VERSION, version)
    return dict(release=version, checked=check, signed=False, production_approved=False,
                sha256=bundle.write_bundle(output, files, name, check=check))


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--release", dest="release_number", type=int, choices=SUPPORTED_RELEASES, default=51)
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(parser.parse_args())), sort_keys=True, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"시험 설치 도구 생성 중단 · {error}\n")
