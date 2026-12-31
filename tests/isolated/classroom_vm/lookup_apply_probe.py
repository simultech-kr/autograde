"""Observe a synthetic VM's guided switch without logging command arguments or child output."""
import json
from pathlib import Path
import re
import threading
from time import monotonic


def category(message):
    for prefix, label in (("설치 검증 또는 전환에 실패", "maintain"),
                          ("실행 상태 또는 백업", "deploy"),
                          ("파기 이력 또는 백업", "operations"),
                          ("기록을 확인할 수 없", "record"),
                          ("백업한 서버와 현재", "plan"),
                          ("준비 기록이", "digest"),
                          ("백업 이후 수업", "data"),
                          ("설치·경로·권한", "prerequisites")):
        if isinstance(message, str) and message.startswith(prefix):
            return label
    return "other"


def _logs(folder):
    # This private offline npm cache belongs only to the disposable VM.
    return {p for p in folder.glob("*-debug-*.log") if not p.is_symlink() and p.is_file()}


def npm_status(path):
    from receipt_amd64_probe import CLUES
    with path.open("rb") as inp:
        data = inp.read(2 << 20)
    task = next((k for k in ("ci", "run build", "install", "start") if b"title npm " + k.encode() in data), "other")
    code = re.search(rb"\bverbose exit (-?[0-9]{1,3})\b", data)
    return dict(task=task, status=int(code[1]) if code else None,
                indicators=[k for k, needle in CLUES.items() if needle in data])


def observe(call, command, *, root, **kwargs):
    """Call the original unmodified CLI once with its original timeout and environment."""
    from receipt_amd64_probe import build_state, explain
    stop = threading.Event()
    start = monotonic()
    events = []
    cache = Path(kwargs["env"]["npm_config_cache"]) / "_logs"
    old = _logs(cache)
    probes = ("run/upgrade.json", ".venv/bin/python", "source/web/node_modules/next/package.json",
              "source/web/.next/BUILD_ID")

    def watch():
        last = None
        while not stop.is_set():
            try:
                state = [[(root / name).is_file() for name in probes], build_state(root)]
                if state != last and len(events) < 40:
                    events.append([round(monotonic() - start), *state])
                    last = state
            except OSError:
                pass
            stop.wait(2)

    worker = threading.Thread(target=watch, daemon=True)
    worker.start()
    try:
        child = call(command, **kwargs)
    finally:
        stop.set()
        worker.join(5)
    info = dict(seconds=round(monotonic()-start), events=events, status=child.returncode)
    if child.returncode:
        try:
            info["stage"] = category(json.loads(child.stderr)["message"])
            info["observations"] = explain(child, root)
            info["npm"] = [npm_status(p) for p in sorted(_logs(cache)-old)[-8:]]
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            info["diagnostic_incomplete"] = True
    print("QA guided apply " + json.dumps(info, sort_keys=True), flush=True)
    return child
