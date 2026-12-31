"""Collect a verified Ubuntu evaluation. Never package QA data or publish a release."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scripts.delivery_signature.verify import _require
from scripts.ide.package_linux_seat import VERSION, BASE_PIN, PAYLOAD, ROOT
from scripts.ide.seat_receipts import INCORRECT, match, verify_captures, verify_desktop
from scripts.qa_files import _cli_path, _read

probe = runpy.run_path(str(HERE / "check-python-linux-trial.py"))


def verify(identity, pin, classroom, gui, *, policy="disabled"):
    match(identity, dict(status="unsigned-trial", licenseReviewComplete=False, baseArchiveSha256=BASE_PIN,
                         extensionVersion=VERSION, payloadSha256=PAYLOAD, platform="linux-x64"))
    archive = identity["archiveSha256"]
    match(classroom, dict(synthetic=True, deployment_ready=False, installation="fresh-and-recheck",
                          status="unsigned-trial", launch="x11", archiveSha256=archive,
                          classroomSha256=pin, vsixSha256=identity["vsixSha256"], readyChecks=3))
    probe["validate_report"]({k: v for k, v in classroom["result"].items() if k != "syntheticSemesterExport"})
    match(classroom["result"], dict(syntheticSemesterExport=True))
    verify_desktop(gui, policy, version=VERSION, archive=archive, pin=pin,
                   ubuntu_image=classroom["ubuntuImage"], image=classroom["image"], client="linux-x64-x11")


def check_run(identity, pin, classroom, gui, policy):
    result = json.loads(_read(gui, 128 << 10))
    verify(identity, pin, classroom, result, policy=policy)
    verify_captures(gui.parent, result)


def start_page():
    template = _read(ROOT / "docs/guide/ubuntu-seat-0540.html", 128 << 10)
    anchor = "<h3>웹에서 발급한 코드로 연결</h3>".encode()
    _require(VERSION == "0.5.41" and template.count(b"0.5.40") == template.count(anchor) == 1
             and b"install-python-demo.sh" in template, INCORRECT)
    note = ('<p class="note">창 공유를 쓰지 않는 수업에서도 저장과 제출은 가능합니다. '
            '교수자가 공유를 요청하면 미리보기에서 해당 IDE 창을 확인하세요. '
            '직접 공유 시작을 눌러야 창이 전송됩니다. 상태 표시줄에서 언제든 중지할 수 있습니다.</p>').encode()
    return template.replace(b"0.5.40", VERSION.encode()).replace(anchor, anchor + b"\n        " + note)


def collect(kit, pin, classroom, gui, output, *, legacy_gui):
    identity = probe["inspect_inputs"](kit, pin)
    test = json.loads(_read(classroom, 128 << 10))
    check_run(identity, pin, test, gui, "disabled")
    check_run(identity, pin, test, legacy_gui, "legacy")
    guide = start_page()
    _require(output.parent.resolve(strict=True) == output.parent and ".." not in output.parts, INCORRECT)
    output.mkdir(mode=0o700)
    name = f"Autograde-Ubuntu-{VERSION}-{identity['archiveSha256'][:8]}.zip"
    probe["write_trial_zip"](kit, pin, output / name)
    with (output / "START.html").open("xb") as file:
        file.write(guide)
    _require(_read(output / "START.html", 128 << 10) == guide, INCORRECT)
    hashes = {n: probe["sha"](output / n) for n in [name, "START.html"]}
    delivered, sums_pin, _ = probe["inspect_delivery"](output / name, hashes[name])
    _require((delivered, sums_pin) == (identity, pin), INCORRECT)
    manifest = "".join(f"{h}  {n}\n" for n, h in hashes.items()).encode()
    with (output / "SHA256SUMS").open("xb") as file:
        file.write(manifest)
    _require(_read(output / "SHA256SUMS", 4096) == manifest, INCORRECT)
    return dict(production_approved=False, files=hashes, checksums_sha256=sha256(manifest).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("kit", "classroom", "gui", "legacy-gui", "output"):
        parser.add_argument("--" + arg, type=_cli_path, required=True)
    parser.add_argument("--pin", required=True, help="Trusted SHA-256 of the local installation kit manifest")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = collect(**vars(args))
    except (ValueError, TypeError, AttributeError, KeyError, OSError) as exc:
        parser.error(f"배포 폴더 생성을 중지했습니다. 설치본 지문, 시험 결과와 새 출력 경로를 확인하세요. ({type(exc).__name__})")
    print(json.dumps(result, sort_keys=True))
