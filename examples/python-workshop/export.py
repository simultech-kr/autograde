"""Export the Python exercise used by the instructor web application."""

import argparse
import json
from pathlib import Path

from autograde.python_workshop import build_workshop


def main(argv=None):
    parser = argparse.ArgumentParser(description="캠퍼스 자전거 과제의 웹 등록용 자료를 만듭니다.")
    parser.add_argument("--export", required=True, type=Path, help="교수자 전용 출력 폴더")
    directory = parser.parse_args(argv).export
    workshop = build_workshop()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "starter.zip").write_bytes(workshop["starter"])
    (directory / "grading-private.zip").write_bytes(workshop["grading"])
    (directory / "assignment.json").write_text(
        json.dumps(workshop["document"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(f"{directory}에 저장했습니다. 학생에게는 starter.zip만 배포하세요.")


if __name__ == "__main__":
    main()
