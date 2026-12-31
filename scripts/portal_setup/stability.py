"""Three read-only observations of one installation, with no automatic recovery."""
import time

from scripts.portal_setup import diagnose


REQUIRED = 3
INTERVAL_SECONDS = 10


class _Replaced(Exception):
    """Stop before probing a different pair of supervised processes."""


def run(root, profile, execute, *, progress=None, sleep=time.sleep) -> dict:
    started = time.monotonic_ns()
    original = status = None

    def observe(action):
        nonlocal original, status
        if action == "status":
            status = execute(action)
            return status
        if action != "check":
            raise ValueError("점검 전용 명령입니다.")
        # diagnose only calls check after validating this status. It compares
        # the two ends of one round. Snapshot integers to bridge the intervals.
        processes = status["result"]["processes"]
        pair = processes["portal"], processes["web"]
        if original is None:
            original = pair
        elif pair != original:
            raise _Replaced
        return execute("check")

    def finish(code, message, checks, failed_at):
        return dict(ok=failed_at is None, code=code, message=message, checks=checks,
                    completed=REQUIRED if failed_at is None else failed_at - 1,
                    required=REQUIRED, interval_seconds=INTERVAL_SECONDS, failed_at=failed_at,
                    elapsed_ms=(time.monotonic_ns() - started) // 1_000_000)

    for index in range(1, REQUIRED + 1):
        try:
            if index > 1:
                sleep(INTERVAL_SECONDS)
            if progress is not None:
                progress(index)
            report = diagnose.run(root, profile, observe)
            status = None
        except _Replaced:
            return finish("server_changed", diagnose.MESSAGES["server_changed"], [], index)
        except KeyboardInterrupt:
            return finish("interrupted", "수업 전 연속 점검을 중단했습니다.", [], index)
        if not report["ok"]:
            return finish(report["code"], report["message"], report["checks"], index)
        if original is None or len(report["checks"]) != 16:
            return finish("invalid_report", diagnose.MESSAGES["invalid_report"], [], index)

    return finish("stable", "같은 서버에서 내부와 HTTPS 경로를 각각 8개씩 세 차례 확인했습니다. "
                  "실습실 PC 접속과 실제 채점은 별도로 확인하세요.", report["checks"], None)
