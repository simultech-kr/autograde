"""Install a separate developer rehearsal on this Mac, without updating the institutional distribution."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import platform
import shutil
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "deploy")]
import prepare_faculty_live as host
from deploy import BATCH_GUIDANCE_FILES, FOLLOWUP_FILES
del sys.path[:2]

BOOT = "피드백 수업 시작.command"
LESSON = "faculty_feedback_live.py"
PRACTICE = {"web/src/features/student/" + name for name in (
    "StudentPortal.tsx", "StudentScores.tsx", "SubmissionGuidance.tsx", "PythonSubmission.tsx",
    "PracticeLaunch.tsx", "PracticeEditor.tsx", "practiceEditor.module.css",
)}


def prepare(delivery, target, offline_path):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 사용자 계정과 Python 3.12가 필요합니다.")
    if (not target.parent.is_dir() or target.exists() or target.is_symlink()
            or target.resolve().is_relative_to(delivery.resolve())):
        raise ValueError("기존 설치 및 원본 배포 폴더 밖에 새 경로를 지정하세요.")
    launch = host.launcher().replace(".live/faculty_live.py", ".live/" + LESSON)
    with TemporaryDirectory(dir=target.parent, prefix=".feedback-") as tmp:
        run = Path(tmp).resolve() / "lesson"
        runtime = run / ".live"
        runtime.mkdir(parents=True, mode=0o700)
        root, kit = host.unpack(delivery, runtime)
        # This copy is exclusively for rehearsal. No stale release manifest,
        # installable wheel or deployment command should describe it as .14.
        (root / ".autograde-source-manifest.json").unlink()
        for wheel in (root / "release").glob("*.whl"):
            wheel.unlink()
        inputs = BATCH_GUIDANCE_FILES | FOLLOWUP_FILES | PRACTICE | {"web/src/features/results/caseInsights.module.css"}
        files = {HERE.parent / item: root / item for item in inputs}
        files.update({HERE / "faculty_live.py": runtime / "faculty_live.py",
                      HERE / "faculty_review.py": runtime / "faculty_review.py",
                      HERE / LESSON: runtime / LESSON,
                      HERE / "faculty_tryout/feedback-desk.html": runtime / "live-desk.html"})
        digest = []
        for src, dest in sorted(files.items()):
            if src.is_symlink() or not src.resolve(strict=True).is_relative_to(HERE.parent):
                raise ValueError("시연 소스 위치를 확인하세요.")
            shutil.copyfile(src, dest)
            digest.append(sha256(dest.read_bytes()).hexdigest() + "  " + str(dest.relative_to(runtime)))
        (runtime / "preview-inputs.sha256").write_text("\n".join(digest) + "\n", encoding="utf-8")
        host.web_build(root, kit, offline_path)
        start = run / BOOT
        start.write_text(launch, encoding="utf-8")
        start.chmod(0o700)
        host.check_start(start)
        if target.exists() or target.is_symlink():
            raise ValueError("설치 경로가 이미 사용 중입니다.")
        run.rename(target)
    print("이 Mac에서만 쓰는 실행 파일 ·", target / BOOT)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--delivery", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--offline", type=Path)
    args = parser.parse_args()
    prepare(args.delivery, args.output, args.offline)
