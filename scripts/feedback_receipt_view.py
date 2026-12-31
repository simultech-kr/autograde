"""Render an offline recipient view of a publisher-reviewed classroom manifest."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import runpy

from . import feedback_receipt_manifest as catalog


HERE = Path(__file__).resolve().parent
VIEW = HERE / "feedback_receipt"
VERIFY = HERE / "delivery_signature"
CLI = runpy.run_path(str(VERIFY / "verify.py"))


def _pin(text: str) -> str:
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def _template(name, release):
    source = (VIEW / name).read_text(encoding="utf-8")
    if release not in catalog.RELEASES or "@@RELEASE@@" not in source:
        raise ValueError("평가판과 검증 도구의 버전 표시를 확인하세요.")
    return source.replace("@@RELEASE@@", release)


def readme(release=catalog.RELEASE):
    return _template("README.md", release).encode("utf-8")


def render(manifest: bytes, release=catalog.RELEASE) -> bytes:
    """Embed the exact manifest bytes used by the existing CLI and SSH verifier."""
    if not isinstance(manifest, bytes) or not 0 < len(manifest) <= 1 << 20:
        raise ValueError("배포 목록 크기를 확인하세요.")
    try:
        records = json.loads(manifest.decode("utf-8"))["artifacts"]
        # The same parser as the CLI checks all rows and duplicate names.
        CLI["_select"](manifest, records[0]["name"], records[0]["audience"])
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise ValueError("배포 목록 형식과 수령 대상을 확인하세요.") from None
    if any(row["release"] != release or (row["size"] > 32 << 20) != ("chunks" in row)
           for row in records):
        raise ValueError("평가판 버전과 파일 구간 정보를 확인하세요.")
    page = _template("index.html", release)
    style = (VIEW / "style.css").read_text(encoding="utf-8")
    verifier = (VERIFY / "sshsig.js").read_text(encoding="utf-8")
    logic = _template("screen.js", release)
    if logic.count("@@MANIFEST@@") != 1 or logic.count("@@WORKSHOP@@") != 1:
        raise ValueError("배포 목록 삽입 위치를 확인하세요.")
    workshop, = (name for name in catalog.paths(release) if name.endswith(".html"))
    logic = logic.replace("@@WORKSHOP@@", workshop)
    script = verifier + "\n" + logic.replace("@@MANIFEST@@", b64encode(manifest).decode("ascii"))
    if "</script" in script.lower() or "</style" in style.lower():
        raise ValueError("검사 화면의 인라인 코드를 확인하세요.")
    label = "파일의 SHA-256" if release == catalog.GUIDED else "배포 목록의 SHA-256"
    for marker, value in (("@@HASH_LABEL@@", label),
                          ("@@STYLE_PIN@@", _pin(style)), ("@@SCRIPT_PIN@@", _pin(script)),
                          ("@@STYLE@@", style), ("@@SCRIPT@@", script)):
        if page.count(marker) != 1:
            raise ValueError("검사 화면 구성을 확인하세요.")
        page = page.replace(marker, value)
    if "@@" in page:
        raise ValueError("검사 화면에 미완성 항목이 있습니다.")
    return page.encode("utf-8")
