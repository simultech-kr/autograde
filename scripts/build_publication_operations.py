"""Produce one release-specific operations kit for the reviewed publication-aware server."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_candidate, build_transfer_review as review
from scripts.institution_receiving.receive import _write
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot import reboot_check
from scripts.ubuntu_release import DEFAULT as RELEASE, PROFILES, resolve

# The original API is still pinned to the original kit. New callers select explicitly.
_default = resolve(RELEASE)
REVISION, KIT, CANDIDATE = _default.revision, _default.kit, _default.candidate
ARCHIVES, MANIFESTS = _default.archives, _default.manifests
SERVICE = "autograde-portal@.service"
TOOL = "Autograde-Transfer.pyz"
ERROR = "검토한 서버 판과 설치·운영 파일 지문을 확인하세요."


def reviewed(media, *, release=RELEASE):
    """Bind the runner to both immutable installer ZIPs and their installed manifests."""
    profile = resolve(release)
    profile.check_evidence()
    candidate = media / ("Autograde-Portal-Review-" + release) / "candidate"
    build_portal_candidate.verify(candidate, profile.candidate)
    archives = {}
    for edition, pin in profile.archives.items():
        raw = _read(candidate / "portal" / f"Autograde-Portal-{edition}.zip", 16 << 20)
        _require(sha256(raw).hexdigest() == pin, ERROR)
        with ZipFile(BytesIO(raw)) as archive:
            digest = sha256(archive.read(edition + ".tar.gz")).hexdigest()
        _require(digest == profile.servers[edition], ERROR)
        files = verified_server(BytesIO(raw), edition, digest)
        metadata = json.loads(files["RELEASE.json"])
        inventory = json.loads(files["source/.autograde-source-manifest.json"])
        _require(metadata["source_commit"] == profile.revision and metadata["modified"] is False
                 and sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest() == profile.manifests[edition]
                 and "src/autograde/backup_publication_health.py" in inventory
                 and all(sha256(files["source/" + key]).hexdigest() == value for key, value in inventory.items()),
                 ERROR)
        archives[edition] = raw
    return archives


def restrict(code, *, release=RELEASE):
    """Replace the entire original release table. Do not widen earlier kits' admission rules."""
    start = b"MANIFESTS = {\n"
    _require(code.count(start) == 1, ERROR)
    first, data = code.split(start)
    original, last = data.split(b"\n}", 1)
    expected = "".join(f'    "{k}": ("{a}", "{b}"),\n' for k, (a, b) in reboot_check.MANIFESTS.items()).encode()
    _require(original + b"\n" == expected, ERROR)
    current = "".join(f'    "{pin}": ("{release}", "{edition}"),\n'
                      for edition, pin in resolve(release).manifests.items()).encode()
    return first + start + current + b"}" + last


def tools(*, release=RELEASE):
    base = ROOT / "scripts/ubuntu_boot"
    service = _read(base / SERVICE, 4096)
    _require(sha256(service).hexdigest() == reboot_check.PINS[reboot_check.UNIT], ERROR)
    with ZipFile(BytesIO(review.tool())) as original:
        members = {k: original.read(k) for k in original.namelist()}
    old_pin = reboot_check.PINS[reboot_check.BOOT]
    _require(sha256(members["portal_boot.py"]).hexdigest() == old_pin, ERROR)
    boot = restrict(members["portal_boot.py"], release=release)
    check = restrict(members["reboot_check.py"], release=release)
    _require(check.count(old_pin.encode()) == 1, ERROR)
    members["portal_boot.py"] = boot
    members["reboot_check.py"] = check.replace(old_pin.encode(), sha256(boot).hexdigest().encode())
    for name in ("portal_boot.py", "reboot_check.py"):
        compile(members[name], name, "exec", dont_inherit=True)
    return {SERVICE: service, "portal_boot.py": boot, TOOL: review.first._archive(members)}


def contents(*, release=RELEASE):
    files = tools(release=release)
    files.update(guides(release=release))
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {k}\n"
                                    for k, data in sorted(files.items())).encode()
    return files


