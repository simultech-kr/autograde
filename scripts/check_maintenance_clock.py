"""Compare a running local portal's announcement with the approved UTC time.

Read-only. Optional Ubuntu check of the current user's live systemd timer.
No installation, configuration, credentials, redirects or remote addresses.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPException
import json
import os
import re
import subprocess
import sys
import time


UTC = timezone.utc
KST = timezone(timedelta(hours=9))
PATH = "/student/api/v1/maintenance"


class Mismatch(Exception):
    pass


def check_portal(port, expected):
    conn = HTTPConnection("127.0.0.1", port, timeout=4)
    start = time.time()
    try:
        conn.request("GET", PATH, headers={"Cache-Control": "no-cache"})
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise Mismatch("공지 응답을 찾을 수 없습니다. 포털의 내부 웹 포트와 설치 버전을 확인하세요.")
        if "no-store" not in response.headers.get("Cache-Control", "").lower():
            raise Mismatch("공지 응답을 저장하지 않도록 웹 설정을 확인하세요.")
        raw = response.read(1025)
        if len(raw) > 1024:
            raise ValueError()
        value = json.loads(raw)
        if not isinstance(value, dict) or set(value) != {"daily_utc", "server_now"}:
            raise ValueError()
        now = value["server_now"]
        if type(now) is not int or not start - 5 <= now <= time.time() + 5:
            raise Mismatch("서버 시각과 점검 시각이 다릅니다. 서버 시계와 응답 캐시를 확인하세요.")
        if value["daily_utc"] != expected:
            raise Mismatch("공지 시각이 다르거나 꺼져 있습니다. UTC 설정과 포털 재시작 여부를 확인하세요.")
    except (OSError, ValueError, RecursionError, HTTPException):
        raise Mismatch("포털의 공지 응답을 읽을 수 없습니다. 내부 웹 포트와 서버 로그를 확인하세요.") from None
    finally:
        conn.close()


def check_timer(expected):
    if sys.platform != "linux":
        raise Mismatch("타이머 대조는 Ubuntu의 설치 계정으로 실행하세요.")
    import pwd
    try:
        owner = pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        raise Mismatch("설치 계정을 확인하세요.") from None
    if not re.fullmatch("[a-z_][a-z0-9_-]{0,31}", owner):
        raise Mismatch("설치 계정으로 실행하세요.")
    keys = "Id,ActiveState,UnitFileState,NeedDaemonReload,DropInPaths,TimersCalendar"
    timer = f"autograde-vault@{owner}.timer"
    try:
        data = subprocess.run(["/usr/bin/systemctl", "show", "--no-pager", "--all", timer, "--property="+keys],
                              env={"LANG": "C", "TZ": "UTC"}, check=True, timeout=5, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        rows = data.stdout.splitlines()
        values = dict(row.split("=", 1) for row in rows)
        calendar = values.pop("TimersCalendar")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        raise Mismatch("백업 타이머를 읽지 못했습니다. 설치 계정과 서비스 등록을 확인하세요.") from None
    if len(rows) != 6 or values != dict(Id=timer, ActiveState="active", UnitFileState="enabled",
                                       NeedDaemonReload="no", DropInPaths=""):
        raise Mismatch("타이머 활성화와 자동 시작, 추가 설정 및 다시 읽기 상태를 확인하세요.")
    if not re.fullmatch(r"\{\s*OnCalendar=\*-\*-\* " + expected +
                        r":00 UTC\s*;\s*next_elapse=[^{};]+\s*\}", calendar):
        raise Mismatch("활성 타이머의 일일 UTC 예약과 공지 시각이 일치하는지 확인하세요.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="승인한 UTC 시각과 이 장비의 포털 공지를 대조합니다.")
    parser.add_argument("--at", required=True, help="매일 점검을 시작할 UTC 시각 HH:MM")
    parser.add_argument("--port", type=int, default=18081, help="Python 내부 웹 포트")
    parser.add_argument("--timer", action="store_true", help="Ubuntu 설치 계정의 활성 예약도 대조")
    args = parser.parse_args(argv)
    if not re.fullmatch("(?:[01][0-9]|2[0-3]):[0-5][0-9]", args.at) or not 1 <= args.port <= 65535:
        parser.error("UTC 시각은 HH:MM, 포트는 1~65535로 입력하세요.")
    try:
        check_portal(args.port, args.at)
        if args.timer:
            check_timer(args.at)
    except Mismatch as exc:
        print(str(exc), file=sys.stderr)
        return 1
    local = datetime.strptime(args.at, "%H:%M").replace(tzinfo=UTC).astimezone(KST)
    print(f"포털 공지 일치 · 매일 {args.at} UTC · 한국 시간 {local:%H:%M} · "
          + ("백업 타이머 일치" if args.timer else "타이머 미확인"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
