"""Read-only preflight of a complete semester evaluation handoff before separating recipients."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from instructor_release_handoff import _entry
from semester_delivery import LOCAL, NEXT, RELEASE, RELEASES, regular

# Kept outside the supplied files. This checks the prepared trial, not publisher identity.
PINS = {
    "delivery.json": "2a14948bc9d93ab128424123c825e81a98f8cf5017066b64d4613b1043ac88dc",
    "VERIFY.html": "fba0c45bf63339e0d7ad2f7dbc4c1b6e0f269dbc5f0d49c481a67309d0c527e8",
    "Autograde-Verify.pyz": "3a62ac40d5bd072083c98f8f8736613bcbb1e18dfd6bde1432449d4db08877ca",
}
PINS19 = {
    "delivery.json": "2fb583f048c5f2083847b9dbd9df8c41cbe6a09170a331c8f084ceaf2a49161c",
    "VERIFY.html": "68baa90fa02522c09e4168458099f1cf8a3258a7809eb11f43f03cdb032d7df6",
    "Autograde-Verify.pyz": "4bb4d8caea4866a7ac8adcae4766f52f31b62620ff8f21a346645c6ae0d404eb",
}
PINS20 = {
    "delivery.json": "1c251cffcd4d5608e356efa61cfd464863f1d78e2c9769b6dd5cdfe29e84a5a2",
    "VERIFY.html": "6a4b2e170a930bc7443a7ed945097089f375d314fd1d3a87832384a359fab49d",
    "Autograde-Verify.pyz": "c3ed7849037027c905001728c4d4b81be35105e12d02dadf4787dc5431c41c84",
}
COUNTS = {"instructor": 4, "student": 10, "institution": 1}


def _exact(path, names):
    if path.resolve(strict=True) != path or not path.is_dir() or {f.name for f in path.iterdir()} != set(names):
        raise ValueError(f"{path.name} 폴더에 누락되거나 추가된 파일 또는 링크가 있습니다.")


def pins_for(release):
    if release not in RELEASES:
        raise ValueError("검토한 버전을 지정하세요.")
    return {RELEASE: PINS, NEXT: PINS19, LOCAL: PINS20}[release]


def check(folder: Path, *, release=RELEASE):
    pins = pins_for(release)
    folder = folder.absolute()
    _exact(folder, {*COUNTS, "verification"})
    verify = folder / "verification"
    _exact(verify, pins)
    tools = {}
    for name, digest in pins.items():
        with regular(verify / name) as (stream, size):
            data = stream.read((1 << 20) + 1)
        if not 0 < size == len(data) <= 1 << 20 or sha256(data).hexdigest() != digest:
            raise ValueError(f"검증 도구가 검토본과 다릅니다. {name}")
        tools[name] = data
    # Parse only the independently pinned local manifest. Do not run any supplied program.
    manifest = json.loads(tools["delivery.json"])
    rows = manifest["artifacts"]
    if manifest["production_approved"] is not False or Counter(r["audience"] for r in rows) != COUNTS:
        raise ValueError("수령 대상과 평가판 버전을 확인하세요.")
    for role in COUNTS:
        items = [r for r in rows if r["audience"] == role]
        _exact(folder / role, [r["name"] for r in items])
        for row in items:
            name = row["name"]
            if row != _entry(name, role, folder / role / name, release=release):
                raise ValueError(f"크기 또는 내용이 달라졌습니다. {role}/{name}")
    return dict(release=release, production_approved=False, counts=COUNTS, tools=len(tools))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--release", choices=RELEASES, default=RELEASE)
    args = parser.parse_args()
    try:
        check(args.folder, release=args.release)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"전달 보류 · {exc}\n")
    print(f"{args.release} 평가본 일치 · 교수자 4개 · 학생 10개 · 기관 1개 · 검증 도구 3개")
    print("학생에게는 student 폴더에서 해당 회차 ZIP 한 개만 전달하세요. 발급자 서명은 별도 확인이 필요합니다.")
