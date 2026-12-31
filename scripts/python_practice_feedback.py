"""Attach first-difference feedback to reviewed offline Python practice shells.

enhance() accepts only the two reviewed synthetic student downloads. To prepare
future lessons, enhance_shell() patches the fixed template before the instructor
editor inserts its own public-only projection. Neither path converts a teacher
archive, accepts executable content from a lesson, or changes the runtime.
"""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

BICYCLE = "c4c523c5549247935878b01b71cca0d67c207f7abd6f30f5904fbff79f67d901"
LONG = "455c3d8f3ac012bfebbf69b350f2de21790b57aa85dc768c204ef62d48adb1bd"
HEAD = "5e55648884e6e5eb339fd8aaadfb5e066a24774567eaee5e4624ce7a138446cf"
TAIL = "22bdd82f7794d9e1c79d97a895680a3e4bf62f0e2bade240ebb6928d1d7f7c04"
FEEDBACK = "4d8d926d9a4d3b366d4e2cb66e6acc69c85b2cb83ae6286945f7d7377ce09516"
DATA = b'<script type="application/json" id="data">'
SCRIPT = Path(__file__).with_suffix(".js")


def _checked(raw, hashes, maximum):
    if type(raw) is not bytes or len(raw) > maximum or sha256(raw).hexdigest() not in hashes:
        raise ValueError("검토한 학생용 연습 화면과 일치하지 않습니다.")


def _csp_hash(script):
    return b"'sha256-" + b64encode(sha256(script).digest()) + b"'"


def enhance_shell(head: bytes, tail: bytes) -> tuple[bytes, bytes]:
    """Transform only the two decoded studentShell parts of the reviewed studio."""
    _checked(head, {HEAD}, 32 << 10)
    _checked(tail, {TAIL}, 64 << 10)
    addition = SCRIPT.read_bytes().replace(b"\r\n", b"\n")
    _checked(addition, {FEEDBACK}, 16 << 10)
    opening, script = tail.split(b"<script>", 1)
    script, closing = script.split(b"</script>", 1)
    old = _csp_hash(script)
    if head.count(old) != 1 or b"script-src " + old not in head:
        raise ValueError("학생 연습 화면의 실행 정책을 확인하세요.")

    # Highlight a code point without changing copied text or relaxing the CSP.
    styles = head.split(b"<style>")[1].split(b"</style>")[0]
    marked = styles + """.io mark{background:var(--blue);color:var(--surface);font-weight:bold;
  border-radius:3px;padding-inline:2px;white-space:pre}
.io mark[data-note]::before{content:attr(data-note);font:.82rem/1.1 system-ui}
@media(forced-colors:active){.io mark{outline:2px solid Highlight}}
""".encode()
    old_style = _csp_hash(styles)
    if head.count(old_style) != 1 or b"style-src " + old_style not in head:
        raise ValueError("학생 연습 화면의 스타일 정책을 확인하세요.")
    head = head.replace(old_style, _csp_hash(marked)).replace(styles, marked)
    # Surface the hint before the input and the two scrollable output panes.
    head = head.replace(b'        <p id="feedback"></p>\n', b"")
    plot = b'        <div id="plot" hidden></div>'
    head = head.replace(plot, b'        <p id="feedback" role="status" aria-atomic="true"></p>\n' + plot)
    start = script.index(b"function difference(item, result) {")
    end = script.index(b"function showIO(", start)
    script = script[:start] + addition + script[end:]
    script = script.replace(b'tone($("feedback"),kind,feedback);', b"renderFeedback(kind,feedback,item,result);")
    script = script.replace(
        b'    if (matchMedia("(max-width:900px)").matches) $("result-title").scrollIntoView({block:"start"});\n', b"")
    return head.replace(old, _csp_hash(script)), opening + b"<script>" + script + b"</script>" + closing


def enhance(page: bytes) -> bytes:
    """Return one standalone student page with its JSON and runtime byte-identical."""
    _checked(page, {BICYCLE, LONG}, 24 << 20)
    start = page.index(DATA)
    end = page.index(b"</script>", start) + len(b"</script>")
    head, tail = enhance_shell(page[:start], page[end:])
    return head + page[start:end] + tail
