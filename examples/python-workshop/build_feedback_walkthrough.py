"""Create a local, interactive teaching exercise from three reviewed synthetic grades."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
SIGNAL = HERE / "lessons/02-signal"
sys.path.insert(0, str(HERE.parents[1] / "src"))

from autograde.instructor_feedback import REVIEW_CSS
from autograde.instructor_responsive import RESPONSIVE_CSS
from autograde.platform_bundle import BundleStore
from autograde.submission_review import _review_source
from autograde.web_theme import THEME_CSS

# Pin only the public responses from test_python_lesson_bank, never a live class.
PINS = {
    "lesson-results.json": "f9b0203a8968fde1c10834a428c80c76d1da243886cef1686400e46258336d28",
    "negative.py": "4ddaeee656065a8f89948b8019c39bfa2c06cbf9dbcdd2d7e004fb081b6fe2c9",
    "solution.py": "25b5b989b9d6c405e07e18c8c3370e2538231c3c38cf546a36357d6476e55c4c",
}


def read(file):
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 64 * 1024:
        raise ValueError("합성 수업 자료를 확인하세요.")
    data = file.read_bytes()
    if sha256(data).hexdigest() != PINS.get(file.name):
        raise ValueError("대조한 합성 수업 결과와 다릅니다.")
    return data


def render(record):
    results = json.loads(read(record))
    if [x["score"] for x in results] != [0, 60, 100] or any(x["max_score"] != 100 for x in results):
        raise ValueError("수업 채점 기록을 확인하세요.")
    codes = [b"if True\n    print(1)\n", read(SIGNAL / "negative.py"), read(SIGNAL / "solution.py")]
    template = (HERE / "feedback-walkthrough.html").read_text(encoding="utf-8")
    template = template.replace("{{style}}", THEME_CSS + RESPONSIVE_CSS + REVIEW_CSS)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = BundleStore(root / "receipts")
        for index, (grade, code) in enumerate(zip(results, codes, strict=True), 1):
            folder = root / str(index)
            folder.mkdir()
            (folder / "main.py").write_bytes(code)
            digest = store.create_from_directory(folder, kind="submission").digest
            row = dict(source_digest=digest, feedback_state="available", public_feedback=grade)
            panel, _ = _review_source(row, store, "/offline", None)
            # Match the real receipt UI but do not offer a server-only download.
            panel = panel.replace('<a href="/offline/files/0/download" download>원본 다운로드</a>', '')
            if re.search(r'href="(?!#source-line-1")|<script|<iframe|<form|<img|/offline', panel):
                raise ValueError("오프라인 검토 범위를 벗어나는 연결이 있습니다.")
            template = template.replace("{{review" + str(index) + "}}", panel)
    script, = re.findall(r"<script>(.*?)</script>", template, flags=re.S)
    pin = base64.b64encode(sha256(script.encode()).digest()).decode("ascii")
    page = template.replace("{{script}}", pin)
    if "{{" in page or len(page.encode()) > 256 * 1024:
        raise ValueError("오프라인 시연 화면 구성을 확인하세요.")
    return page.encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        page = render(args.record)
        with args.output.open("xb") as stream:
            stream.write(page)
        print(sha256(page).hexdigest(), args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
