"""Self-contained role handouts for the R10.49.61 classroom installer."""

from pathlib import Path
import re

from scripts.classroom55.pages import canonical
from scripts.qa_files import _read
from scripts.site55.guide import _hash, _put

ASSETS = Path(__file__).resolve().parent / "lesson_assets"
VERSION = "R10.49.61"


def _asset(name):
    return _read(ASSETS / name, 48 << 10).decode("utf-8").replace("\r\n", "\n")


def render(edition: str) -> bytes:
    """Only include the Google sign-in variant in the Google edition."""
    if type(edition) is not str or edition not in ("standard", "google"):
        raise ValueError("지원하는 수업 설치판을 선택하세요.")
    template = _asset("lesson.html")
    # Conditional fragments contain only static markup. Shared steps are
    # written once. An exported document includes only the selected variant.
    page = re.sub(r"<!--google-->(.*?)<!--end-->", r"\1" if edition == "google" else "",
                  template, flags=re.DOTALL)
    if "<!--" in page or (edition == "standard" and "Google" in page):
        raise ValueError("수업 안내의 로그인 방식을 확인하세요.")
    css = _asset("lesson.css")
    # Apply the same https host/port rules as the server setup wizard.
    script = _put(_asset("lesson.js"), "__CANONICAL__", canonical().replace("\r\n", "\n"))
    csp = ("default-src 'none'; base-uri 'none'; connect-src 'none'; form-action 'none'; "
           f"style-src {_hash(css)}; script-src {_hash(script)}")
    for name, value in (("__CSP__", csp), ("__VERSION__", VERSION), ("__CSS__", css), ("__JS__", script)):
        page = _put(page, name, value)
    return page.encode("utf-8")
