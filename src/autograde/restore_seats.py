"""Reject recovery that rolls back lab seat credentials or cleanup policy."""
from __future__ import annotations

import hmac
import os
from pathlib import Path
import re
import sqlite3

from .backup_integrity import SnapshotCheckError, _offline, _tables


def _authority(root: Path):
    # Never open SeatRegistry here. Its constructor creates or migrates state.
    database = root / "operations.sqlite3"
    marker = root / ".operations-registry-created"
    if not os.path.lexists(database):
        if os.path.lexists(marker):
            raise ValueError
        return {}

    seats = {}
    with _offline(database) as db:
        if "seats" not in _tables(db) or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError
        # SeatRegistry adds on_exit when migrating the pre-policy schema.
        fields = {row["name"] for row in db.execute("PRAGMA table_info(seats)")}
        mode = "cleanup_mode" if "cleanup_mode" in fields else "'on_exit'"
        for key, active, digest, policy in db.execute(f"SELECT seat_id,active,token_hash,{mode} FROM seats"):
            if (len(seats) >= 10_000 or key in seats or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", key)
                    or active not in (0, 1) or not re.fullmatch("[0-9a-f]{64}", digest)
                    or policy not in ("next_start", "on_exit")):
                raise ValueError
            seats[key] = (active, digest, policy)
    return seats


def check_seats(staged: Path, previous: Path) -> None:
    """Compare registration, revocation, token rotation and policy, ignoring telemetry."""
    try:
        saved, current = _authority(staged), _authority(previous)
    except (OSError, sqlite3.Error, ValueError, TypeError, IndexError):
        raise SnapshotCheckError(
            "seat_reference_incomplete",
            "실습실 좌석 등록 정보를 대조할 수 없습니다. 서비스를 중지하고 같은 설치의 좌석 DB 사본을 확인하세요.",
        ) from None
    if saved.keys() != current.keys() or any(
            active != current[key][0] or policy != current[key][2]
            or not hmac.compare_digest(digest, current[key][1])
            for key, (active, digest, policy) in saved.items()):
        raise SnapshotCheckError(
            "seat_authority_mismatch",
            "실습실 좌석 등록·인증 정보 또는 정리 정책이 변경되었습니다. 마지막 변경 이후의 백업을 사용하세요.",
        )
