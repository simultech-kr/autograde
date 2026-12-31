"""Collect the two verified local rehearsal kits. Never creates a signed release."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_python_opening_update as opening
from scripts import prepare_python_rehearsal as presenter

KITS = {
    "standard": presenter.REHEARSAL_SERVER,
    "google": "0e864e5a013179010ab4dd681af4949bd01678dd66026c8f510a00afd880d350",
}
README = f"""# {presenter.PORTABLE_RELEASE} · 내부 시연 검증용

두 파일은 검수 Mac의 임시 서버에 새로 설치해 시험했습니다. 학생 또는 기관에 배포하지 마세요.
기존 기관 설치판의 서명이나 승인 기록을 이 파일에 적용할 수 없습니다.

- 표준판 `standard.tar.gz`는 Mac 시연 준비에 사용합니다.
- Google 선택판 `google.tar.gz`는 같은 수업 시험을 수행했습니다. 실제 외부 계정으로 인증하지 않았습니다.
- `fresh-install.json`은 각 판의 합성 학생 수와 제출 건수, 최신 답안 복원 건수, 요청부터 점수 표시까지의 95백분위 시간(초)을 기록합니다.
- 이 폴더에서 `shasum -a 256 -c SHA256SUMS`로 파일의 변경 여부를 검사할 수 있습니다.

검증 범위는 Apple Silicon Mac에서의 신규 설치입니다. 기존 기관 서버 갱신, 실사용자 평가, 사용 조건 검토와 정식 배포 승인 절차는 별도로 진행합니다.
"""


def collect(inputs):
    files = {"README.md": README.encode()}
    results = []
    for edition in opening.EDITIONS:
        filename = f"{edition}.tar.gz"
        payload = opening.update._read(inputs / filename, 16 << 20)
        if sha256(payload).hexdigest() != KITS[edition]:
            raise ValueError(f"{edition} 시연 서버의 SHA-256이 다릅니다.")
        report = json.loads(opening.update._read(inputs / f"verify-{edition}.json", 1 << 20))
        results.append(opening.verified_summary(report, edition, KITS[edition]))
        files[filename] = payload
    summary = {"rehearsal": presenter.PORTABLE_RELEASE, "production_approved": False, "runs": results}
    files["fresh-install.json"] = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {key}\n" for key, data in sorted(files.items())
    ).encode()
    return files


def build(inputs, dest, *, check=False):
    files = collect(inputs)
    if dest.resolve() != dest:
        raise ValueError("검수 결과를 저장할 실제 절대 경로를 지정하세요.")
    if check:
        if {entry.name for entry in dest.iterdir()} != set(files):
            raise ValueError("검수 폴더의 파일 목록이 다릅니다.")
        for key, value in files.items():
            if opening.update._read(dest / key, 16 << 20) != value:
                raise ValueError(f"검수 파일의 내용이 다릅니다. {key}")
    else:
        dest.mkdir(mode=0o700)
        for key, value in files.items():
            with (dest / key).open("xb") as stream:
                stream.write(value)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    try:
        build(opts.inputs.absolute(), opts.output.absolute(), check=opts.check)
    except (OSError, KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        parser.exit(1, f"시연 검수 중단 · {exc}\n")
    print("내부 시연 검수 완료 · 표준판과 Google 선택판 · 기관 배포 승인 전")
