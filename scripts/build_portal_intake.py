"""Build an independent receiver or prepare one externally signed portal trial package."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_cohort_receiving as kit
from scripts.delivery_signature import verify
from scripts.institution_receiving import receive as transfer
from scripts.portal_intake import catalog, intake, notices
from scripts.portal_update import access_release


HERE = ROOT / "scripts/portal_intake"
TOOL = f"Autograde-Intake-{intake.RELEASE}.zip"
NOTICES = f"Autograde-Notices-{intake.RELEASE}.zip"
CLI = "Autograde-Receive.pyz"
TEMPLATES = {
    "README.md": "c064f5967572ba3e8ddebd8823c7e549f2f37863b4fc06b4efa3b0154e32703a",
    "intake.py": "5c9f8ae4c3d5ef6265537733c2ea1fdbf5029faa732a66646f60ee38755f2b81",
    "verify.html": "ac4c6805430d2676dbf75eb3d24f04e4fa9e9edc9c787afd7872930b1ae04698",
}
OPERATIONS = f"Autograde-Server-Operations-{access_release.VERSION}.zip"
REBUILD = "Autograde-Rebuild.pyz"


def manifest(release=52):
    name = catalog.update(release)
    raw = kit._read(HERE / ("delivery.json" if release == 52 else f"delivery{release}.json"), 16 << 10)
    catalog.selected(raw, name, release)
    return raw


def operator_name(release):
    return f"Autograde-Server-Operations-{catalog.version(release)}.zip"


def setup_name(release):
    return f"Autograde-Server-Setup-{catalog.version(release)}.zip"


def operator_files(release):
    spec = catalog if release == 53 else catalog.SERIES[release]
    return {operator_name(release): spec.OPERATOR_ZIP_PIN, REBUILD: spec.REBUILD_PIN}


def render(name, release=52):
    """Bind reviewed templates to the selected pair without changing older kits."""
    catalog.version(release)
    raw = kit._read(HERE / name, 64 << 10)
    if release == 52:
        return raw
    verify._require(sha256(raw).hexdigest() == TEMPLATES[name], "수령 도구의 원본을 확인하세요.")
    text = re.sub(r"(R10\.49\.|(?<=\s)\.)(51|52)(?!\d)",
                  lambda m: m[1] + str(int(m[2]) + release - 52), raw.decode())
    text = text.replace(".52을", ".52를").replace(".53로", ".53으로").replace(".54을", ".54를")
    if name == "intake.py":
        verify._require(text.count(intake.PIN) == 1, "수령 도구의 목록 지문을 확인하세요.")
        text = text.replace(intake.PIN, catalog.manifest_pin(release))
    if name == "README.md":
        extra = kit._read(HERE / "upgrade53.md", 12 << 10).decode()
        if release > 53:
            extra = re.sub(r"\.(52|53)(?!\d)", lambda m: f".{int(m[1]) + release - 53}", extra)
            extra = extra.replace(".53로", ".53으로").replace(".53와", ".53과")
        for member, pin in operator_files(release).items():
            marker = f"__SHA256__  {member}"
            verify._require(extra.count(marker) == 1, "운영 도구 안내의 지문 위치를 확인하세요.")
            extra = extra.replace(marker, f"{pin}  {member}")
        text += "\n" + extra
    if release == 61 and name == "README.md":
        extra = kit._read(HERE / "recovery61.md", 12 << 10).decode()
        verify._require(extra.count("__SETUP_SHA256__") == 1, "교체 설치 도구의 지문 위치를 확인하세요.")
        text += "\n" + extra.replace("__SETUP_SHA256__", catalog.SERIES[release].SETUP_ZIP_PIN)
    if release in (60, 61):
        # Keep the already issued guides byte-identical.
        text = text.replace(".60로", ".60으로").replace(".60를", ".60을").replace(".60와", ".60과")
    return text.encode()


def operator_zip(release=53):
    from scripts import build_server_operations
    name = operator_name(release)
    pin = operator_files(release)[name]
    with TemporaryDirectory(prefix="intake-operator-") as temp:
        output = Path(temp).resolve() / "operator"
        build_server_operations.build(output, release_number=release)
        raw = kit._read(output / name, 256 << 10)
    verify._require(sha256(raw).hexdigest() == pin, "운영 도구 지문이 다릅니다.")
    return raw


def rebuild_tool(media, release=53):
    from scripts.portal_compact.rebuild import build
    media = media.resolve(strict=True)
    raw = build(media) if release == 53 else build(media, release)
    verify._require(sha256(raw).hexdigest() == operator_files(release)[REBUILD], "설치 ZIP 재구성 도구 지문이 다릅니다.")
    return raw


def replacement_zip(release):
    """Keep the small clean-install tool available to update-only institutions."""
    from scripts import build_server_setup
    with TemporaryDirectory(prefix="intake-setup-") as temp:
        output = Path(temp).resolve() / "setup"
        build_server_setup.build(output, release_number=release)
        raw = kit._read(output / setup_name(release), 256 << 10)
    verify._require(sha256(raw).hexdigest() == catalog.SERIES[release].SETUP_ZIP_PIN,
                    "교체 설치 도구 지문이 다릅니다.")
    return raw


def screen(raw, release=52):
    catalog.selected(raw, catalog.update(release), release)
    page = render("verify.html", release).decode()
    for name, value in (("SSH_VERIFY", kit._read(kit.SOURCE / "sshsig.js", 16 << 10).decode()),
                        ("MANIFEST_BASE64", b64encode(raw).decode()), ("NAMESPACE", transfer.NAMESPACE)):
        token = "__" + name + "__"
        verify._require(page.count(token) == 1, "수령 화면의 검증 입력을 확인하세요.")
        page = page.replace(token, value)
    for tag in ("style", "script"):
        text, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(text.encode()).digest()).decode()
        token = f"__{tag.upper()}_SHA256__"
        verify._require(page.count(token) == 1, "수령 화면의 실행 정책을 확인하세요.")
        page = page.replace(token, digest)
    verify._require(not re.search("__[A-Z0-9_]+__", page) and catalog.version(release) in page,
                    "검사 화면의 버전을 확인하세요.")
    return page.encode("utf-8")


def terminal(raw, release=52):
    catalog.selected(raw, catalog.update(release), release)
    entry = ("from base64 import b64decode\nfrom intake import main\n"
             f"raise SystemExit(main(b64decode('{b64encode(raw).decode()}')))\n")
    files = {"__main__.py": entry.encode("ascii"),
             "verifier.py": kit._read(kit.SOURCE / "verify.py", 32 << 10),
             "receive.py": kit._read(ROOT / "scripts/institution_receiving/receive.py", 32 << 10),
             "intake.py": render("intake.py", release)}
    for name, data in files.items():
        compile(data, name, "exec", dont_inherit=True)
    return kit.packages._archive(files)


def prepare(media, output, *, check=False, release=52):
    version = catalog.version(release)
    tool = TOOL.replace(intake.RELEASE, version)
    raw = manifest(release)
    verify._require(catalog.inventory(media, release) == raw, "검토한 일곱 파일과 배포 목록이 다릅니다.")
    update = catalog.source(media, catalog.update(release), release)
    servers = catalog.source(media, catalog.install("standard", "macos-arm64", release), release).parent
    files = {"delivery.json": raw, CLI: terminal(raw, release), "VERIFY.html": screen(raw, release),
             "README.md": render("README.md", release),
             NOTICES.replace(intake.RELEASE, version): notices.build(servers, update, release=release)}
    inputs = [servers, update.parent]
    if release in catalog.SERIES:
        inputs.extend(media / f"Autograde-Compact-R10.49.{number}" for number in (release-1, release))
    verify._require(not any(output.resolve().is_relative_to(p.resolve()) for p in inputs),
                    "검증 도구와 설치 자료를 별도 폴더에 보관하세요.")
    if release in catalog.SERIES:
        files[operator_name(release)] = operator_zip(release)
        files[REBUILD] = rebuild_tool(media, release)
    if release == 61:
        files[setup_name(release)] = replacement_zip(release)
    if check:
        pins = kit.write_bundle(output, files, tool, check=True)
    else:
        with transfer.destination(output, servers.absolute()) as temp:
            # The outer folder is published only after every output has been read back.
            target = temp / "kit"
            pins = kit.write_bundle(target, files, tool)
            kit.write_bundle(target, files, tool, check=True)
            for f in target.iterdir():
                f.rename(temp / f.name)
            target.rmdir()
    return dict(release=version, checked=check, artifacts=7, files=pins, signed=False,
                production_approved=False, redistribution_approved=False)


def stage(media, output, name, signature, public_key, fingerprint, *, release=52):
    raw = manifest() if release == 52 else manifest(release)
    row = catalog.selected(raw, name, release)
    header = transfer.authorize(raw, verify._read(signature), verify._read(public_key), fingerprint)
    source = catalog.source(media.absolute(), name, release)
    with transfer.destination(output, source.parent) as temp:
        for file, data in header.items():
            transfer._write(temp / file, data)
        dest = temp / "artifacts"
        dest.mkdir(mode=0o700)
        intake._artifact(source, row, dest / name)
        # Re-run the receiving institution's exact checks before publishing anything.
        proof = intake._inspect(raw, temp, fingerprint, row)
        verify._require(proof == sha256(header["delivery.json.sig"]).hexdigest(), "서명 원본과 다릅니다.")
    return dict(release=catalog.version(release), signature_verified=True, artifact=name,
                sha256=row["sha256"], manifest_sha256=catalog.manifest_pin(release), production_approved=False,
                redistribution_approved=False)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("prepare", "stage"):
        sub = commands.add_parser(action, allow_abbrev=False)
        sub.add_argument("--release", type=int, choices=catalog.RELEASES, action="append", help="기관 평가판 번호 (기본 52)")
        for option in ("media", "output"):
            sub.add_argument("--" + option, required=True, type=Path, action="append")
        if action == "prepare":
            sub.add_argument("--check", action="store_true")
        else:
            choice = sub.add_mutually_exclusive_group(required=True)
            choice.add_argument("--install", nargs=2, action="append", metavar=("EDITION", "TARGET"),
                                help="standard 또는 google, macos-arm64 / ubuntu-amd64 / ubuntu-arm64")
            choice.add_argument("--update", action="append_const", const=True, help="선택한 판으로 갱신")
            sub.add_argument("--signature", required=True, type=Path, action="append")
            sub.add_argument("--public-key", required=True, type=Path, action="append")
            sub.add_argument("--fingerprint", required=True, action="append")
    try:
        options = intake.parse_options(parser, parser.parse_args(argv))
        options["release"] = options["release"] or 52
        if "name" in options:
            options["name"] = options["name"].replace(intake.RELEASE, catalog.version(options["release"]))
        action = prepare if options.pop("command") == "prepare" else stage
        result = action(**options)
    except ValueError as exc:
        parser.exit(1, f"기관 수령 자료 준비 중단 · {exc}\n")
    except (OSError, RuntimeError):
        parser.exit(1, "기관 수령 자료 준비 중단 · 원본, 출력 폴더, 권한과 저장 공간을 확인하세요.\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
