"""Replay the original first-class receipts after the busy-copy tests changed.

Only the changed input is materialized. Never import the recovered test, change
its recorded digest, or alter any files in the checkout.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_ubuntu_records as prior
from scripts.qa_files import _read, _require


NAME = "tests/unit/test_stable_retry.py"
CURRENT = "c0a0d49cf74cc91130b80a8416089b44d491610dd4c978dc95d9de49f9b94d15"
PREVIOUS = "eff20073dce4fdcbb0b928cdfdec51f2821d4d258fbe67bd843862f4a15345b6"
PATCH = "ad2831081c3095f985aeb7d58202749afd960851c32c1a6aba7287dd23f1fe6c"
ERROR = "이전 정리 시험의 소스와 변경 기록을 확인하세요."


@dataclass(frozen=True)
class ReviewInputs:
    root: Path
    previous: Path

    def __truediv__(self, name):
        return self.previous if name == NAME else self.root / name


def replay():
    root = prior.ROOT
    latest = _read(root / NAME, 65536)
    patch = _read(prior.first.ASSETS / "seat156/previous.diff", 16384)
    _require(sha256(latest).hexdigest() == CURRENT and sha256(patch).hexdigest() == PATCH, ERROR)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve(strict=True)
        historical = folder / NAME
        historical.parent.mkdir(parents=True)
        historical.write_bytes(latest)
        subprocess.run(["git", "apply", "--reverse", "--whitespace=nowarn", "-"],
                       cwd=folder, input=patch, check=True)
        _require(sha256(_read(historical, 65536)).hexdigest() == PREVIOUS, ERROR)
        try:
            prior.ROOT = ReviewInputs(root, historical)
            prior.history()
        finally:
            prior.ROOT = root
    prior.suites()
    prior.classrooms()
    prior.media()
    _require(_read(root / NAME, 65536) == latest and not folder.exists(), ERROR)
    print("이전 시험 기록과 당시 입력 대조 완료 · 임시 사본 정리 완료")


if __name__ == "__main__":
    replay()
