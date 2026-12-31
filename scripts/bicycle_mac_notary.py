"""Verify, notarize and staple a signed, pinned Autograde Python application ZIP.

Only submit --submit-to-apple transmits the candidate. Keep the signed ZIP
and its .notary.json receipt together. Supply the independently recorded
SHA-256 of the stapled ZIP when checking it on another Mac with verify-final.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import mac_trial_notary as notary
from scripts.delivery_signature.verify import _regular
from scripts.verify_bicycle_delivery import APP, files_under, fingerprint

TICKET = "Contents/CodeResources"
MAX_ARCHIVE = 320 << 20


def _unpack(archive, destination, team, *, stapled):
    # The same bounded parser and pinned app policy protect every command.
    from scripts.bicycle_mac_sign import extract_candidate, verify_signed

    destination.mkdir(mode=0o700)
    app = extract_candidate(archive, destination, stapled=stapled)
    if app != destination / APP or set(destination.iterdir()) != {app}:
        raise ValueError("압축을 푼 앱 구성을 확인하세요.")
    return app, verify_signed(app, team, stapled=stapled)


def _inventory(app):
    return {name: (fingerprint(app / name), (app / name).stat().st_mode & 0o111)
            for name in files_under(app)}


def _assess(app):
    # Both commands are checked by exit status, independent of UI language.
    notary.run("공증 티켓 검증", notary.XCRUN, "stapler", "validate", app)
    notary.run("Gatekeeper 검증", "/usr/sbin/spctl", "--assess", "--type", "execute",
               "--ignore-cache", "--no-cache", app)


def _receipt(path, args):
    """Accept precisely the three fields written by notary.save, without aliases."""
    message = "공증 제출 기록과 ZIP 검증값 및 Team ID를 확인하세요."
    with _regular(path) as (stream, size):
        if not 0 < size <= 1024:
            raise ValueError(message)
        try:
            pairs = json.loads(stream.read(size), object_pairs_hook=tuple)
            if not isinstance(pairs, tuple) or len(pairs) != 3:
                raise ValueError
        except (ValueError, RecursionError):
            raise ValueError(message) from None
    data = dict(pairs)
    if (data.get("team_id") != args.team_id or data.get("sha256") != args.sha256
            or "submission_id" not in data):
        raise ValueError(message)
    return notary.job_id(data["submission_id"]) if data["submission_id"] is not None else None


def _finalize(app, args, output, receipt, job):
    from scripts.bicycle_mac_sign import verify_signed

    team = args.team_id
    before = _inventory(app)
    if TICKET in before:
        raise ValueError("티켓 첨부 전의 서명된 ZIP을 사용하세요.")
    notary.run("공증 티켓 첨부", notary.XCRUN, "stapler", "staple", app)
    verify_signed(app, team, stapled=True)
    stapled = _inventory(app)
    if TICKET not in stapled or stapled != {**before, TICKET: stapled[TICKET]}:
        raise ValueError("공증 티켓 외의 앱 내용이나 실행 권한이 변경됐습니다.")
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        archive = stage / "stapled.zip"
        notary.run("최종 압축", "/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
        pin = fingerprint(archive)
        installed, _ = _unpack(archive, stage / "unpacked", team, stapled=True)
        if _inventory(installed) != stapled:
            raise ValueError("최종 ZIP의 내용이나 실행 권한이 다릅니다.")
        _assess(installed)
        if fingerprint(archive) != pin or _receipt(receipt, args) != job:
            raise ValueError("검사 중에 최종 ZIP 또는 제출 기록이 변경됐습니다.")
        os.link(archive, output)  # same volume, exclusive even if a destination appeared meanwhile
        return pin


def _candidate(source, stage, expected):
    copy = stage / source.name
    with _regular(source) as (reader, size):
        if source.suffix != ".zip" or not 0 < size <= MAX_ARCHIVE:
            raise ValueError("Developer ID로 서명한 앱 ZIP을 지정하세요.")
        with copy.open("xb") as writer:
            shutil.copyfileobj(reader, writer, length=1 << 20)
    if fingerprint(copy) != expected:
        raise ValueError("별도로 기록한 ZIP의 SHA-256이 일치하지 않습니다.")
    return copy


def _path(path):
    # Resolve only the parent so the final component must still pass lstat.
    return path.parent.resolve(strict=True) / path.name


def process(args):
    if not re.fullmatch("[A-Z0-9]{10}", args.team_id) or not re.fullmatch("[a-f0-9]{64}", args.sha256):
        raise ValueError("Team ID 10자리와 별도로 확인한 SHA-256 64자리가 필요합니다.")
    if args.action in ("submit", "status", "finalize"):
        name = args.keychain_profile
        if not name.isprintable() or not name.strip() or name.startswith("-"):
            raise ValueError("키체인에 저장된 공증 프로필 이름이 필요합니다.")
    if args.action == "finalize":
        output = _path(args.output)
        if output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
            raise ValueError("기존 폴더 안에 새로운 공증 완료 ZIP 경로를 지정하세요.")

    source = _path(args.archive)
    receipt = notary.receipt_path(source)
    final = args.action == "verify-final"
    with TemporaryDirectory() as tmp:
        stage = Path(tmp).resolve()
        archive = _candidate(source, stage, args.sha256)
        app, signature = _unpack(archive, stage / "signed", args.team_id, stapled=final)
        result = dict(sha256=args.sha256, team_id=args.team_id, production_approved=False)
        if args.action in ("verify", "verify-final"):
            if final:
                _assess(app)
            return dict(result, status="VerifiedFinal" if final else "Verified", signature=signature,
                        ticket_validated=final, gatekeeper_assessed=final, submitted=False)
        if args.action == "submit":
            # Reserve the receipt before calling notarytool. If the request is
            # interrupted, status --submission-id can recover the accepted ID.
            return {**result, **notary.submit(args, archive, receipt)}
        # Validate the ID, team, archive pin and Apple's approval log every time.
        # An earlier status report is never sufficient to publish a new ZIP.
        saved = _receipt(receipt, args) if os.path.lexists(receipt) else None
        result.update(notary.check(args, receipt))
        job = result["submission_id"]
        if ((saved and job != saved)
                or (result["status"] == "Accepted" and _receipt(receipt, args) != job)):
            raise ValueError("공증 확인 중 제출 기록이 변경됐습니다.")
        if args.action == "finalize":
            if result["status"] != "Accepted":
                raise ValueError("Apple 승인 전에는 최종 ZIP을 만들 수 없습니다.")
            result.update(submitted_sha256=args.sha256, sha256=_finalize(app, args, output, receipt, job),
                          ticket_validated=True, gatekeeper_assessed=True)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("verify", "submit", "status", "finalize", "verify-final"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--archive", type=Path, required=True)
        command.add_argument("--sha256", type=str.lower, required=True)
        command.add_argument("--team-id", required=True)
        if name in ("verify", "verify-final"):
            continue
        command.add_argument("--keychain-profile", required=True)
        if name == "submit":
            command.add_argument("--submit-to-apple", action="store_true", required=True)
        elif name == "finalize":
            command.add_argument("--output", type=Path, required=True)
        else:
            command.add_argument("--submission-id", help="중단된 제출의 ID를 확인할 때만 지정하세요.")
    parser.set_defaults(submission_id=None)
    try:
        result = process(parser.parse_args(argv))
    except (OSError, ValueError, BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] in {"Invalid", "Rejected"})


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
