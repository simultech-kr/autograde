"""Closed-choice facilitator notes for the synthetic bicycle lesson on this Mac."""
from __future__ import annotations

from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets


TASKS = ("audience", "acknowledgement", "improvement", "followup")
CHOICES = ("independent", "assisted", "incomplete", "unanswered")
FIELDS = {"ack", "status", "delta", "version", "latest", "resolved3"}


def _valid_seat(row):
    if row is None:
        return True  # A successful query with no current note for this seat.
    if type(row) is not dict or row.keys() != FIELDS:
        return False
    if type(row["ack"]) is not bool or type(row["resolved3"]) is not bool:
        return False
    version, latest = row["version"], row["latest"]
    if type(version) is not int or not 0 < version < 2**53:
        return False
    if latest is not None and (type(latest) is not int or not version < latest < 2**53):
        return False
    status, delta = row["status"], row["delta"]
    if status in ("improved", "same", "declined"):
        if latest is None or type(delta) not in (int, float) or not -100 <= delta <= 100:
            return False
        return status == ("improved" if delta > 0 else "declined" if delta < 0 else "same")
    if delta is not None or row["resolved3"]:
        return False
    return (status == "attention" or (status == "waiting" and latest is None)
            or (status == "pending" and latest is not None))


def flags(followup) -> list[bool]:
    """Only check facts in the current server projection, never what the teacher understood."""
    if (type(followup) is not dict or followup.keys() != {"a", "b", "c"}
            or not all(_valid_seat(row) for row in followup.values())):
        raise ValueError("모의 수업의 피드백 현황을 다시 확인하세요.")
    a, b, c = followup["a"], followup["b"], followup["c"]
    audience = a is not None and b is not None and c is None and a["version"] == b["version"] == 1
    acknowledged = audience and a["ack"] and not b["ack"]
    improved = acknowledged and a["status"] == "improved" and a["resolved3"]
    return [audience, acknowledged, improved, improved and b["status"] == "waiting"]


def _record(checks, choices):
    if (type(choices) is not list or len(choices) != len(TASKS)
            or any(type(c) is not str or c not in CHOICES for c in choices)
            or all(c == "unanswered" for c in choices)):
        raise ValueError("직접 관찰한 수행 결과를 한 항목 이상 선택하세요.")
    tasks = []
    for task, verified, choice in zip(TASKS, checks, choices, strict=True):
        if type(verified) is not bool or (verified and tasks and not tasks[-1]["verified_at_check"]):
            raise ValueError("수업 단계의 확인 순서가 다릅니다.")
        if not verified and choice in ("independent", "assisted"):
            raise ValueError("현재 모의 수업에서 확인되지 않은 단계는 완료로 기록할 수 없습니다.")
        tasks.append(dict(task=task, verified_at_check=verified, observation=choice))
    return dict(schema="autograde.bicycle-faculty-review.v1", synthetic_class=True,
                production_approved=False, tasks=tasks,
                counts={choice: choices.count(choice) for choice in CHOICES},
                scope="앱은 모의 수업 상태만 확인합니다. 다음에 도울 학생을 찾고 코드 변경을 설명했는지는 진행자가 관찰합니다.")


def build_record(followup, choices) -> dict:
    return _record(flags(followup), choices)


def _payload(record):
    """Reconstruct the report from enumerated fields before writing anything."""
    if (type(record) is not dict or type(record.get("tasks")) is not list
            or len(record["tasks"]) != len(TASKS)
            or not all(type(t) is dict for t in record["tasks"])
            or type(record.get("counts")) is not dict
            or any(type(n) is not int for n in record["counts"].values())
            or record.get("production_approved") is not False or record.get("synthetic_class") is not True):
        raise ValueError("모의 수업 관찰 기록을 확인하세요.")
    clean = _record([t.get("verified_at_check") for t in record["tasks"]],
                    [t.get("observation") for t in record["tasks"]])
    if record != clean:
        raise ValueError("모의 수업 관찰 기록과 항목이 일치하지 않습니다.")
    return (json.dumps(clean, ensure_ascii=False, indent=2) + "\n").encode()


def save_record(materials: Path, record: dict) -> None:
    """Write a new private download in the existing per-session materials tree."""
    data = _payload(record)
    if not materials.is_absolute() or not materials.name or ".." in materials.parts:
        raise ValueError("모의 수업의 자료 폴더가 필요합니다.")
    # Walk from the filesystem root. Every lookup stays relative to the
    # already-open directory, including creation of the two download folders.
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as opened:
        fd = os.open(materials.anchor, directory)
        opened.callback(os.close, fd)
        for part in materials.parts[1:]:
            fd = os.open(part, directory, dir_fd=fd)
            opened.callback(os.close, fd)
        for part in ("받은 파일", "교수자"):
            try:
                os.mkdir(part, mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
            fd = os.open(part, directory, dir_fd=fd)
            opened.callback(os.close, fd)
        name = "faculty-review-" + secrets.token_hex(12) + ".json"
        file = os.open(name, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=fd)
        try:
            with os.fdopen(file, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            os.unlink(name, dir_fd=fd)
            raise
