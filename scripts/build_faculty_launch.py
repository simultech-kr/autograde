"""Build the local presenter page next to a verified classroom evaluation set."""
import argparse
from base64 import b64encode
from hashlib import file_digest, sha256
from html import escape
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_feedback_receipt as receipt
    from scripts import institution_feedback_release as delivery
    from scripts import prepare_offline_classroom as offline
finally:
    sys.path.pop(0)

RELEASE = delivery.GUIDED
PAGE = f"Autograde-Python-Show-{RELEASE}.html"
KIT = f"Autograde-Python-Classroom-{RELEASE}"
REVIEW = f"Autograde-Python-{RELEASE}-review-v2"
RECEIPT = f"Autograde-Python-Verify-{RELEASE}"
REVIEW_PIN = "9e1a8d3d6396642f8033ef9694816fbb9841691415108c8bb569c3d9da5661b1"
RECEIPT_PIN = "d1236ba027b777b439cb2455326f0286c5f95befe06ff2235ad29fd83ae09bab"
TASKS = (
    ("오답 원인 찾기", "같은 테스트에서 실패한 세 학생의 계산 과정을 설명했나요?"),
    ("힌트 공개 범위", "A와 B에게만 힌트를 보내고 C에게는 보이지 않는지 확인했나요?"),
    ("입력 비교와 재제출", "A가 입력 두 개를 비교하고 수정한 답안을 다시 제출했나요?"),
    ("변화와 대기 확인", "A의 코드와 점수 변화를 확인하고 재제출을 기다리는 B를 찾았나요?"),
)
STATUS = {"solo": "혼자 완료", "help": "도움 필요", "stop": "중단"}


def _review(folder):
    # Validate the complete navigation tree, including referenced notice files.
    raw = offline.local(folder / "SHA256SUMS", 128 << 10)
    if sha256(raw).hexdigest() != REVIEW_PIN:
        raise ValueError("기관 검토 자료의 버전을 확인하세요.")
    for line in raw.decode("ascii").splitlines():
        expected, name = line.split("  ", 1)
        with offline._input(folder / name, 16 << 20) as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"기관 검토 자료가 달라졌습니다. {name}")


def verify(folder):
    if folder.resolve(strict=True) != folder.absolute():
        raise ValueError("실제 배포 폴더 경로를 지정하세요.")
    delivery.verify(folder / KIT, release=RELEASE)
    _review(folder / REVIEW)
    result = receipt.prepare(folder, folder / RECEIPT, release=RELEASE, check=True)
    if result["sha256sums"] != RECEIPT_PIN or result["release"] != RELEASE:
        raise ValueError("해당 판의 배포 검증 도구를 확인하세요.")


def _form():
    for number, (title, text) in enumerate(TASKS, 1):
        choices = "".join(f'<label><input type="radio" name="step{number}" value="{value}">'
                          f'<span>{escape(label)}</span></label>' for value, label in STATUS.items())
        yield (f'<fieldset><legend><strong>{escape(title)}</strong>{escape(text)}</legend>'
               f'<div class="options">{choices}</div></fieldset>')


def render(*, portable=False):
    source = HERE / "faculty_tryout"
    text = (source / "presenter.html").read_text("utf-8")
    panel = "presenter-travel.html" if portable else "presenter-operations.html"
    text = text.replace("@@OPERATIONS@@", (source / panel).read_text("utf-8").rstrip("\n"))
    text = text.replace("@@KIT@@/", "" if portable else KIT + "/")
    locations = {} if portable else {"REVIEW": REVIEW, "RECEIPT": RECEIPT}
    for key, value in {**locations, "RELEASE": RELEASE,
                       "FORM": "\n".join(_form())}.items():
        text = text.replace(f"@@{key}@@", value)
    for suffix in ("js", "css"):
        body = (source / f"presenter.{suffix}").read_text("utf-8")
        pin = b64encode(sha256(body.encode()).digest()).decode()
        text = text.replace(f"@@{suffix}@@", body).replace(f"@@{suffix}_pin@@", "sha256-" + pin)
    if "@@" in text:
        raise ValueError("시연 화면의 치환되지 않은 항목을 확인하세요.")
    return text.encode()


def build(folder, *, check):
    verify(folder)
    target = folder / PAGE
    data = render()
    if check:
        if offline.local(target, len(data)) != data:
            raise ValueError("기존 시연 화면과 제작 원본이 다릅니다.")
    else:
        with TemporaryDirectory(dir=folder) as stage:
            path = Path(stage) / PAGE
            path.write_bytes(data)
            path.chmod(0o600)
            os.link(path, target)
    return dict(page=target.name, release=RELEASE, sha256=sha256(data).hexdigest(),
                production_approved=False, signed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--artifacts", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    try:
        print(json.dumps(build(Path(os.path.abspath(opts.artifacts)), check=opts.check)))
    except (ValueError, OSError, offline.Stop) as exc:
        parser.error(str(exc))
