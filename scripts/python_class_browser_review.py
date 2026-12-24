"""Offline evidence for the student browser lab, without executing its JS or WASM."""
from __future__ import annotations

import ast
import base64
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
import tarfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
BROWSER = ROOT / "examples/python-workshop/browser"
SERVER = ROOT / "src/autograde/python_lab_browser.py"
RUNTIME = runpy.run_path(str(BROWSER / "runtime.py"))["runtime_payload"].__globals__
render = runpy.run_path(str(BROWSER / "build_lab.py"))["render"]
exercises = runpy.run_path(str(BROWSER / "exercises.py"))["exercises"]
KINDS = {
    "pyodide.asm.js": "script", "pyodide.js": "script",
    "pyodide.asm.wasm": "wasm", "python_stdlib.zip": "stdlib", "pyodide-lock.json": "lock",
}
PREFIX = b'<script type="application/json" id="data">{"lessons":'
SUFFIX = b',"worker":'


def _pin():
    # Read the local server source without importing the server, or running
    # anything supplied by a distribution archive.
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    values = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
              and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id == "PAGE_SHA256" and isinstance(node.value, ast.Constant)]
    if len(values) != 1 or not isinstance(values[0], str) or not re.fullmatch("[a-f0-9]{64}", values[0]):
        raise ValueError("서버에서 승인한 학생 실습실 해시를 확인하세요.")
    return values[0]


def _check_stock(page):
    digest = sha256(page).hexdigest()
    if digest != _pin() or page.count(PREFIX) != 1 or page.count(SUFFIX) != 1:
        raise ValueError("학생 실습실이 서버에서 승인한 원본과 다릅니다.")
    return digest


def _runtime_inventory(cache, payload):
    # Re-read the two original JS files independently, not by splitting the
    # concatenated worker source at a guessed line boundary.
    source = RUNTIME["PACKAGE_URL"]
    packed = RUNTIME["_read"](cache / RUNTIME["ARCHIVE"], source, RUNTIME["SHA512"], False)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(packed), mode="r:gz") as archive:
        for member in archive:
            name = member.name.removeprefix("package/")
            if member.name != "package/" + name or name not in (*KINDS, "package.json"):
                continue
            if name in files or not member.isfile() or not 0 < member.size <= 11_000_000:
                raise ValueError("Pyodide 실행 파일이 중복되었거나 형식이 다릅니다.")
            files[name] = archive.extractfile(member).read()
    if set(files) != {*KINDS, "package.json"}:
        raise ValueError("Pyodide 실행 자료가 누락되었습니다.")
    metadata = json.loads(files.pop("package.json"))
    if (metadata.get("name") != "pyodide" or metadata.get("version") != payload["pyodide"]
            or not isinstance(metadata.get("license"), str) or not metadata["license"].strip()):
        raise ValueError("Pyodide 배포 정보가 일치하지 않습니다.")
    scripts = b"".join(files[name] + b"\n" for name in RUNTIME["BOOT"])
    embedded = {k: base64.b64decode(v, validate=True) for k, v in payload["assets"].items()}
    if (scripts != payload["scripts"].encode() or set(embedded) != set(RUNTIME["ASSETS"])
            or any(data != files[name] for name, data in embedded.items())):
        raise ValueError("브라우저 실행 자료가 원본 패키지와 다릅니다.")
    lock = json.loads(files["pyodide-lock.json"])
    info = lock["info"]
    if (info["version"] != payload["pyodide"] or info["python"] != payload["version"]
            or info["arch"] != "wasm32" or not isinstance(lock.get("packages"), dict)):
        raise ValueError("브라우저 실행 환경의 버전 정보를 확인하세요.")
    with ZipFile(io.BytesIO(files["python_stdlib.zip"])) as stdlib:
        count = sum(not member.is_dir() for member in stdlib.infolist())
    # A package in the lock index is not evidence that its wheel is shipped.
    return {
        "pyodide": info["version"], "python": info["python"], "platform": info["platform"], "arch": info["arch"],
        "archive": dict(name=RUNTIME["ARCHIVE"], url=source, sha256=sha256(packed).hexdigest(),
                        sha512=RUNTIME["SHA512"], declared=metadata["license"]),
        "assets": [dict(name=name, kind=kind, bytes=len(files[name]), sha256=sha256(files[name]).hexdigest(),
                        url=source, member="package/" + name) for name, kind in KINDS.items()],
        "stdlib_files": count, "lock_records": len(lock["packages"]),
    }


def inspect_browser(page: bytes, cache: Path) -> tuple[dict, dict[str, bytes]]:
    """Match the entire four-topic file to the pinned, locally rebuilt page."""
    digest = _check_stock(page)
    payload = RUNTIME["runtime_payload"](cache, download=False)
    if page != render(payload, exercises()):
        raise ValueError("학생 실습실과 현재 수업 자료 및 실행 환경이 일치하지 않습니다.")
    report = _runtime_inventory(cache, payload)
    evidence, notices = {}, []
    for item, (key, title, source, expected) in zip(payload["notices"], RUNTIME["NOTICES"], strict=True):
        path = f"notices/browser/{key}.txt"
        data = item["text"].encode("utf-8")
        org, name, version, _ = source.split("/", 3)
        if (path in evidence or not re.fullmatch("[a-z0-9-]+", key) or item["title"] != title
                or item["url"] != f"https://github.com/{org}/{name}/tree/{version}"
                or not data.strip() or b"\0" in data or sha256(data).hexdigest() != expected):
            raise ValueError("학생 실습실에 포함된 고지 원문을 확인하세요.")
        evidence[path] = data
        notices.append(dict(key=key, title=title, url=item["url"], path=path, sha256=expected,
                            source_url="https://raw.githubusercontent.com/" + source))
    report.update(page_sha256=digest, notices=notices)
    return report, evidence


def verify_lesson(page: bytes, stock: bytes, topic: str) -> None:
    """Check an unmodified topic export, including the shell and every public field."""
    _check_stock(stock)
    lesson = next((entry for entry in exercises() if entry["id"] == topic), None)
    if not lesson:
        raise ValueError("검토 목록에 없는 실습 주제입니다.")
    # Use a known exercise ID for the path, never an archive member name.
    task = (BROWSER.parent / "lessons" / lesson["id"] / "README.md").read_text(encoding="utf-8").strip()
    expected = dict(id="assigned", topic="수업 과제", title=lesson["title"], task=task,
                    starter=lesson["starter"], cases=[{k: case[k] for k in ("name", "input", "output")}
                                                      for case in lesson["cases"][1:]])
    data = json.dumps([expected], ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c").encode()
    start = stock.index(PREFIX) + len(PREFIX)
    end = stock.index(SUFFIX, start)
    if page != stock[:start] + data + stock[end:]:
        raise ValueError("과제별 실습 파일이 공개 자료 또는 승인된 실행 환경과 다릅니다.")
