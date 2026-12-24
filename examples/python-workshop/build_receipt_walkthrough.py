"""Build a self-contained Korean walkthrough from reviewed synthetic classroom screens."""
import argparse
import base64
import hashlib
from pathlib import Path
import re


SCENES = ("student-queued", "faculty-queued", "student-after-deadline", "student-published")
CAPTURES = tuple(f"{scene}-{width}" for scene in SCENES for width in (1280, 360)) + ("faculty-class",)
LESSON_CAPTURES = ("selection", "precheck", "partial", "fixed")


def render(folder: Path, expected: str, *, lesson=False) -> bytes:
    if folder.is_symlink() or not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValueError("검토한 합성 수업 화면 폴더와 검사값을 확인하세요.")
    manifest, images = [], {}
    for key in sorted(LESSON_CAPTURES if lesson else CAPTURES):
        path = folder / f"{key}.png"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 << 20:
            raise ValueError(f"시연 화면을 확인하세요. {path.name}")
        data = path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"PNG 화면이 필요합니다. {path.name}")
        manifest.append(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")
        images[key] = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    if hashlib.sha256("".join(manifest).encode()).hexdigest() != expected:
        raise ValueError("검토한 화면과 다릅니다. 합성 학생의 시험 기록만 사용하세요.")
    filename = "lesson-walkthrough.html" if lesson else "receipt-walkthrough.html"
    template = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    # Only transcribe the counts from the exact reviewed frame. They change
    # between runs, even on the same machine and with the same cohort.
    counts = ""
    if "148792a892b5c8d652552ea6151369680c866b9b8f7c7cfcce466905ca089ea0  faculty-class.png\n" in manifest:
        counts = '<p class="transcript">대기 29건 · 채점 중 3건 · 완료 8건</p>'
    template = template.replace("{{class-counts}}", counts)
    for key, url in images.items():
        marker = "{{" + key + "}}"
        if template.count(marker) != 1:
            raise ValueError("시연 HTML의 캡처 목록을 확인하세요.")
        template = template.replace(marker, url)
    script, = re.findall(r"<script>(.*?)</script>", template, flags=re.S)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    return template.replace("{{script}}", digest).encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lesson", action="store_true", help="Build the instructor's four-step Python workshop tour")
    options = parser.parse_args()
    try:
        page = render(options.screenshots, options.manifest_sha256, lesson=options.lesson)
        with options.output.open("xb") as stream:
            stream.write(page)
        print(hashlib.sha256(page).hexdigest(), options.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
