"""Verify first-class receipts without checking out an old portal or building a VM."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_build_records as build
from scripts.qa_files import _read, _require

# Pin both ends. The reconstructed inputs are only ever read as bytes.
PATCH = "b5c2edeb2501bf773db27b9595fd4521003dc1758c2a2ded976e34219cad872d"
FILES = {
    "tests/isolated/classroom_vm/accounts.py": (
        "2d451a5fe018280b2dc876d49a475c9c0d50172b13bc0454a9e569318d74f997",
        "7942821bf5135527f63054b7ea35e12963894ff226a4bcb2751cf38018c90c50"),
    "src/autograde/instructor_web.py": (
        "2f7d04a081f55b4c0f1d4bbda9bcc81e237d82e4b85fa286afd011f9482eca2d",
        "a1046823c4e59a74c2d4c41d7751a5628bfafe3453f2eb2d77dc8e10adbbb914"),
    "src/autograde/platform_http.py": (
        "b95f8770ea502982e6141c64cd4e93bcee5a6bd9712f4becb7c3d67b122f4753",
        "d392401a24368301523b27bd09f6e135a103c2692f3c8ec01a583fcf0b4ce64b"),
}
ERROR = "교실 경로 변경 전후의 소스와 조회 기록이 일치하지 않습니다."


@dataclass(frozen=True)
class ReviewInputs:
    root: Path
    previous: Path

    def __truediv__(self, name):
        return (self.previous if name in FILES else self.root) / name


def replay():
    root = build.prior.ROOT
    delta = _read(build.prior.first.ASSETS / "seat157/previous.diff", 16384)
    _require(sha256(delta).hexdigest() == PATCH, ERROR)
    with TemporaryDirectory() as tmp:
        stage = Path(tmp).resolve(strict=True)
        for name, (current, _) in FILES.items():
            data = _read(root / name, 1 << 20)
            _require(sha256(data).hexdigest() == current, ERROR)
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            (stage / name).write_bytes(data)
        subprocess.run(["git", "apply", "--reverse", "--whitespace=nowarn", "-"],
                       cwd=stage, input=delta, check=True)
        for name, (_, historical) in FILES.items():
            _require(sha256(_read(stage / name, 1 << 20)).hexdigest() == historical, ERROR)
        try:
            build.prior.ROOT = ReviewInputs(root, stage)
            build.replay()
        finally:
            build.prior.ROOT = root
    _require(not stage.exists(), ERROR)
    for name, (current, _) in FILES.items():
        _require(sha256(_read(root / name, 1 << 20)).hexdigest() == current, ERROR)


if __name__ == "__main__":
    replay()
