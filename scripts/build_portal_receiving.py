"""Prepare independent portal verifiers, or stage an externally signed operator ZIP."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as kit, build_delivery_signature as delivery

RELEASE = "R10.49.48"
OPERATOR = f"Autograde-Portal-{RELEASE}-Operator.zip"
TOOL = f"Autograde-Portal-Verify-{RELEASE}.zip"
# Bind the reviewed outer ZIP, including the landing page and all inner archives.
# Nothing supplied by the sender can replace these values or choose another role.
PACKAGES = {
    OPERATOR: ("institution", "", 41490536, "fd97d4e7f2dd617889585a7089e9a28f49c371173a8f731c33804ce22adcf869"),
}
LAB_RELEASE = "R10.49.49"
LAB_OPERATOR = f"Autograde-Portal-{LAB_RELEASE}-Operator.zip"
LAB_PROXY = "Autograde-Portal-Lab-Proxy-R10.49.48.zip"
LAB_PACKAGES = {
    LAB_OPERATOR: ("institution", "", 41511072, "8a0b977d621b7892dbb901e658583bc4d20576985e8bf2e40a5e865efd085449"),
}
UX_RELEASE = "R10.49.50"
UX_OPERATOR = f"Autograde-Portal-{UX_RELEASE}-Operator.zip"
UX_PACKAGES = {
    UX_OPERATOR: ("institution", "", 41533247, "2c5eb71ea88b62a63ad5d04d3d1acc092c3e4af8c46e207aacb3b582f1ac17f7"),
}
TARGETS = (RELEASE, LAB_RELEASE, UX_RELEASE)


def catalog(target):
    if target == RELEASE:
        return PACKAGES
    if target == LAB_RELEASE:
        return LAB_PACKAGES
    if target == UX_RELEASE:
        return UX_PACKAGES
    raise ValueError("검증할 운영자 ZIP 버전을 확인하세요.")


def manifest(target=RELEASE):
    return kit.delivery_manifest(target, catalog(target))


def check_lab_operator(data):
    """Match all nine paths and their bytes to the independent .49 release recipe."""
    from scripts import assemble_lab_delivery as assembly

    if LAB_PROXY not in assembly.PINS:
        raise ValueError("기존 Nginx 설정 보조 도구를 확인하세요.")
    return _check_files(data, assembly, LAB_RELEASE, 9)


def check_ux_operator(data):
    """The .50 kit ships only the eight reviewed files, with no proxy change tool."""
    from scripts import assemble_ux_delivery as assembly

    if LAB_PROXY in assembly.PINS:
        raise ValueError("이전 설치용 Nginx 보조 도구가 포함되어 있습니다.")
    return _check_files(data, assembly, UX_RELEASE, 8)


def _check_files(data, assembly, target, count):
    prefix = f"Autograde-Portal-{target}/"
    pins = {**assembly.PINS, "index.html": sha256(assembly.landing()).hexdigest()}
    sums = "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode("ascii")
    pins["SHA256SUMS"] = sha256(sums).hexdigest()
    if assembly.release.VERSION != target or len(pins) != count:
        raise ValueError("검토한 운영자 ZIP의 구성과 버전을 확인하세요.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            if sorted(archive.namelist()) != sorted(prefix + name for name in pins):
                raise ValueError(f"운영자 ZIP의 {count}개 파일 목록이 일치하지 않습니다.")
            for name, pin in pins.items():
                item = archive.getinfo(prefix + name)
                if item.file_size > 32 << 20 or sha256(archive.read(item)).hexdigest() != pin:
                    raise ValueError(f"운영자 ZIP의 파일을 확인하세요. {name}")
    except BadZipFile as exc:
        raise ValueError("운영자 ZIP을 읽을 수 없습니다.") from exc
    return pins


def _screen(raw, target=RELEASE):
    template = kit._read(ROOT / "scripts/portal_receiving/verify.html", 32 << 10).decode()
    verifier = kit._read(kit.SOURCE / "sshsig.js", 16 << 10).decode()
    page = (template.replace("@@SSHSIG@@", verifier).replace("@@MANIFEST@@", b64encode(raw).decode())
            .replace("@@NAMESPACE@@", kit.NAMESPACE).replace("@@RELEASE@@", target)
            .replace("@@ZIP@@", next(iter(catalog(target)))))
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        page = page.replace(f"@@{tag.upper()}@@", b64encode(sha256(block.encode()).digest()).decode())
    if "@@" in page:
        raise ValueError("검증 화면의 연결을 확인하세요.")
    return page.encode()


def _guide(target, raw):
    guide = kit._read(ROOT / "docs/operations/portal-receiving.md", 16 << 10)
    if target == RELEASE:
        return guide
    _, _, size, pin = catalog(target)[next(iter(catalog(target)))]
    text = (guide.decode().replace(RELEASE, target)
            .replace("41,490,536", f"{size:,}").replace(PACKAGES[OPERATOR][3], pin)
            .replace(sha256(manifest()).hexdigest(), sha256(raw).hexdigest())
            .replace(' --folder "$files"', f' --target {target} --folder "$files"'))
    note = ("운영자 ZIP에는 파일 9개가 있습니다. 기존 R10.49.48 서버의 Nginx 설정을 검토할 때만 "
            f"`{LAB_PROXY}`을 사용하세요. R10.49.49 신규 설치에는 이 설정이 기본으로 포함됩니다.")
    if target == UX_RELEASE:
        note = ("운영자 ZIP에는 파일 8개가 있습니다. 새 평가판과 R10.49.49 동일 판 갱신용입니다. "
                "실습실 모의 수업 ZIP은 별도로 확인하세요. 이 검증 도구의 서명 범위에 포함되지 않습니다.")
    return text.replace("## 발행 담당자가 준비하는 방법", note + "\n\n## 발행 담당자가 준비하는 방법").encode()


def prepare(folder, output, *, check=False, target=RELEASE):
    payloads = kit.snapshot(folder, catalog(target))
    if target == LAB_RELEASE:
        check_lab_operator(payloads[LAB_OPERATOR])
    if target == UX_RELEASE:
        check_ux_operator(payloads[UX_OPERATOR])
    raw = manifest(target)
    files = {
        "VERIFY.html": _screen(raw, target),
        "Autograde-Verify.pyz": delivery._terminal(raw, False),
        "delivery.json": raw,
        "README.md": _guide(target, raw),
    }
    return kit.write_bundle(output, files, f"Autograde-Portal-Verify-{target}.zip", check=check)


def stage(folder, output, *, signature, public_key, fingerprint, target=RELEASE):
    return kit.stage_delivery(folder, output, target, catalog(target), audience="institution",
                              signature=signature, public_key=public_key, fingerprint=fingerprint)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "stage"):
        part = commands.add_parser(name, allow_abbrev=False)
        part.add_argument("--target", action="append", choices=TARGETS, help=f"운영자 ZIP 버전 (기본 {RELEASE})")
        part.add_argument("--folder", action="append", type=Path, required=True, help="운영자 ZIP이 있는 폴더")
        part.add_argument("--output", action="append", type=Path, required=True)
        if name == "prepare":
            part.add_argument("--check", action="store_true", help="기존 검증 도구를 변경 없이 대조합니다.")
        else:
            for option in ("signature", "public-key", "fingerprint"):
                part.add_argument("--" + option, action="append", type=str if option == "fingerprint" else Path,
                                  required=True)
    options = vars(parser.parse_args(argv))
    action, check = options.pop("command"), options.pop("check", False)
    options["target"] = options["target"] or [RELEASE]
    if any(len(items) != 1 for items in options.values()):
        parser.error("각 항목을 한 번만 입력하세요.")
    args = {key: values[0] for key, values in options.items()}
    try:
        if action == "prepare":
            result = dict(verifiers=prepare(**args, check=check), release=args["target"],
                          signed=False, production_approved=False)
        else:
            result = stage(**args)
    except FileExistsError:
        parser.exit(1, "기존 자료를 덮어쓰지 않습니다. 새 폴더 경로를 지정하세요.\n")
    except ValueError as exc:
        parser.exit(1, f"검증 중단 · {exc}\n")
    except (OSError, RuntimeError):
        parser.exit(1, "검증 중단 · 파일 경로와 접근 권한을 확인하세요.\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    main()