def publish(media, target, verify, *, release=RELEASE):
    profile = resolve(release)
    _require(target.name == profile.kit + ".zip" and target.parent.resolve(strict=True) == target.parent,
             "운영 도구의 배포 파일 이름과 경로를 확인하세요.")
    reviewed(media, release=release)
    expected = review.first._archive(contents(release=release), profile.kit + "/")
    _require(sha256(expected).hexdigest() == profile.operations, ERROR)
    if not verify:
        _require(not os.path.lexists(target), "기존 배포본은 보존하세요.")
        _write(target, expected)
    _require(_read(target, len(expected)) == expected, ERROR)
    return sha256(expected).hexdigest()


def adapt(doc, introductory):
    lines = []
    for line in doc.splitlines():
        for keyword, replacement in introductory.items():
            if line.startswith(keyword):
                line = replacement
                break
        lines.append(line)
    return "\n".join(lines) + "\n"


def guides(*, release=RELEASE):
    profile = resolve(release)
    from scripts.ubuntu_boot.operations_guide import render
    docs = ROOT / "docs/operations"
    boot = adapt(_read(docs / "ubuntu-boot.md", 65536).decode(), {
        "이 도구는 기관 내부": (
            f"이 도구는 기관 내부 시험용입니다. 대상은 Python 기관판 `{release}`입니다. "
            "실제 장비에서 등록 전후와 재부팅 후 5단계의 확인을 완료하세요. "
            "Google 연동판은 인증 설정과 실계정 검증도 필요합니다."),
        "- 설치와 첫 관리자": (
            "- 첫 설치라면 관리자 생성과 수동 기동 점검을 완료하세요. 이전 중인 교체 장비는 "
            "복원을 마치고 이전 점검의 restored 단계가 성공한 후에만 기동하세요. "
            "Google 연동판은 해당 판의 `check-google`도 먼저 통과해야 합니다."),
    }).replace("Autograde-Ubuntu-Boot", profile.kit)
    transfer = adapt(_read(review.DOC, 65536).decode(), {
        "- 지원 대상으로": (
            f"- Python 기관판 `{release}`의 표준판 및 Google 연동판에 맞춘 도구입니다. "
            "원본과 새 장비의 판과 로그인 방식이 모두 같아야 합니다. "
            "실제 전환 전 합성 수업으로 인수 시험을 진행하세요."),
        "설치된 서버의 운영 화면": (
            "수업 중 운영 화면은 성적표·개인 자료·시험지의 공개 내용과 대상을 비교합니다. "
            "학생의 단순 다운로드는 경고를 발생시키지 않습니다. 장비 이전 시에는 요청 이력도 맞아야 합니다."),
    }).replace("Autograde-Ubuntu-Transfer-2", profile.kit)
    backup = adapt(_read(docs / "backup-publications.md", 65536).decode(), {
        "![": "", "[모바일": "", "단순 자료 요청": (
            "학생의 단순 자료 요청과 아직 공개한 적 없는 새 초안으로는 경고를 띄우지 않습니다. "
            "변경 없음 표시만으로 실제 파일의 복원을 보장할 수 없습니다. 장비를 바꾸기 전에는 이전 절차를 따르세요."),
        "[시험 기록]": (
            "기존 판에서 업그레이드하거나 복귀하는 절차는 포함하지 않습니다. "
            "빈 시험 환경에 설치하고 같은 판 사이에서만 이전하세요."),
    }).replace("[기관 운영 절차](institution-operations.md)", "기관 운영 절차")
    # The backup guide comes from the original publication-aware release.
    _require(backup.count(RELEASE) == 1, ERROR)
    sections = {"boot": boot, "backup": backup.replace(RELEASE, release), "transfer": transfer}
    _require(not any(other in body for other in PROFILES if other != release for body in sections.values()), ERROR)
    _require(all(previous not in text for previous in ("6e6e9655ee88", "08ca712571a0") for text in sections.values())
             and all("](" not in text and text.startswith("# ") for text in sections.values()), ERROR)
    return {"START.html": render(sections, release, dict(profile.archives)),
            **{key.upper() + ".md": text.encode() for key, text in sections.items()}}


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=PROFILES, default=RELEASE)
    parser.add_argument("--media", required=True, type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=_cli_path)
    mode.add_argument("--output", type=_cli_path)
    args = parser.parse_args()
    os.umask(0o077)
    target = args.verify or args.output
    print(publish(args.media, target, bool(args.verify), release=args.release), "", target.name)
    print(sha256(contents(release=args.release)["SHA256SUMS"]).hexdigest(), " SHA256SUMS")


if __name__ == "__main__":
    main()
