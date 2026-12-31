"""Verify the Ubuntu companion and its actual Mac-compatible server updater without starting it."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

import check_connection_guide as browser
from scripts import build_connection_update as tool
from scripts.delivery_signature.verify import _regular
from scripts.portal_update import connection_release, ubuntu_connection_guide
from scripts.qa_files import _cli_path, _require


def check(media, output=None):
    original = media / browser.KIT
    _require(media.resolve(strict=True) == media and original.resolve(strict=True) == original,
             "실제 갱신 도구 경로를 확인하세요.")
    tool.build(original, check=True)
    for edition in browser.EDITION:
        path = media / browser.PORTAL / f"Autograde-Portal-{edition}.zip"
        with _regular(path) as (source, size):
            _require(0 < size < 34 << 20 and file_digest(source, "sha256").hexdigest() ==
                     connection_release.INSTALLERS[edition, 2], "교육용 설치판이 변경됐습니다.")
    guide = ROOT / "docs/guide" / ("ubuntu-update-" + browser.TARGET + ".html")
    if output is not None:
        _require(output.resolve() == output and not output.is_relative_to(media),
                 "배포 폴더 밖의 새 시험 경로를 선택하세요.")
        output.mkdir(mode=0o700)

    def ubuntu(pin, release):
        _require(pin == tool.PIN and release is connection_release, "판이 다릅니다.")
        return ubuntu_connection_guide.render()

    # Reuse all layout, keyboard, print, network and shell assertions against
    # the independent Ubuntu renderer. Do not mutate the Mac guide module.
    default = browser.connection_guide
    try:
        browser.connection_guide = SimpleNamespace(render=ubuntu)
        return dict(browser.check(guide, tool.PIN, output), guide="Ubuntu 24.04", started_server=False)
    finally:
        browser.connection_guide = default


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(args)), indent=2, sort_keys=True))
