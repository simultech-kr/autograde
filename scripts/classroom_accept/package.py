"""Build the school intake ZIP with the server and two-seat acceptance workflow."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts.build_history_site import MANIFESTS
from scripts.field_review.desk_site import _once
from scripts.school_intake import package as intake
from scripts.qa_files import _cli_path, _read, _require

PIN = "402cf530d00659bb23f182ef7393f3dcbf342769ce1a7d6c71aae9d93036e483"
SCHOOL = "d4e9ef7b98c22406caa13a7bdb898c11a00e68488bafb8cbdfb93ae23719c995"
ZIP = "Autograde-School-Lab-" + intake.RELEASE + ".zip"
ERROR = "학교 수령 도구와 현장 도우미 원본, 출력 폴더와 검사기 파일을 확인하세요."
kit = intake.bundle.kit
digest = intake.digest
CLIENT = ("scripts/__init__.py", "scripts/inspection/__init__.py", "scripts/inspection/routes.py",
          "scripts/deploy/__init__.py", "scripts/deploy/deployment_config.py",
          "scripts/portal_health/__init__.py", "scripts/portal_health/engine.py")


def read_pack(path, pin):
    data = _read(path, 1 << 20)
    _require(digest(data) == pin, ERROR)
    with ZipFile(BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


def application(parts, name):
    module = "scripts/classroom_accept/"
    parts[module + "__init__.py"] = b""
    parts[module + name + ".py"] = _read(HERE / (name + ".py"), 64 << 10)
    parts["__main__.py"] = (
        "import sys\ntry:\n    from scripts.classroom_accept." + name + " import main\n"
        "except ImportError:\n    sys.exit('Python 3.12 전체 패키지와 원본 도구를 확인하세요.')\n"
        "raise SystemExit(main())\n").encode()
    for path, code in parts.items():
        compile(code, path, "exec", dont_inherit=True)
    return kit._bundle(parts)


def tools(original):
    from scripts.classroom_accept.server import adapt
    _require(digest(original) == kit.proof("grade202/desk")["entries"]["site/Inspect.pyz"], ERROR)
    with ZipFile(BytesIO(original)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    seat = application({key: parts[key] for key in CLIENT}, "seat")
    for key in ("scripts/inspection/cli.py", "scripts/portal_health/engine.py"):
        parts[key] = adapt(key, parts[key])
    return application(parts, "server"), seat


def between(text, start, end):
    _require(text.count(start) == text.count(end) == 1 and text.index(start) < text.index(end), ERROR)
    return text[text.index(start):text.index(end)]


def page(original, lab, seat):
    # Keep route, package and diagnostic decisions identical to the original institution UI.
    old = original.decode()
    labels = between(old, "  const version = ", "  let edition = null, scope = ")
    reasons = between(old, "  const health = (() =>", '  let ticket = "", readId = 0;')
    parser = between(old, "  function ensure(ok, reason)", "  function inspect() {")
    params = dict(lab=digest(lab), seat=digest(seat), receiver=intake.bundle.PIN,
                  manifests={key: pin[:16] for key, pin in MANIFESTS.items()}, images=kit.school_grader.IMAGES)
    def text(path):
        return _read(HERE / path, 64 << 10).decode().replace("\r\n", "\n")
    js = "\n".join(['"use strict";', '(() => {', 'const cfg = ' + json.dumps(params, sort_keys=True) + ";",
                    labels, reasons, parser, text(HERE.parent / "opening/readiness.js"), text("review.js"), "})();"])
    body = text("review.html")
    for key, raw in (("JS", js), ("CSS", text("review.css"))):
        pin = b64encode(sha256(raw.encode()).digest()).decode()
        body = _once(_once(body, "@" + key + "_PIN@", pin), "@" + key + "@", raw)
    _require(body.count("<script>") == body.count("</script>") == 1, ERROR)
    return body.encode()


def build(media, output, *, check=False):
    _require(output.is_absolute() and output.resolve() == output and output.suffix == ".zip"
             and not media.is_relative_to(output)
             and (not output.is_relative_to(media) or output == media / ZIP), ERROR)
    files = read_pack(media / intake.ZIP, PIN)
    desk = kit.receipt.DESK
    old = read_pack(media / (desk + ".zip"), SCHOOL)
    lab, seat = tools(old[desk + "/site/Inspect.pyz"])
    files["tool/lab/Seat.pyz"] = seat
    files["tool/lab/Lab.pyz"] = lab
    files["tool/lab/START.html"] = page(old[desk + "/site/START.html"], lab, seat)
    guide = files["tool/START.html"].decode()
    link = '''      <section>
        <span class="num" aria-hidden="true">4</span>
        <div>
          <h2>설치한 서버와 두 좌석 확인</h2>
          <p>서버를 기동한 뒤 전산 담당자와 교수자가 시험 계정으로 확인합니다.
          준비한 폴더의 <code>verified/status.json</code>과 <code>verified/classroom/receipt.json</code>을 사용하세요.</p>
          <p><a href="lab/START.html"><strong>실습실 인수 점검 열기 →</strong></a></p>
        </div>
      </section>
'''
    guide = _once(guide, "    </div>\n    <aside", link + "    </div>\n    <aside")
    guide = _once(guide, "<h1>설치 전 발급 확인</h1>", '<h1>학교 설치 준비와 인수 점검</h1>')
    guide = _once(guide, "<title>설치 전 발급 확인 · Autograde</title>", "<title>학교 설치 준비와 인수 점검 · Autograde</title>")
    style = between(guide, "<style>", "</style>").removeprefix("<style>")
    updated = style + "a{display:inline-block;color:var(--blue);padding-block:10px;text-underline-offset:.25em}\n"
    def pin(css):
        return b64encode(sha256(css.encode()).digest()).decode()
    guide = _once(_once(guide, style, updated), pin(style), pin(updated))
    files["tool/START.html"] = guide.encode()
    files["tool/SHA256SUMS"] = "".join(f"{digest(body)}  {path[5:]}\n" for path, body in sorted(files.items())
                                       if path != "tool/SHA256SUMS").encode()
    raw = kit._bundle(files)
    if not check:
        intake.gate.publish(output, raw)
    _require(read_pack(output, digest(raw)) == files, ERROR)
    return dict(ok=True, release=intake.RELEASE, zip_sha256=digest(raw), zip_bytes=len(raw),
                lab_sha256=digest(lab), seat_sha256=digest(seat), intake_sha256=digest(files["tool/" + intake.NAME]),
                includes_order=False, production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    try:
        result = build(**vars(parser.parse_args()))
    except (OSError, BadZipFile, RuntimeError, KeyError, ValueError):
        parser.error(ERROR)
    print(json.dumps(result, indent=2, sort_keys=True))
