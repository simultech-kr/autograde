"""Build the separate operator command and offline guide for the .51 server."""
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

from scripts import build_cohort_receiving as bundle, build_server_setup
from scripts.build_compact_portal import SUPPORTED_RELEASES, archive, select_release, bind_literal
from scripts.portal_setup import driver
from scripts.build_web_maintenance import replace_once

SETUP_PIN = "bfddaf1cf48656dddb4622051632d7e401b3177caad039b74cd4c33b9166259f"
TOOL = "Autograde-Operate.pyz"
ZIP = "Autograde-Server-Operations-" + driver.VERSION + ".zip"


def _reader_61(module, source):
    """Bind the additional offline checks without changing the .51–.60 archives."""
    if module == "ide_recovery":
        return source
    if module == "diagnose":
        return replace_once(source, '"교수자 로그인"', '"교수자 로그인 준비"')
    if module == "operate_cli":
        return replace_once(source, '        elif reply["ok"]:', '''        elif reply["ok"]:
            operations.ide_recovery.display(reply)''')
    source = replace_once(source, 'class Problem(ValueError):', '''from scripts.portal_setup import ide_recovery
HINTS.update(ide_recovery.HINTS)


class Problem(ValueError):''')
    source = replace_once(source, '    if process.returncode and not (command == "check"', '''    if command == "rehearse" and process.returncode == 1:
        failure = _object(process.stdout)
        code = failure.get("error")
        if failure.get("ok") is False and isinstance(code, str) and code in ide_recovery.HINTS:
            raise ide_recovery.Incomplete(code)
    if process.returncode and not (command == "check"''')
    return replace_once(source, '        return recover(root, release, request, execute)', '''        try:
            return ide_recovery.recover(recover, root, release, request, execute)
        except ide_recovery.Incomplete as error:
            raise Problem(error.args[0]) from None''')


def tool(release_number=51):
    if release_number == 63:
        from scripts.portal_update import lookup_install as release
    elif release_number == 62:
        from scripts.portal_update import receipt_install as release
    else:
        release = select_release(release_number)
    original = build_server_setup.tool(release_number)
    if sha256(original).hexdigest() != (SETUP_PIN if release_number == 51 else release.SETUP_PIN):
        raise ValueError("점검에 사용하는 설치 도구 원본이 다릅니다.")
    with ZipFile(BytesIO(original)) as kit:
        files = {name: kit.read(name) for name in kit.namelist() if name != "__main__.py"}
    modules = ("diagnose", "operations", "operate_cli")
    if release_number in (61, 62, 63):
        modules += ("ide_recovery",)
    for module in modules:
        filename = "scripts/portal_setup/" + module + ".py"
        data = bundle._read(ROOT / filename, 64 << 10)
        if release_number != 51:
            data = data.replace(driver.VERSION.encode(), release.VERSION.encode())
            if module == "operations":
                from scripts.portal_setup.operations import MANIFESTS
                for edition, old in MANIFESTS.items():
                    data = bind_literal(data, old, release.MANIFESTS[edition])
        if release_number in (61, 62, 63):
            data = _reader_61(module, data.decode()).encode()
        compile(data, filename, "exec")
        files["__main__.py" if module == "operate_cli" else filename] = data
    return archive(files)


def build(output, *, check=False, release_number=51):
    from scripts.portal_setup import operator_page
    version = select_release(release_number).VERSION
    files = {TOOL: tool(release_number), "OPERATE.html": operator_page.render(version),
             "README.md": build_server_setup.bundled_guide("OPERATE.md", "OPERATE.html", version)}
    name = ZIP.replace(driver.VERSION, version)
    return dict(release=version, checked=check, production_approved=False, signed=False,
                sha256=bundle.write_bundle(output, files, name, check=check))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--release", dest="release_number", type=int, choices=SUPPORTED_RELEASES, default=51)
    os.umask(0o077)
    try:
        print(json.dumps(build(**vars(cli.parse_args())), ensure_ascii=False, sort_keys=True, indent=2))
    except (OSError, ValueError):
        cli.exit(1, "설치 도구 원본과 출력 폴더 및 파일을 확인하세요.\n")
