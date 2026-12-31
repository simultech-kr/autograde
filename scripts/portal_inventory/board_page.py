"""Render a file:// review page. No cookies, persistent browser storage or remote resources."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

from scripts.institution_inventory import encode
from scripts.institution_packages import require

HERE = Path(__file__).parent


def render(board, pin):
    template = (HERE / "board.html").read_text(encoding="utf-8")
    if board.get("release") == "R10.49.50":
        require(template.count("R10.49.49") == 2, "담당자 화면 버전 두 곳을 확인하세요.")
        template = template.replace("R10.49.49", board["release"])
    payload = encode(board).decode().replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    for name, content in (("STYLE", (HERE / "board.css").read_text(encoding="utf-8")),
                          ("SCRIPT", (HERE / "board.js").read_text(encoding="utf-8")),
                          ("REVIEW", pin), ("DATA", payload)):
        require(template.count("@@" + name + "@@") == 1, "검토 화면 템플릿이 다릅니다.")
        template = template.replace("@@" + name + "@@", content)
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace(f"@@{tag.upper()}_PIN@@", b64encode(sha256(block.encode()).digest()).decode())
    require("@@" not in template, "검토 화면에 미완성 항목이 있습니다.")
    return template.encode()
