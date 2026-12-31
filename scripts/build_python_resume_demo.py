"""Build a private, offline instructor tour from synthetic HTTPS acceptance captures."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import build_portal_field as field
    from python_bicycle_handout import runtime
finally:
    sys.path.remove(str(HERE))

VIEW = HERE / "faculty_tryout"
SOURCE = HERE.parent / "src/autograde/workshops/python_bicycle/instructor/partial.py"
SOURCE_PIN = "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d"
# Only the individually reviewed, synthetic class may be included. Never
# discover files by walking a directory that may include an answer key.
CAPTURES = {
    "first-grade": "ffd0a8e0e76e36dfa4081e339ce43dbfcad9fd47262de3ea1902767fe59a4237",
    "restore-desktop": "ebcb5629a3994c501b1dd6e8bf6982569a76bc718a720c9bb5af00461942d679",
    "restored-editor": "acb1e39d9b01ecf2f600aec61a3d7b4c161ccc9ba33c8503aa0bf3e53808a9d0",
    "restored-grade": "1a68f6930cff7e12462fdbf2def8bbf80070a2404306afe3fbe90939c8410757",
    "latest-grade": "30e477919e69e4e9c25483d68267a6f1fa1455bdc12ab2c10a421a4e73bce2a0",
    "latest-editor": "b222a7c0529fb633e3c5d73aa23d0f2d3f7e737a51fec67621ef819d37134043",
}


def reviewed(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1 << 20:
        raise ValueError(f"시연 입력 파일을 확인하세요. {path.name}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"검토한 시연 파일과 다릅니다. {path.name}")
    return raw


def build(lab, screens, output, *, isolated=False):
    if output.suffix != ".html" or os.path.lexists(output) or not output.parent.is_dir():
        raise ValueError("기존 폴더에서 새 HTML 경로를 선택하세요.")
    images = {name: "data:image/png;base64," + b64encode(reviewed(screens / (name + ".png"), pin)).decode()
              for name, pin in CAPTURES.items()}
    data = runtime(lab)
    data["initial"] = reviewed(SOURCE, SOURCE_PIN).decode()
    data["screens"] = images
    runner = reviewed(field.RUNNER, field.RUNNER_HASH).decode()
    if isolated:
        # Keep historical editions reproducible. A new tour starts a fresh
        # Python interpreter for each public example, just like the server.
        scheduler = reviewed(field.RUNNER.with_name("case_runner.js"),
                             "ad088c651dcc29566a1faf6b7ef62455a14e51deda10eaebebbc4b62c1421064").decode()
        frame, marker, _ = runner.partition("async function simulate(")
        if not marker or frame.count("function runBatch(") != 1:
            raise ValueError("Python 실행기 구성을 확인하세요.")
        runner = frame.replace("function runBatch(", "function runOneInput(") + scheduler
    style = field._text(VIEW / "resume.css")
    code = '"use strict";\n' + runner + "\n" + field._text(VIEW / "resume.js")
    bridge = data["bridge"]
    if not bridge.startswith("<script>") or not bridge.endswith("</script>"):
        raise ValueError("Python 실행 프레임을 확인하세요.")
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; img-src data:; "
           f"style-src {field._pin(style)}; script-src {field._pin(code)} {field._pin(bridge[8:-9])} "
           "'wasm-unsafe-eval'; frame-src 'self'; worker-src blob:")
    page = field._text(VIEW / "resume.html")
    for name, value in (("POLICY", csp), ("STYLE", style), ("CODE", code), ("RUNTIME", field._json(data))):
        token = "@@" + name + "@@"
        if page.count(token) != 1:
            raise ValueError(name)
        page = page.replace(token, value)
    raw = page.encode()
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "demo.html"
        staged.write_bytes(raw)
        os.link(staged, output)
    return sha256(raw).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("lab", "screens", "output"):
        cli.add_argument("--" + key, type=Path, required=True)
    cli.add_argument("--isolated", action="store_true", help="공개 예제마다 Python을 새로 시작합니다.")
    options = cli.parse_args()
    try:
        print(build(**vars(options)), options.output.name)
    except (ValueError, OSError, KeyError) as exc:
        cli.error(str(exc))
