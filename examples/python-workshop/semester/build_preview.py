"""Build a private, single-file instructor rehearsal. No server, package downloads or student data."""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from build_semester import reviewed, verified_page
from autograde.python_semester import STEPS


def render(template: Path) -> bytes:
    return render_page(preview_data(verified_page(template)), "preview")


def preview_data(trusted: bytes) -> dict:
    # Only the verified offline runtime, worker bridge and notices are reused.
    # The private data in this file must not enter any student export path.
    tag = b'<script type="application/json" id="data">'
    runtime = json.loads(trusted.split(tag, 1)[1].split(b"</script>", 1)[0])
    data = {key: runtime[key] for key in ("bridge", "worker", "assets", "version", "pyodide", "notices")}
    data["lessons"] = []
    for key, topic in STEPS.items():
        item = reviewed(key)
        title, task = item["README.md"].strip().split("\n", 1)
        data["lessons"].append({
            "key": key, "topic": topic, "title": title.removeprefix("# "), "task": task.strip(),
            "tests": item["tests.json"]["tests"],
            **{role: item[role + ".py"] for role in ("negative", "starter", "solution")},
        })
    return data


def render_page(data: dict, edition: str) -> bytes:
    if edition not in {"preview", "classroom"}:
        raise ValueError("Unknown faculty edition")
    page = (ROOT / (edition + ".html")).read_text(encoding="utf-8")
    if edition == "classroom":
        page = page.replace("@AUTHOR@", (ROOT / "author.html").read_text(encoding="utf-8"))
    bridge = data["bridge"]
    if not (bridge.startswith("<script>") and bridge.endswith("</script>")):
        raise ValueError("Python 실행 환경을 확인하세요.")
    body = bridge.removeprefix("<script>").removesuffix("</script>").encode()
    page = page.replace("@BRIDGE_HASH@", base64.b64encode(sha256(body).digest()).decode())
    for tag, suffix in (("SCRIPT", "js"), ("STYLE", "css")):
        content = (ROOT / (edition + "." + suffix)).read_text(encoding="utf-8")
        if suffix == "js":
            modules = {"description":"class_description", "review":"class_review",
                       "grade":"class_grade", "runner":"class_runner"}
            if edition == "classroom":
                modules.update(runner="author_runner", archive="author_archive", reader="author_read",
                               author="author", assessment="author_assessment")
            for key, source in modules.items():
                marker = "/* @" + key.upper() + "@ */"
                if content.count(marker) != 1:
                    raise ValueError("Missing shared classroom function " + key)
                if source in {"author_assessment", "author_archive", "author_read"}:
                    from importlib.resources import files
                    directory = files("autograde").joinpath("workshops", "faculty")
                else:
                    directory = ROOT
                shared = (directory / (source + ".js")).read_text(encoding="utf-8")
                content = content.replace(marker, shared.removesuffix("\n"))
        elif edition == "classroom":
            content = (ROOT / "preview.css").read_text(encoding="utf-8") + "\n" + content
            content += "\n" + (ROOT / "author.css").read_text(encoding="utf-8")
        pin = base64.b64encode(sha256(content.encode()).digest()).decode()
        page = page.replace("@" + tag + "_HASH@", pin).replace("@" + tag + "@", content)
    if page.count("@DATA@") != 1:
        raise ValueError("교수자 시연 화면을 확인하세요.")
    contents = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return page.replace("@DATA@", contents).encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    page = render(args.template)
    with args.out.open("xb") as output:
        output.write(page)
    print("교수자 전용 · 정답과 비공개 테스트 포함", sha256(page).hexdigest())
