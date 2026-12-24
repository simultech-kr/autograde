"""Build unsigned offline recipient checks for one reviewed Mac instructor release.

The release builder checks artifact provenance first. These checks bind the
verified bytes to their intended audience. No signing key enters this module.
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re

import build_delivery_signature as delivery


RELEASE = "R10.16"
AUDIENCES = {
    "Autograde-Class-Mac-arm64.zip": "instructor",
    "START.html": "instructor",
    "Autograde-Python-01-studio.zip": "student",
    "Autograde-Python-02-signal.zip": "student",
    "Autograde-Python-03-route.zip": "student",
    "Autograde-Python-04-votes.zip": "student",
    f"Autograde-Class-Mac-Review-{RELEASE}.zip": "institution",
}


def _entry(name: str, role: str, path: Path, *, release=RELEASE) -> dict:
    if not isinstance(path, Path) or not path.is_absolute() or path.name != name:
        raise ValueError("원본 파일명과 절대 경로를 확인하세요.")
    digest = sha256()
    chunks = []
    block = delivery.CLI["_CHUNK"]
    try:
        # Use the recipient CLI's own no-follow and identity checks. A write,
        # link or replacement during streaming invalidates the manifest.
        with delivery.CLI["_regular"](path) as (source, size):
            if not 0 < size <= 8 << 30:
                raise ValueError("배포 파일 크기를 확인하세요.")
            for offset in range(0, size, block):
                length = min(block, size - offset)
                data = source.read(length)
                if len(data) != length:
                    raise ValueError("파일을 끝까지 읽을 수 없습니다.")
                digest.update(data)
                if size > 32 << 20:
                    chunks.append(sha256(data).hexdigest())
            if source.read(1):
                raise ValueError("검사 중 파일 크기가 변경되었습니다.")
    except OSError as exc:
        raise ValueError("배포 파일의 위치와 읽기 권한을 확인하세요.") from exc
    item = dict(name=name, audience=role, release=release, size=size, sha256=digest.hexdigest())
    if chunks:
        item["chunks"] = chunks
    return item


def _manifest(artifacts: dict[str, tuple[str, Path]]) -> bytes:
    if not isinstance(artifacts, dict) or artifacts.keys() != AUDIENCES.keys():
        raise ValueError("Mac 교수자 배포 파일 7개의 이름과 구성을 확인하세요.")
    rows = []
    for name, role in AUDIENCES.items():
        pair = artifacts[name]
        if not isinstance(pair, tuple) or len(pair) != 2 or pair[0] != role:
            raise ValueError("파일과 수령 대상이 일치하지 않습니다.")
        rows.append(_entry(name, role, pair[1]))
    return _encode_manifest(rows)


def _encode_manifest(rows):
    raw = (json.dumps(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows),
                      sort_keys=True, indent=2) + "\n").encode("ascii")
    for row in rows:
        delivery.CLI["_select"](raw, row["name"], row["audience"])
    return raw


def _page(raw: bytes, *, release=RELEASE, portal=False,
          student="조건문·반복문·리스트·딕셔너리 중 받은 실습 한 개의 학생용 ZIP을 선택하세요.",
          instructor="Mac 교수자 앱 ZIP 또는 START.html을 선택하세요. 앱에는 정답이 있으므로 학생과 공유하지 마세요.",
          institution="Mac 교수자 앱의 기관용 검토 ZIP을 선택하세요. 고지 원문과 구성 목록이 들어 있습니다.") -> bytes:
    # Adapt the recipient hints. Keep the historical verifier, its SSHSIG
    # namespace and the pinned inline script policy intact for older builds.
    page = delivery._page(raw)
    script, = re.findall(rb"<script>(.*?)</script>", page, re.S)
    updated = script
    for before, after in (
        ("실습 자료 HTML 또는 Ubuntu 학생용 ZIP을 선택하세요.", student),
        ("교수자 시연 ZIP에는 정답이 포함되어 있습니다. 학생과 공유하지 마세요.", instructor),
        ("기관 설치 평가판 또는 설치 점검 ZIP을 선택하세요.", institution or ""),
    ):
        if updated.count(before.encode()) != 1:
            raise ValueError("검증 화면의 수령 대상별 안내를 확인하세요.")
        updated = updated.replace(before.encode(), after.encode())

    if portal:
        # Fresh files and detached signatures are still required after any change.
        default = b"audience.value=sample ? 'student' : 'instructor';"
        event = b"window.addEventListener('pageshow',reset);"
        if updated.count(default) != 1 or updated.count(event) != 1:
            raise ValueError("수신자 선택 화면의 버전을 확인하세요.")
        updated = updated.replace(default, b"const target=location.hash.slice(1); "
                                  b"audience.value=Object.hasOwn(role,target) ? target : 'student';")
        updated = updated.replace(event, event + b"window.addEventListener('hashchange',reset);")

    def policy(body):
        return b"script-src 'sha256-" + b64encode(sha256(body).digest()) + b"'"

    if page.count(policy(script)) != 1:
        raise ValueError("검증 화면의 스크립트 보안 정책을 확인하세요.")
    page = page.replace(script, updated, 1).replace(policy(script), policy(updated), 1)
    if institution is None:
        option = '<option value="institution">전산 담당자</option>'.encode()
        if page.count(option) != 1:
            raise ValueError("검증 화면의 수령 대상 목록을 확인하세요.")
        page = page.replace(option, b"")
    title = "Python 수업" if portal else "Mac 교수자 앱"
    return page.replace("Python 수업 · 오프라인 확인".encode(), f"{title} {release} · 오프라인 확인".encode())


def verifier_files(artifacts: dict[str, tuple[str, Path]]) -> dict[str, bytes]:
    """Return the manifest and two evaluation verifiers requiring a separate signature."""
    raw = _manifest(artifacts)
    return {"delivery.json": raw, "VERIFY.html": _page(raw),
            "Autograde-Verify.pyz": delivery._terminal(raw, False)}
