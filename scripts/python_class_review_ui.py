"""Render an offline review using a fixed script and text-only component data."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
from pathlib import Path
import re
from string import Template


TEMPLATE = Path(__file__).with_name("python_class_review.html")
GROUPS = ("학생 실습실", "교수자 서버", "서버 내장 명세", "격리 채점기", "pip 내장")
STATUSES = ("동봉", "소스 원문", "상위 원문", "자체 제품", "원문 확인")
NOTICE = re.compile(r"notices/(?:[a-zA-Z0-9_.+-]+/)*[a-zA-Z0-9_.+-]+\.txt")


def _hash(text: str, tag: str) -> str:
    body, = re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.S)
    return "sha256-" + b64encode(sha256(body.encode()).digest()).decode("ascii")


def _component(row, evidence):
    group, status = row["group"], row["status"]
    if group not in GROUPS or status not in STATUSES:
        raise ValueError("검토 목록의 분류 또는 고지 상태가 올바르지 않습니다.")
    links = []
    for title, path in row["links"]:
        if (not NOTICE.fullmatch(path) or any(part in (".", "..") for part in path.split("/"))
                or not isinstance(evidence.get(path), bytes) or not evidence[path].strip()):
            raise ValueError("고지 원문의 경로와 파일을 확인하세요.")
        label = escape(title.strip() or "원문")
        links.append(f'<a href="{path}" target="_blank" rel="noopener noreferrer" '
                     f'aria-label="{escape(row["name"])} · {label} (새 탭)">{label} ↗</a>')
    if (status in {"동봉", "소스 원문", "상위 원문"}) != bool(links) and status != "자체 제품":
        raise ValueError("고지 상태와 연결된 원문을 확인하세요.")
    originals = "".join(links) or ("원문 미연결" if status == "원문 확인" else "자체 제품")
    return (
        f'<tr data-group="{group}" data-status="{status}"><th scope="row">'
        f'<strong>{escape(row["name"])}</strong> <span class="version">{escape(row["version"] or "")}</span>'
        f'<small>{escape(row["location"])}</small></th><td class="group">{group}</td>'
        f'<td><span class="badge">{status}</span><small>{escape(row["label"] or "")}</small></td>'
        f'<td class="links">{originals}</td></tr>'
    )


def _artifact(item):
    digest = item["sha256"]
    size = item["bytes"]
    if not re.fullmatch("[0-9a-f]{64}", digest) or type(size) is not int or size < 1:
        raise ValueError("배포 파일의 SHA-256과 크기를 확인하세요.")
    return (f'<div><dt>{escape(item["name"])}</dt>'
            f'<dd>{escape(item["scope"])} · {size:,}바이트<code>{digest}</code></dd></div>')


def render(report: dict, evidence: dict[str, bytes]) -> bytes:
    """Render only the projection; never embed raw report data or third-party code."""
    if report.get("production_approved") is not False or report.get("license_review_complete", False) is not False:
        raise ValueError("평가용 검토 자료만 만들 수 있습니다.")
    rows, artifacts = report["rows"], report["artifacts"]
    if not rows or not artifacts:
        raise ValueError("검토할 구성요소와 배포 파일이 필요합니다.")
    body = "".join(_component(row, evidence) for row in rows)
    files = "".join(_artifact(item) for item in artifacts)
    groups = Counter(row["group"] for row in rows)
    statuses = Counter(row["status"] for row in rows)
    paths = {path for row in rows for _, path in row["links"]}
    choices = "".join(
        f'<button data-group="{group}" aria-pressed="{str(not group).lower()}">'
        f'{group or "전체"} <b>{groups[group] if group else len(rows):,}</b></button>'
        for group in ("", *GROUPS) if not group or groups[group]
    )
    options = "".join(f'<option value="{s}">{s} ({statuses[s]:,})</option>' for s in STATUSES if statuses[s])
    limits = "".join(f"<li>{escape(line)}</li>" for line in report["limits"])
    template = TEMPLATE.read_text(encoding="utf-8")
    focus = "원문 확인" if statuses["원문 확인"] else "상위 원문"
    return Template(template).substitute(
        script=_hash(template, "script"), style=_hash(template, "style"),
        release=escape(report["release"]), count=f"{len(rows):,}", notices=f"{len(paths):,}",
        kit_count=f"{len(artifacts):,}", focus=focus, focus_count=f"{statuses[focus]:,}",
        focus_label="원문 확인 필요" if focus == "원문 확인" else "상위 원문 적용 검토",
        choices=choices, options=options, limits=limits, components=body, artifacts=files,
    ).encode("utf-8")
