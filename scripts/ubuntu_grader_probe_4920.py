"""Run a fixed pair of synthetic answers per worker. Only staged by Ubuntu-Lab.pyz."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import time


# The operator sees only these local classifications, never a raw exception.
REASONS = {
    "sandbox_create_failed": "격리 공간 생성 실패",
    "fixed_stdio_execution_failed": "격리 실행 실패 · 실행 제한과 Docker 종료 기록 확인",
    "fixed_stdio_budget_exhausted": "답안 처리 시간 초과",
    "sandbox_cleanup_failed": "격리 공간 정리 실패",
    "mismatch": "예제 점수 또는 평가 항목 불일치",
    "other": "채점기 상태 및 임시 폴더 확인 필요",
}


def probe(count, exercise, grading_error, image):
    if type(count) is not int or count not in (1, 2, 4, 8):
        raise ValueError("동시 점검 수를 확인하세요.")
    barrier = Barrier(count, timeout=20)

    def pair(_):
        try:
            with TemporaryDirectory(dir=Path.cwd()) as scratch:
                barrier.wait()
                return "ok" if exercise(Path(scratch), "docker", image) is True else "mismatch"
        except grading_error as exc:
            return exc.code if exc.code in REASONS else "other"
        except Exception:
            return "other"

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=count) as pool:
        results = Counter(pool.map(pair, range(count)))
    print(f"채점기 동시 점검 · {results['ok']}/{count}개 정상 · {time.monotonic() - started:.1f}초")
    for code, reason in REASONS.items():
        if results[code]:
            print(f"{reason} ({code}) · {results[code]}개")
    return results["ok"] == count


def main():
    import os
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.platform == "linux" and os.geteuid() and len(sys.argv) == 2
            and os.environ.get("DOCKER_HOST", "").startswith("unix:///")
            and Path.cwd() == Path(__file__).resolve().parent and Path.cwd().stat().st_mode & 0o077 == 0):
        return 1
    sys.path.insert(0, str(Path.cwd()))
    from autograde.operations_python import _exercise, InfrastructureGradingError
    from autograde.platform_runner_image import RunnerImageAvailabilityChecker, RunnerImageAvailabilityError
    pin = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
    image = "docker.io/library/autograde-kit-python-312-" + pin[:16] + "@sha256:" + pin
    try:
        RunnerImageAvailabilityChecker(runtime="docker").check(image)
    except RunnerImageAvailabilityError:
        print("로컬의 승인된 채점 이미지와 Docker 권한을 확인하세요. 이 명령은 이미지를 등록하지 않습니다.")
        return 1
    return 0 if probe(int(sys.argv[1]), _exercise, InfrastructureGradingError, image) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit("채점기 점검이 중단됐습니다. 시험 장비의 임시 저장소와 설치 원본을 확인하세요.")
