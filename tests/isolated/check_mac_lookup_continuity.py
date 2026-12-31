"""Rehearse .62 → .63 → fresh .63 with a detached final backup on Apple Silicon.

Use a new short --output and only the issued --media and unpacked --replacement
helper. The original is compared at seal, then inaccessible during copy checks,
rehearsal and restore. This loopback trial uses synthetic accounts on one Mac.
"""
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_lookup_recovery as replacement
from check_mac_receipt_continuity import Detached, proxy_ports
from scripts import build_lookup_continuity as build


def trial(media, work, edition, helper):
    adapter = Detached(build.tools(media), lookup=True)
    with patch.object(replacement.mac.field.account.install, "_ports", proxy_ports):
        result = replacement.trial(media, work, edition, helper, detached=adapter)
    assert result["reference_data_compared"] is result["restore_history_verified"] is False
    assert result["detached"] == adapter.receipt() and result["previous_backup_rejected"]
    report = result["detached"]
    assert report["tool_sha256"] == build.PINS[build.TOOL]
    assert report["copy_checker_sha256"] == build.PINS[build.COPY]
    assert report["stopped_source_compared_at_seal"] and report["original_unreadable_during_recovery"]
    assert report["copied_archive_restored"] and report["proof_and_closure_hashes_checked"]
    assert report["latest_data_compared"] is False and report["access_review_required"]
    assert result["ide_files_verified_after_reopening"] and result["student_pdf_and_download_history"]
    assert result["admin_grant_verified"] and result["content_commit_preserved"]
    assert result["google_local_check"] is (edition == "google")
    assert result["receipt_lookup"]["restored_original_id_preserved"]
    return result


if __name__ == "__main__":
    replacement.main(exercise=trial, description=__doc__)
