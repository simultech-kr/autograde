"""Finder entry point for the two-learner trial. No account data on the launcher pipe."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import queue
import signal
import sys
from tempfile import TemporaryDirectory
import threading

RESOURCES = Path(__file__).resolve().parent
INSTALL = RESOURCES.parents[2]
SOURCE = INSTALL / ".runtime/Autograde-Institution-Python/source"
SAMPLES = {
    "1-60.py": "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d",
    "2-100.py": "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89",
    "Autograde-Instructor-Bicycle.zip": "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a",
    "student/Autograde-Student-Bicycle.zip": "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693",
}


def check_samples(root):
    if (root.resolve(strict=True) != root or not root.is_dir() or
            {item.relative_to(root).as_posix() for item in root.rglob("*")} != {*SAMPLES, "student"}):
        raise ValueError("등록 자료와 학생 연습 파일을 확인하세요.")
    for name, digest in SAMPLES.items():
        path = root / name
        if (path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1
                or path.stat().st_size > 8 << 20 or sha256(path.read_bytes()).hexdigest() != digest):
            raise ValueError("시연용 과제가 변경되었습니다.")


def tools():
    sys.path.insert(0, str(RESOURCES))
    try:
        import faculty_live
        import live_supervisor
        import trial
    finally:
        sys.path.pop(0)
    return trial, faculty_live, live_supervisor


@contextmanager
def classroom(trial, live, temp):
    trial.verify_source(SOURCE)
    if not trial._static_profile(SOURCE) or live.IMAGE != trial.IMAGE:
        raise trial.TrialError("시연 서버와 포털의 설치 버전을 확인하세요.")
    check_samples(RESOURCES / "Samples")

    def proxy(https):
        result = trial._static_proxy(SOURCE, https)
        result.worker_count = 4
        return result

    with live.class_server(temp, source=SOURCE, proxy_factory=proxy) as room:
        yield room


def main():
    os.umask(0o077)
    trial, live, supervisor = tools()
    report = trial.report
    commands = queue.SimpleQueue()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: commands.put("finish"))
    threading.Thread(target=trial.command_reader, args=(commands,), daemon=True).start()
    failure = "설치한 앱과 함께 받은 수업 도구를 확인하세요."
    try:
        report("PROGRESS 이 Mac의 Chrome과 내장 도구를 확인합니다.")
        with live.single_session(RESOURCES / "live_entry.py"):
            trial.browser_check()
            trial.check_tools()
            report("PROGRESS 로컬 Docker와 Python 채점기를 확인합니다.")
            trial.docker_check()
            failure = "전용 수업 서버와 실습 자료를 확인하지 못했습니다. 설치 원본과 사용 권한을 확인하세요."
            report("PROGRESS 교수자와 모의 학생 두 명이 사용할 빈 수업을 만듭니다.")
            with TemporaryDirectory(prefix="faculty-") as folder:
                temp = Path(folder).resolve()
                with classroom(trial, live, temp) as room:
                    failure = "시연 창을 열 수 없습니다. Chrome을 확인한 뒤 다시 시작하세요."
                    supervisor.run(live, room, temp, commands, report)
        report("STOPPED")
        return 0
    except trial.StartupError as exc:
        report("ISSUE " + exc.issue)
        failure = str(exc)
    except (trial.TrialError, live.TrialError) as exc:
        failure = str(exc)
    except Exception:
        pass
    report("ERROR " + failure)
    return 1


if __name__ == "__main__":
    raise SystemExit(2 if sys.argv[1:] else main())
