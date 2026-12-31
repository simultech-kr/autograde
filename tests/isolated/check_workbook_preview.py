"""Exercise the presenter command and the last-tab exit of its temporary Mac course."""
from argparse import ArgumentParser, Namespace
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from playwright.sync_api import expect

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from score_workbook import preview


def check(output, *, catalog=False):
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run in Python 3.12 with assertions enabled")
    entry = "demo-python-quiz.command" if catalog else "demo-workbook.command"
    command = [SCRIPTS / entry, "--check", "--output", output]

    def rejected(reason, **options):
        result = subprocess.run(command, env=dict(os.environ, **options), capture_output=True, timeout=20, text=True)
        assert result.returncode == 1 and reason in result.stderr

    rejected("로컬 Docker", DOCKER_HOST="tcp://invalid.example")
    with preview.one_per_mac_user():
        rejected("이미 열려 있습니다")
    try:
        preview.prepare(output / "missing-edition", None, catalog=catalog)
    except preview.TrialError as exc:
        assert "무결성" in str(exc)
    else:
        raise AssertionError("Missing server accepted")

    wait = preview.wait_for_exit
    closed = []

    def interact(browser, context):
        page, = context.pages
        form = page.locator("[data-term-import]")
        if catalog:
            expect(form.locator("[data-catalog-panel]")).to_be_visible()
            expect(form.locator("[data-term-summary]")).to_be_hidden()
            expect(form.locator("[name=file]")).to_be_disabled()
            for key, value in (("count", "85"), ("streak", "70"), ("best", "3")):
                form.locator(f"[data-value={key}]").select_option(value)
            expect(form.locator("[name=catalog]")).to_have_value("count-85,streak-70,best-3")
            form.locator("[data-term-preview]").click()
            expect(form.locator("[data-term-count]")).to_contain_text("합계 300점")
        expect(form.locator("[name=confirmed]")).not_to_be_checked()
        form.locator('[data-term-item="2"]').uncheck()
        expect(form.locator("[data-term-count]")).to_contain_text("합계 200점")
        form.locator("[name=confirmed]").check()
        form.locator("[type=submit]").click()
        expect(page.locator('[data-transfer-receipt] a[href*="/drafts/"]')).to_have_count(2)
        if catalog:
            receipt = page.locator("[data-transfer-receipt]")
            expect(receipt).to_contain_text("85점 이상")
            expect(receipt).to_contain_text("70점 이상 최장 연속 통과")
        page.close()
        wait(browser, context)
        assert not context.pages
        closed.append(True)

    with preview.one_per_mac_user(), patch.object(preview, "wait_for_exit", interact):
        preview.run(Namespace(output=output, check=False, check_window=False, catalog=catalog))
    assert closed == [True]
    # A second launch sees an empty course, even if the first saved drafts.
    subprocess.run(command, check=True, timeout=50)
    return dict(entry=entry, rejected=["remote_docker", "second_instance", "missing_kit"], saved_private_drafts=2,
                last_tab_closed=True, temporary_class_removed=True, next_start_empty=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", action="store_true")
    parser.add_argument("--output", type=Path, default=SCRIPTS.parents[1] / "output")
    args = parser.parse_args()
    print(json.dumps(check(args.output.absolute(), catalog=args.catalog)))
