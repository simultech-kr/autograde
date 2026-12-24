"""Synthetic macOS shared-seat rotation against a disposable Python class.

Run from a checkout with a packaged macOS app and a local fixed-stdio image.
This exercises the bundle's supervisor and extension client via its own Node.
No graphical IDE, personal seat, discovery profile or real student is used.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile

import demo_python_class as demo


def check_rotation(app, image):
    resources = app.resolve(strict=True) / "Contents/Resources"
    command = [resources / "runtime/bin/node", Path(__file__).resolve().parent / "ide/check-macos-shared-rotation.mjs",
               "supervisor", resources]
    if sys.platform != "darwin" or not app.name.endswith(".app") or not command[0].is_file():
        raise ValueError("Run on macOS and pass the built Autograde IDE.app")
    with demo.classroom(image) as (web, api, key, teacher, pins, admin, _):
        instructor = demo.Browser(web, "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode())
        demo.publish_reference(api.facade.content_service, key)
        assignment = demo.publish(instructor, f"/courses/{key}/instructor", key, admin)
        root = Path(tempfile.mkdtemp(prefix="agrot-", dir="/private/tmp"))
        seat = root / "seat"
        export = root / "synthetic-export.py"
        export.write_bytes(b"# External export\n")
        samples = {student: secrets.token_hex(16) for student in ("990001", "990002")}
        steps = (("990001", False, "normal"), ("990002", False, "kill-launcher"),
                 ("990001", True, "kill-child"), ("990002", True, "normal"))
        try:
            for student, restoring, stop in steps:
                payload = dict(origin=api.public_base_url, assignment=assignment, student=student, sample=samples[student],
                               scratch=str(root), claim=demo.claim(web, key, student, pins[student], assignment),
                               restoring=restoring, stop=stop)
                process = subprocess.run(command, env={"HOME": str(root), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
                                         cwd=root, input=json.dumps(payload), text=True, stdout=subprocess.PIPE, timeout=85)
                current = seat / "current"
                lock = seat / ".autograde-shared-lock.json"
                if stop == "kill-launcher":
                    demo.require(process.returncode == -signal.SIGKILL, "expected an interrupted launcher")
                    demo.require(lock.is_file() and (current / ".autograde-auth-used").is_file()
                                 and (current / "tmp/rotation-ok").read_text() == "verified"
                                 and (current / "workspace" / student / "assignment/main.py").is_file(),
                                 "interrupted seat should require recovery")
                else:
                    process.check_returncode()
                    receipt = json.loads(process.stdout)
                    demo.require(not current.exists() and not lock.exists() and receipt["exit"] == stop, "seat cleanup")
                demo.require(export.read_bytes() == b"# External export\n", "external export changed during cleanup")
            markers = list(seat.iterdir())
            demo.require(len(markers) == 1 and re.fullmatch(r"\.autograde-recovered-[0-9a-f]{24}\.json", markers[0].name)
                         and set(json.loads(markers[0].read_text())) == {"schema", "sessionId", "recoveringPid", "claimId"},
                         "unexpected data left in the synthetic seat")
            return dict(platform="macOS", extension=receipt["extension"], client="bundled-node", graphical=False,
                        synthetic=True, students=2, fresh_claims=4, saved_versions_each=2, restored_latest_each=True,
                        duplicate_launch_blocked=True, same_session_account_switch_blocked=True,
                        cold_material_downloads=4, clean_exits=2, interrupted_launcher_recovered=True,
                        killed_client_cleaned=True, export_preserved=True)
        finally:
            # Do not touch an active or ambiguous lease even in this isolated test.
            if not (seat / "current").exists() and not (seat / ".autograde-shared-lock.json").exists():
                shutil.rmtree(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--image", required=True, help="Approved fixed-stdio Docker image with SHA-256 digest")
    args = parser.parse_args()
    print(json.dumps(check_rotation(args.app, args.image), sort_keys=True))
