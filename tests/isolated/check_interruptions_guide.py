"""Verify the direct update guide offline with mock server and update commands."""
from argparse import ArgumentParser
from html import unescape
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

from check_classwork_guide import EDITIONS, PAGES, browser_check
from scripts.portal_update import interruptions_release as release
from scripts.qa_files import _cli_path, _read


def instructions(path, edition, pin):
    text = _read(path, 131072).decode()
    assert "7e38d1d20d87" not in text and "3405e7cc80d5" not in text
    old, new = (release.COMMITS[i][:12] for i in (1, 2))
    assert [old, new] == re.findall(r"<b>([a-f0-9]{12})</b>", text)
    assert "중간 검토판" in text and "스키마 28" in text and "같은 판" in text
    assert "수업별 채점 중단 확인" in text and "이 접수로 채점 복구" in text
    assert "집계 미확인" in text and "재시작을 보류" in text
    assert text.index("check_grading.pyz") < text.index('id="apply"') < text.index("grading_at_switch")
    assert text.index("grading_at_switch") < text.index("classroom_server start") < text.index('id="grading"')
    for key in ("interrupted", "waiting", "running", "other_failures"):
        assert f"<code>{key}</code>" in text
    blocks = [unescape(x) for x in re.findall("<pre><code>(.*?)</code></pre>", text, re.S)]
    assert len(blocks) == 12
    setup = blocks[EDITIONS.index(edition)]
    assert release.INSTALLERS[edition, 2] in setup and pin in setup
    assert f"Autograde-Portal-{edition}.zip" in setup
    assert "shasum -a 256" in setup if path.name == "Mac.html" else "sha256sum" in setup
    for block in blocks:
        subprocess.run(["/bin/bash", "-n", "-c", block], timeout=5, check=True)
    return setup, blocks[2:]


def commands(path, media, edition, builder):
    setup, actions = instructions(path, edition, builder.PIN)
    env, plan, stop, backup, drill, upgrade, start, undo, rollback, recover = actions
    assert plan == "classroom_update upgrade-plan" and undo == "classroom_update rollback-plan"
    assert recover == "classroom_update recover-upgrade"
    assert stop == "classroom_server stop && classroom_server status"
    assert start == "classroom_server start && classroom_server status && classroom_server check"
    assert 'classroom_server backup --destination "$vault"' in backup
    with TemporaryDirectory(prefix="maintenance guide ") as temp:
        home = Path(temp)
        root = home / "autograde-server"
        cache = home / "autograde-cache"
        for d in (cache / "wheels", cache / "npm/_cacache", root / ".venv/bin"):
            d.mkdir(parents=True)
        for f in ("installation.json", "deployment.json"):
            (root / f).write_bytes(b"{}")
        label = release.COMMITS[2][:12]
        relative = f"Autograde-Portal-Review-{label}/candidate/portal/Autograde-Portal-{edition}.zip"
        installer = home / "Autograde" / relative
        installer.parent.mkdir(parents=True)
        installer.symlink_to(media / relative)
        (home / "Autograde" / builder.FOLDER).symlink_to(path.parent)

        # No Python process in this fixture can start a portal, change a DB or install a package.
        mock = root / ".venv/bin/python"
        mock.write_text('#!/bin/bash\n[[ "$4" == rehearse-restore && "$5" == "$HOME/new archive" '
                        '&& "$7" == good && "$9" == "$HOME/autograde-server/data" ]]\n')
        mock.chmod(0o700)
        inputs = str(home / "new archive") + "\ngood\n"

        def shell(script, *, ok=True, data=inputs):
            fake = ('python3.12() {\n'
                    '  if [[ "$2" == "-c" ]]; then echo file:///stub; return; fi\n'
                    '  [[ "$1" == -ISB && "$2" == "$tool" && "$3" == --root && "$4" == "$root" && '
                    '"$5" == --installer && "$6" == "$zip" ]] || return 1\n'
                    '  shift 6; echo "call $*"\n}\n')
            proc = subprocess.run(["/bin/bash", "-c", "set -e\n" + fake + setup + "\n" + env + "\n" + script],
                                  env={"HOME": temp, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"},
                                  input=data, text=True, capture_output=True, timeout=10)
            assert (proc.returncode == 0) == ok
            return proc.stdout

        assert "지문 확인 완료" in shell("check_files")
        for action in (plan, undo, recover):
            assert "call " + action.split()[-1] in shell(action)
        for name, block in (("upgrade", upgrade), ("rollback", rollback)):
            result = shell(drill + "\n" + block + "\n" + block, ok=False)
            assert result.count("call ") == 1
            assert f"call {name} --backup {home}/new archive --backup-sha256 good" in result
            for change in ("", "digest=changed", "zip=changed", "root=changed", "archive=changed"):
                output = shell(drill + "\n" + change + "\n" + block, ok=False,
                               data=inputs if change else inputs.replace("good", "bad"))
                assert "call " not in output
        installer.unlink()
        installer.write_bytes(b"different installer")
        assert "call " not in shell(plan, ok=False)
    return len(actions) + len(EDITIONS)


if __name__ == "__main__":
    from scripts import build_interruptions_update as kit
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--folder", required=True, type=_cli_path)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--screens", type=_cli_path)
    cli.add_argument("--browser", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode) or (args.screens and not args.browser):
        cli.error("Use -IB with assertions. Screenshots require --browser.")
    pin, name = kit.pack(args.folder, check=True)
    proof = dict(maintenance=name, maintenance_sha256=pin, updater_sha256=kit.PIN)
    proof["bash"] = {page + "/" + ed: commands(args.folder/page, args.media, ed, kit)
                     for page, ed in product(PAGES, EDITIONS)}
    if args.browser:
        proof["browser"] = browser_check(args.folder, args.screens)
    assert kit.pack(args.folder, check=True) == (pin, name)
    print(json.dumps(proof, sort_keys=True))
