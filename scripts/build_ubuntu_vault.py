"""Build the independent Ubuntu backup timer against one reviewed recovery archive."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_ubuntu_emergency as kit
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

NAME = f"Autograde-Vault-{kit.BOARD}.pyz"
BOARD = kit.BOARD
PAGE = f"Autograde-Ubuntu-Vault-{BOARD}.html"
BUNDLE = f"Autograde-Ubuntu-Continuity-{BOARD}"
BASE = "d497b4150a886b995b299e466474a4d0faba66350668f1af64e708c4de74c6ab"
ERROR = "지정한 기관 검토판의 복구 도구 및 정기 백업 도구 원본을 확인하세요."


def build():
    recovery = kit.build()
    _require(sha256(recovery).hexdigest() == BASE, ERROR)
    with ZipFile(BytesIO(recovery)) as archive:
        files = {k: archive.read(k) for k in archive.namelist()}
    files["emergency.py"] = files.pop("__main__.py")
    # Only this source-side timer requires a stopped but persistently enabled
    # portal. The recovery and transfer utilities keep their disabled-only rule.
    old = b'{("loaded", "disabled"), ("not-found", "")}'
    original = files["transfer_check.py"]
    _require(original.count(old) == 1 and b'fields.get("ActiveState") == "inactive"' in original
             and b'fields.get("MainPID") == "0"' in original, ERROR)
    files["transfer_check.py"] = original.replace(old, b'{("loaded", "enabled")}')
    for module in ("vault", "vault_storage", "vault_units", "vault_journal"):
        files["__main__.py" if module == "vault" else module + ".py"] = _read(kit.FOLDER / (module + ".py"), 65536)
    _require(NAME.encode() in files["vault_units.py"] and
             sha256(files["portal_boot.py"]).hexdigest().encode() in files["vault_units.py"], ERROR)
    for name, contents in files.items():
        compile(contents, name, "exec", dont_inherit=True)
    return kit.kit.review.first._archive(files)


def render():
    page = _read(kit.FOLDER / "ubuntu_vault.html", 131072).decode()
    _require("@@RELEASE@@" in page, ERROR)
    page = page.replace("@@RELEASE@@", BOARD)
    for tag in ("script", "style"):
        start, stop, slot = f"<{tag}>", f"</{tag}>", f"@@{tag.upper()}@@"
        _require(page.count(start) == page.count(stop) == page.count(slot) == 1, ERROR)
        raw = page.split(start)[1].split(stop)[0].encode()
        page = page.replace(slot, b64encode(sha256(raw).digest()).decode())
    _require("@@" not in page, ERROR)
    return page.encode()


def guide():
    from scripts.portal_installer import emergency_manual as html
    source = _read(ROOT / "docs/operations/ubuntu-vault.md", 65536).decode()
    source = source.replace("](ubuntu-emergency-recovery.md)", "](RECOVERY.html)")
    source = source.replace("[정기 백업 검증](../testing/ubuntu-vault.md)에서 모의 수업의 시험 범위를 확인할 수 있습니다.",
                            "교내 저장소와 장비를 사용한 기관의 별도 검증이 필요합니다.")
    _require("](../" not in source and "](http" not in source, ERROR)
    lines = source.splitlines()
    headings = [(level, title, link, fragment.replace("recovery", "schedule"))
                for level, title, link, fragment in html._headings("README.md", lines)]
    targets = {"RECOVERY.html": "RECOVERY.html"}
    menu = "".join(f'<a href="#{fragment}">{html._inline(title, targets)}</a>'
                   for level, title, _, fragment in headings if level == 2)
    body = "\n".join(html._body(lines, headings, targets))
    css = html._STYLE
    pin = b64encode(sha256(css.encode()).digest()).decode()
    page = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<title>수업 서버 정기 백업 안내 · {BOARD}</title><style>{css}</style></head>
<body id="home"><header><div class="bar"><b>Autograde</b>
<span>Ubuntu 24.04 · 기관 검토판 {BOARD}</span><a href="RECOVERY.html">비상 복구 안내</a></div></header>
<main><div class="intro"><h1>{html._inline(headings[0][1], targets)}</h1>
<a id="open-checklist" href="START.html">백업 상태 확인</a></div>
<article class="layout"><nav class="toc" aria-label="정기 백업 목차"><b>운영 순서</b>{menu}
<a href="START.html">점검 화면으로 돌아가기</a></nav>
<div class="content">{body}<a class="back" href="#home">처음으로 ↑</a></div></article></main>
<footer>명령을 실행하기 전 기관의 점검 시간과 승인 절차를 확인하세요.</footer></body></html>"""
    return {"GUIDE.html": page.encode(), "SCHEDULE.md": source.encode()}


def package(media):
    previous = kit.package(media)
    _require(_read(media / (kit.BUNDLE + ".zip"), len(previous)) == previous and
             sha256(previous).hexdigest() == "94fdcaa2c2fed8b5f7f09b0c13ab3dea0cea078a846c29bd645275ac37b92a28", ERROR)
    with ZipFile(BytesIO(previous)) as archive:
        files = {key.removeprefix(kit.BUNDLE + "/"): archive.read(key) for key in archive.namelist()}
    del files["SHA256SUMS"]
    files["RECOVERY.html"] = files.pop("START.html")
    files.update(guide())
    files[NAME], files["START.html"] = build(), render()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                    for name, data in sorted(files.items())).encode()
    return kit.kit.review.first._archive(files, BUNDLE + "/")


def publish(media, target, verify=False):
    _require(media.resolve(strict=True) == media and target.parent.resolve(strict=True) == target.parent
             and target.name in (NAME, PAGE, BUNDLE + ".zip") and
             sha256(_read(media / kit.NAME, 1 << 20)).hexdigest() == BASE, ERROR)
    data = build() if target.name == NAME else render() if target.name == PAGE else package(media)
    if not verify:
        _require(not os.path.lexists(target), ERROR)
        _write(target, data)
    _require(_read(target, len(data)) == data, ERROR)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=_cli_path)
    group.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    os.umask(0o077)
    target = args.output or args.verify
    print(publish(args.media, target, args.verify is not None), target.name)
