"""Produce only constant shell text, with no school data interpolated."""
from hashlib import sha256
from itertools import product
from pathlib import Path
from scripts.portal_desk.commands import EDITIONS, PLATFORMS, command
from scripts.qa_files import _read, _require

ROOT = Path(__file__).resolve().parent
PIN = "c39b42f5a4b51bd5905135805fd87fa8c38357a25cac5ceb51f48396c5c3370f"


def offline_command(edition, platform):
    before = command("new", edition, platform)
    needle = f"python3.12 -ISB Start.py new --expect {edition}"
    _require(before.count(needle) == 1, "설치 준비 명령이 다릅니다.")
    return before.replace(needle, f"python3.12 -ISB Receive.py {edition} {platform}")


def commands():
    return {f"{e}-{p}": offline_command(e, p) for e, p in product(EDITIONS, PLATFORMS)}


def intake(media):
    from scripts import build_offline_order as offline
    record = offline.publish(media, media / offline.FOLDER, verify=True)
    tool = _read(media / offline.FOLDER / offline.TOOL, 128 << 10)
    _require(record["tool_sha256"] == PIN == sha256(tool).hexdigest(), offline.ERROR)
    runner = _read(ROOT / "Receive.py", 16 << 10)
    compile(runner, "Receive.py", "exec")
    return {"Receive.py": runner, "intake/Offline-Intake.pyz": tool}
