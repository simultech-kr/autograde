"""Rehearse .61 → .62 → .61 with a lost browser response and actual installed services.

Use an isolated Apple Silicon Mac, an approved local Docker image and synthetic data.
No installed instance, classroom passwords or publicly reachable endpoints are inputs.
"""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_ide_release as ide
from receipt_installed_files import inspect_receipt_files as _changed_files
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path


def trial(media, update_path, work, edition, *, with_ide_data=False):
    from scripts.build_operations_update import PORTAL_62
    from scripts.portal_update import receipt_release as current
    from receipt_installed_browser import submit_via_browser

    assert PORTAL_62.release is current and current.previous is ide.current
    assert (PORTAL_62.start, PORTAL_62.end) == (61, 62)
    assert update_path.name == current.UPDATE
    panel = {}

    def inspect_admin(owner, status):
        assert not panel
        raw = owner.request("/instructor/operations")
        assert "웹 답안 요청 · 서버 시작 후 누적".encode() in raw
        # Before browser resubmission, this instance has seen no queued answer.
        assert "submission_requests" not in status["overview"]
        assert b"<div data-ops-submissions hidden>" in raw
        panel.update(admin_visible=True, empty_counters_hidden=True)

    result = ide.trial(media, update_path, work, edition, with_ide_data=with_ide_data,
                       update=PORTAL_62, observe_start=_changed_files, observe_admin=inspect_admin,
                       submit_via_browser=submit_via_browser)
    assert panel and result["web_receipt"]
    assert all(s["checkpoint_history_compared"] and s["extension_history_compared"]
               for s in result["restore_readers"])
    return dict(result, submission_diagnostics=panel)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--update-media", type=_cli_path, help="Alternate parent of the .62 update folder")
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--with-ide-data", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "darwin"
            and os.getuid() == os.geteuid() != 0):
        parser.error("일반 계정의 Apple Silicon Mac에서 python3.12 -IB로 실행하세요.")
    from scripts.portal_update import receipt_release as current
    updates = args.update_media or args.media
    bundle = updates / Path(current.UPDATE).stem / current.UPDATE
    if (not args.media.is_dir() or args.media.resolve() != args.media or not bundle.is_file()
            or bundle.resolve() != bundle or args.output.is_relative_to(bundle.parent)):
        parser.error("이전 설치 원본, 새 갱신 ZIP과 별도 출력 경로를 확인하세요.")
    with qa_run.attempt(args.output, args.media) as (work, report):
        result = trial(args.media, bundle, work, args.edition, with_ide_data=args.with_ide_data)
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(release=current.VERSION, passed=True, production_approved=False,
                      result=result, temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
