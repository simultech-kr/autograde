"""Bounded retries for a keyed synthetic check's verified, still-open scratch."""
from contextlib import contextmanager

from scripts.maintenance import stable_run, verified_builds


def _waiting(output):
    """Detect replacement between entries. Only stable_run can validate a ticket."""
    try:
        ticket = (output / "waiting.json").lstat()
    except FileNotFoundError:
        return None
    return tuple(verified_builds.stamp(info) for info in
                 (output.lstat(), ticket, (output / "verified.json").lstat()))


@contextmanager
def attempt(output, media, *, retry_key):
    """Yield once, as stable_run.attempt does, even if cleanup needs another pass.

    Keep the original lock, input checks and proof verification on every entry.
    Older failed copies use a separate pending ticket and an untyped error.
    Leave those for explicit resumption rather than inferring a cause from text.
    """
    if retry_key is None:
        raise ValueError("재시험 입력의 SHA-256 지문을 확인하세요.")
    waiting = _waiting(output)
    completed = in_body = False
    for number in range(3):
        try:
            with stable_run.attempt(output, media, retry_key=retry_key) as (work, proof):
                if waiting is not None and work is not None:
                    raise ValueError("대기 중인 정리 기록이 바뀌어 시험을 다시 실행하지 않습니다.")
                if not completed:
                    in_body = True
                    yield work, proof
                    in_body = False
                    completed = True
            return
        except verified_builds.StillOpen:
            if in_body or number == 2:
                raise
            current = _waiting(output)
            if current is None:
                raise
            if waiting is not None and current != waiting:
                raise ValueError("정리 대기 중에 기록이 변경되어 시험 자료를 보존합니다.") from None
            waiting = current
