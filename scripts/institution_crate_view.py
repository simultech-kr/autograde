"""Render the offline R10.49.16 SWC evidence index, with no embedded package code."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
import re

from . import institution_crate_notices as crates

# Membership taken from the two inspected .node files. Different subsets can
# have the same size and union. Changing one requires new evidence.
PLATFORMS = {
    "macos-arm64": ("Mac", "61fae3941b7b838a71a427f4d94f9d60ff31735e76f3437fd366744f6a285450"),
    "ubuntu-amd64": ("Ubuntu", "39417534b42ea5726537b3e0de93982051b9651385cfd8175e98d5899121da48"),
}
LABELS = {"notice": "패키지 원문", "reference": "저장소 참고", "missing": "원문 미확인"}


def _check(ok):
    if not ok:
        raise ValueError("SWC 패키지와 원문 출처를 확인하세요.")


def _text(value):
    _check(isinstance(value, str) and len(value) <= 512 and value.isprintable())
    return escape(value)


def _links(paths, origins, namespace, base="", excerpts=None):
    _check(isinstance(origins, dict) and paths == sorted(set(origins.values())))
    links = []
    for name, path in sorted(origins.items()):
        _check(re.fullmatch(namespace + r"/[0-9a-f]{64}\.txt", path) and name.startswith(base))
        label = name[len(base):]
        _check(all(part not in ("", ".", "..") for part in label.split("/")) and "\\" not in label)
        if base:
            _check(re.fullmatch(r"[A-Za-z0-9._-]+", label))
        if name in (excerpts or {}):
            label += " (라이선스 부분 발췌)"
        links.append(f'<a href="evidence/crates/{path}" target="_blank" rel="noopener noreferrer">'
                     f'{_text(label)} <span aria-hidden="true">↗</span><span class="sr">새 탭</span></a>')
    return "".join(links)


def _item(row, systems):
    files, refs = row["files"], row.get("references", [])
    _check(row["status"] in ("verified", "missing-text"))
    _check((row["status"] == "verified") == bool(files) and not (files and refs))
    _check(re.fullmatch("[a-f0-9]{64}", row["checksum"]))
    name, version = _text(row["name"]), _text(row["version"])
    license_label = _text(row["license"] or row.get("license_file", "")) or "선언 미확인"
    links = _links(files, row["origins"], "notices", excerpts=row.get("excerpts"))
    vcs = row.get("vcs", {})
    _check(bool(refs) == bool(vcs.get("reference_origins")))
    revision = ""
    if files:
        status = "notice"
        note = "패키지에서 수집한 고지 파일입니다. 하위 폴더의 문서는 적용 범위가 다를 수 있습니다."
    elif refs:
        status = "reference"
        repo, commit = vcs["repo"], vcs["commit"]
        _check(vcs["manifest_matches"] is True and re.fullmatch("[0-9a-f]{40}", commit)
               and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo))
        base = f"https://raw.githubusercontent.com/{repo}/{commit}/"
        links = _links(refs, vcs["reference_origins"], "references", base)
        source = "패키지에 명시한 저장소" if vcs["declared"] else "별도로 대조한 저장소"
        note = (f"{source} <strong>{repo}</strong>의 Cargo.toml과 패키지의 Cargo.toml.orig가 같습니다. "
                "저장소 최상위 문서의 적용 범위를 확인하세요.")
        revision = f'<p class="fingerprint">저장소 커밋 <code>{commit}</code></p>'
        if vcs.get("dirty"):
            note += " 제작 기록에 커밋 이후 수정이 표시되어 있습니다."
    else:
        status = "missing"
        note = "대조한 원문이 없습니다. 패키지 제작자에게 이 버전의 고지 문서를 요청하세요."
    names = " · ".join(PLATFORMS[s][0] for s in systems)
    return f"""<details data-status="{status}" data-targets="{' '.join(systems)}">
<summary><span><b>{name}</b> <small>{version}</small></span><span class="license">{license_label}</span>
<span class="platform">{names}</span><span class="badge">{LABELS[status]}</span></summary>
<div class="body"><p>{note}</p><div class="files">{links}</div>{revision}
<p class="fingerprint">패키지 SHA-256 <code>{row['checksum']}</code></p></div></details>"""


def _pin(source, tag):
    code = source.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
    return b64encode(sha256(code.encode()).digest()).decode()


def page(index: dict, platforms: dict[str, list[str]]) -> bytes:
    """The bundle builder verifies receipt and document hashes before rendering."""
    _check(platforms.keys() == PLATFORMS.keys())
    for key, (_, expected) in PLATFORMS.items():
        _check(crates._digest(crates._canonical(sorted(platforms[key]))) == expected)
    _check(set().union(*platforms.values()) == index.keys())
    _check(crates._digest(crates._canonical(index)) == crates.RECEIPT)
    crates._check_lock({k: {col: row[col] for col in ("name", "version", "checksum")} for k, row in index.items()})
    rows = [_item(index[key], [s for s in PLATFORMS if key in platforms[s]]) for key in sorted(index)]
    template = Path(__file__).with_suffix(".html").read_text("utf-8")
    _check(template.count("@ROWS@") == 1)
    return (template.replace("@SCRIPT@", _pin(template, "script")).replace("@STYLE@", _pin(template, "style"))
            .replace("@ROWS@", "\n".join(rows)).encode())
