"""Generate unsigned, audience-bound verifier tools for the reviewed classroom set.

The caller verifies the actual classroom files before handing them to this
builder. Issuing a signature requires an independent publisher and is never
part of creating the verifier.
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
import re

import build_delivery_signature as delivery


RELEASE = "R10.12"
RELEASES = ("R10.7", "R10.9", RELEASE)
CLASSROOM = {
    "Autograde-Python-Class.zip": "instructor",
    "Autograde-Python-Lab.zip": "student",
    "Autograde-Python-01-studio.zip": "student",
    "Autograde-Python-02-signal.zip": "student",
    "Autograde-Python-03-route.zip": "student",
    "Autograde-Python-04-votes.zip": "student",
}


def audiences(release):
    if release not in RELEASES:
        raise ValueError("검토된 Python 수업 배포 버전을 선택하세요.")
    return {**CLASSROOM, f"Autograde-Python-Class-Review-{release}.zip": "institution"}


def _manifest(artifacts, *, release=RELEASE):
    expected = audiences(release)
    if not isinstance(artifacts, dict) or artifacts.keys() != expected.keys():
        raise ValueError("검토한 Python 수업 배포 파일 7개의 이름과 구성을 확인하세요.")
    rows = []
    chunk = delivery.CLI["_CHUNK"]
    for name, role in expected.items():
        pair = artifacts[name]
        if (not isinstance(pair, tuple) or len(pair) != 2 or pair[0] != role
                or not isinstance(pair[1], bytes) or not 0 < len(pair[1]) <= 8 << 30):
            raise ValueError("배포 파일과 수령 대상이 일치하지 않거나 파일이 비어 있습니다.")
        data = pair[1]
        row = dict(name=name, audience=role, release=release, size=len(data), sha256=sha256(data).hexdigest())
        if len(data) > 32 << 20:
            view = memoryview(data)
            row["chunks"] = [sha256(view[start:start + chunk]).hexdigest() for start in range(0, len(data), chunk)]
        rows.append(row)
    document = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    raw = (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("ascii")
    for row in rows:
        delivery.CLI["_select"](raw, row["name"], row["audience"])
    return raw


def _class_page(raw):
    """Adapt only the two version-specific hints, preserving prior release builds."""
    page = delivery._page(raw)
    script, = re.findall(rb"<script>(.*?)</script>", page, re.S)
    updated = script
    for old, new in (
        ("실습 자료 HTML 또는 Ubuntu 학생용 ZIP을 선택하세요.",
         "학생용 실습 ZIP을 선택하세요. 네 주제 묶음과 과제별 ZIP을 확인할 수 있습니다."),
        ("기관 설치 평가판 또는 설치 점검 ZIP을 선택하세요.",
         "기관용 검토 ZIP을 선택하세요. 구성 목록과 고지 원문을 담은 파일입니다."),
    ):
        if updated.count(old.encode()) != 1:
            raise ValueError("수령 대상별 검증 안내가 바뀌었습니다. 안내 문구를 확인하세요.")
        updated = updated.replace(old.encode(), new.encode())

    def policy(data):
        return b"script-src 'sha256-" + b64encode(sha256(data).digest()) + b"'"

    if page.count(policy(script)) != 1:
        raise ValueError("검증 화면의 스크립트 보안 정책을 확인하세요.")
    return page.replace(script, updated, 1).replace(policy(script), policy(updated), 1)


def verifier_files(artifacts: dict[str, tuple[str, bytes]], *, release=RELEASE) -> dict[str, bytes]:
    """Embed one deterministic manifest in both offline verifiers. Never sign it."""
    raw = _manifest(artifacts, release=release)
    files = {
        "delivery.json": raw,
        "Autograde-Verify.pyz": delivery._terminal(raw, False),
        "VERIFY.html": _class_page(raw),
    }
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode("ascii")
    return files
