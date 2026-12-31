"""Mac-only .62 → .63 → .62 rehearsal on disposable loopback services.

Rebuild .62 from the independently pinned originals. Submit through the installed
IDE API before and after the update. No existing installation, student account,
external identity provider, or saved credential is an input.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_ide_release as ide
import check_operations_release as operations
import recovered_python_class as recovery
import test_python_institution_install as installation
from receipt_installed_files import inspect_receipt_files
from scripts.maintenance import qa_run
from scripts.portal_update import receipt_install as previous
from scripts.qa_files import _cli_path, _read


def _inputs(media, work, number, edition, target):
    from scripts.build_classroom62 import server_files

    assert number == 62 and target == "macos-arm64" and edition in ("standard", "google")
    name = f"Autograde-Compact-{edition}-{target}.zip"
    sums = _read(ROOT / "docs/testing/assets/compact62/SHA256SUMS", 4096)
    assert sha256(sums).hexdigest() == previous.SUMS_PIN
    compact = server_files(media, target, edition)[name]
    assert f"{sha256(compact).hexdigest()}  {name}" in sums.decode("ascii").splitlines()
    kits = work / f"Autograde-Compact-{previous.VERSION}"
    kits.mkdir(mode=0o700)
    (kits / "SHA256SUMS").write_bytes(sums)
    (kits / name).write_bytes(compact)


def _installed(root, number):
    # Existing .62 web recovery must still be available on both versions.
    evidence = inspect_receipt_files(root, 62)
    markers = {"platform_http.py": b'"submission-receipt"', "platform_portal.py": b'"lookup_bundle_receipt"',
               "platform_state.py": b"def lookup_owned_bundle_receipt(", "platform_service.py": b"def lookup_bundle_receipt("}
    for module, marker in markers.items():
        installed = (root / ".venv/lib/python3.12/site-packages/autograde" / module).read_bytes()
        assert installed == (root / "source/src/autograde" / module).read_bytes()
        assert (marker in installed) == (number == 63)
    return dict(evidence, lookup_enabled=number == 63, lookup_modules_checked=len(markers))


def _lookup(client, assignment, key, *, record=None, latest=None, unsupported=False):
    origin = operations.accounts._origin(client.server)
    assert client.authorization.startswith("Bearer ")
    conn = HTTPSConnection(origin.hostname, origin.port, timeout=20, context=client.server.demo_tls_context)
    try:
        conn.request("GET", f"/v1/assignments/{assignment}/submission-receipt",
                     headers={"Authorization": client.authorization, "Idempotency-Key": key})
        response = conn.getresponse()
        assert response.status == (404 if unsupported else 200)
        value = json.loads(response.read(64 << 10))
    finally:
        conn.close()
    if unsupported:
        assert value["error"]["code"] == "not_found"
        return
    assert value["lookup"] == "bundle-receipt-v1"
    assert value["key_sha256"] == sha256(key.encode("ascii")).hexdigest()
    assert value["latest_submission_id"] == latest
    if record is None:
        assert value["submission"] is None
        return
    row = value["submission"]
    assert row["submission_id"] == record[0] and row["source_sha256"] == record[2]
    assert row["assignment_id"] == assignment and row["state"] == "published"
    assert row["source_size_bytes"] > 0 and row["received_at"] and "score" not in row


def trial(media, update_path, work, edition, *, with_ide_data=False):
    from scripts.build_operations_update import PORTAL_63
    from scripts.portal_update import lookup_release as current

    assert PORTAL_63.release is current and (PORTAL_63.start, PORTAL_63.end) == (62, 63)
    assert update_path.name == current.UPDATE
    progress, history = installation._submit_with_progress, recovery._check_history
    keys = [secrets.token_hex(16) for _ in range(3)]
    uploaded, checked = [], []

    def keyed(client, assignment, index):
        # Change only the synthetic client's choice of upload key. Preserve the
        # ordinary HTTPS submission, polling, grade checks, and original backups.
        request = client.request

        def send(path, **kwargs):
            if path != f"/v1/assignments/{assignment}/submissions":
                return request(path, **kwargs)
            assert "archive" in kwargs and "idempotency_key" not in kwargs and len(uploaded) == index
            reply = request(path, idempotency_key=keys[index], **kwargs)
            assert reply["replayed"] is False
            uploaded.append(reply["submission"]["submission_id"])
            return reply
        return send

    def before(submit, client, assignment, *args, **kwargs):
        if kwargs.get("web"):
            return progress(submit, client, assignment, *args, **kwargs)
        with patch.object(client, "request", keyed(client, assignment, 0)):
            sid, result = progress(submit, client, assignment, *args, **kwargs)
        assert uploaded == [sid] and result["score"] == 100
        _lookup(client, assignment, keys[0], unsupported=True)
        return sid, result

    def observe(client, assignment, records):
        history(client, assignment, records)
        latest = records[0][0]
        if not checked:
            assert [r[1] for r in records] == [100, 60] and uploaded == [latest]
            _lookup(client, assignment, keys[0], record=records[0], latest=latest)
            hooks.enter_context(patch.object(client, "request", keyed(client, assignment, 1)))
        elif len(checked) == 1:
            assert records[1:] == checked[0] and records[0][1] == 60
            assert uploaded == [records[1][0], latest]
            _lookup(client, assignment, keys[1], record=records[0], latest=latest)
            _lookup(client, assignment, keys[0], record=records[1], latest=latest)
            _lookup(client, assignment, keys[2])
            history(client, assignment, records)
        else:
            assert len(checked) == 2 and records == checked[1]
            _lookup(client, assignment, keys[1], unsupported=True)
        checked.append(list(records))

    with ExitStack() as hooks:
        hooks.enter_context(patch.object(ide.field.account, "inputs", _inputs))
        hooks.enter_context(patch.object(installation, "_submit_with_progress", before))
        hooks.enter_context(patch.object(recovery, "_check_history", observe))
        result = ide.trial(media, update_path, work, edition, with_ide_data=with_ide_data,
                           update=PORTAL_63, observe_start=_installed)
    assert len(checked) == 3 and len(uploaded) == 2
    assert [row["lookup_enabled"] for row in result["installed_starts"]] == [False, False, True, False]
    assert all(row["checkpoint_history_compared"] and row["extension_history_compared"]
               for row in result["restore_readers"])
    return dict(result, receipt_lookup=dict(confirmed=3, distinct_ide_uploads=2, missing_key_empty=True,
                unsupported_before_and_after=True, older_and_latest_distinguished=True,
                history_unchanged=True, rollback_original_ids_preserved=True))


def _check_socket_path(work, parser):
    size = len(os.fsencode(work / "trial/server/run/control.sock"))
    if size > 100:
        parser.error(f"제어 소켓 경로가 {size}바이트로 설치 한도 100바이트를 넘습니다. "
                     "--output /private/tmp/ag63-mac1 처럼 짧은 새 경로를 지정하세요.")


def _check_executables(parser):
    # Match deploy._probe_prerequisites before the large offline cache is staged.
    required = ("node", "npm", "git", "docker", "nginx")
    missing = [name for name in required if shutil.which(name) is None]
    if missing:
        parser.error(f"PATH에서 {', '.join(missing)} 실행 파일을 찾을 수 없습니다. "
                     "설치를 확인하고 해당 도구의 폴더를 PATH에 추가한 뒤 다시 실행하세요.")


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--update-media", type=_cli_path, help="Alternate parent of the .63 update folder")
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True,
                        help="짧은 새 출력 경로를 지정하세요. 예시 /private/tmp/ag63-mac1")
    parser.add_argument("--with-ide-data", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "darwin"
            and os.getuid() == os.geteuid() != 0):
        parser.error("일반 계정의 Apple Silicon Mac에서 python3.12 -IB로 실행하세요.")
    from scripts.portal_update import lookup_release as current
    updates = args.update_media or args.media
    bundle = updates / Path(current.UPDATE).stem / current.UPDATE
    if (not args.media.is_dir() or args.media.resolve() != args.media or not bundle.is_file()
            or bundle.resolve() != bundle or args.output.is_relative_to(bundle.parent)):
        parser.error("이전 설치 원본, 새 갱신 ZIP과 별도 출력 경로를 확인하세요.")
    # Python 3.12 mkdtemp appends eight ASCII characters. Also check the actual
    # directory before reconstructing the base kit or unpacking dependencies.
    _check_socket_path(args.output / "work-00000000", parser)
    _check_executables(parser)
    with qa_run.attempt(args.output, args.media) as (work, report):
        _check_socket_path(work, parser)
        result = trial(args.media, bundle, work, args.edition, with_ide_data=args.with_ide_data)
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        report.update(release=current.VERSION, passed=True, production_approved=False,
                      result=result, temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
