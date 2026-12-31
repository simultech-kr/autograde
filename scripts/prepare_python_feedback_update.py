"""Plan a pinned, one-step institution update without stopping any service."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile

KIT = "Autograde-Institution-Python"
MANIFESTS = {
    "bc1398765eb6efd54672d09ac9ff1fd2a17cc11d466516dcfcc5e5a24d91647b": ("standard", 21),
    "bb2ac67ba712985a044c6b6f7cef6b11050390bb7621136d953fa6a42cbef881": ("google", 21),
    "feb94d065bc3026e9836306524ba2e3db3267b1e4e2ee282b00c4e3cfc7c19b2": ("standard", 20),
    "115d3b313f3499f1206008e6b1cf866fa1d7fcb72c89c706a1d43ac6a72db04c": ("google", 20),
    "05a241ce39f16313a4ad910ce4957950c5e1140b349c5ceb617733a3a7c2eb66": ("standard", 19),
    "96e76bc3300d26aa285071e08b2e6a8b5346031ed36ac66ffe859c517a7da016": ("google", 19),
    "c314a741c2244946dd50b763df7b2b98f3f20314fa60c8e3a811002c716f053a": ("standard", 18),
    "9a8ff23b617d9643e8224a410ceffbaee09ba18e917d5c726d199f81f67a35f6": ("google", 18),
    "cec8cff48700edb1696f2a658ba8f19d2ee97b8ee6086adb19fb1b45c013a14d": ("standard", 17),
    "3fd028c7f8ae62572e388aaf7613fbb6bc3ba4c33272a4d0881eb660c3484f12": ("google", 17),
    "9fbba4d4374b3f9a95306a3212322a28e13409d36a8f8641a7300d5699da52b2": ("standard", 16),
    "8870c78a53556c551f7fb962989971c74a868b4f7a73a01f73525c663b841f62": ("google", 16),
    "2d4b8d1fe1e8c8db8ee8d3a37fe665cf06a6fca4a5a9db8552157d8f8821d48e": ("standard", 15),
    "cf86d98c5eaf59c38fd63f1131238cb4f800ebf0f901296824214e42e649a9cf": ("google", 15),
    "1f57449834e9da6903662d90a8a1fc8705f845ea4bffa1f4c6d4dfd9ac43235d": ("standard", 11),
    "08ff678a1c0b31f36ace206259ad70721b69923fbe9d74aba9b5b96793f5b777": ("google", 11),
    "64f4d82d7e2b391418610f635f540e4acb3f7e31b1416a63929abbf7e8e8276c": ("standard", 12),
    "20c0919040c0605922a6668f5670e7b143b12474b7ac128ecb8855f1ff322cbd": ("google", 12),
    "f78b11e40a636671a19ce50b202ad21cd76bed98449a25534aedce23a9e6bc06": ("standard", 13),
    "d4b1aaaab4d1058ec422aa32c98598156ce99eb0fb990495456877b5855c0f35": ("google", 13),
    "97d264a043a46a8b2ab95069ccec42d0ec4c947b0d7eb674a8a1841c59ceb9cf": ("standard", 14),
    "8cc0d341b38d1f2779842898e2aeada73164fa5303bbf77f3ca08b7dd4b53dbd": ("google", 14),
}
PACKAGES = {
    "standard": "b44855951fa149c3c3a7a155c4064b69dc115b2a6ed08999fa72fa25ecbbfb3a",
    "google": "ee16a36e8684af5fc3f1e80aadfbaff561bf606196f4fb07dfeef42dc6361fbb",
}
DASHBOARD = {
    "standard": "dd2b90b541db4109d109ae5c5583e24610185d895b6947a58d304b748c50dec5",
    "google": "e9fd367c242c59aacb8e49973420ad56c0d4b244f2a702079d6f3bfe701031fd",
}
SEAT = {
    "standard": "d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf",
    "google": "b3d7a856844543ebc5006077a13c23ef82c6ae7797e317642ab9c03ff9c16443",
}
BATCH = {
    "standard": "e9a9a98827f3eb742d572d1be1c267adf7fa22bab1379e150815d1574168769c",
    "google": "e09818681e1d64297a0cf7885c8045e6c8f26f7169e4a88e66f4fc69d74f1bab",
}
FOLLOWUP = {
    "standard": "f9ea99e0c05196ef20712e3ec11fe33ec92b117ccc7664a3201219bec9d427a7",
    "google": "aa4d064aeb2f9f4bd04c2a90452419df35bc58cf890e17fa7f1dad9fb3f2f5bf",
}
GUIDED = {
    "standard": "5ab47ad97311481b63d1d8ddb729fd86d3e7ad047e19618eca0e67d9a8b8afb1",
    "google": "f4b56028ae38476850e87cf7e298b48d74c90e2e592a775d6dc2070106377242",
}
MAINTENANCE = {
    "standard": "eb4e277ab5f62c638b567f3b1253256f4bdcb1794978b0d2832adfc24a836989",
    "google": "6eaa4f595bcff55bbcf72919f9046c63f69848a5a051b59c944c003532e460b8",
}
WEB_VENDOR = {
    "standard": "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68",
    "google": "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8",
}
LEARNER = {
    "standard": "3bbe50ae66729bd025235a2f9073c281d0eae70861f7d52910ea478791abc385",
    "google": "c4dcbc561603d9fa6890c8f7b58ed9bb6cca4db5d77631e82376e79c6663b4e0",
}
OPENING = {
    "standard": "cb2dd047c6569a7b4efa423271d630923ddcaa7cee45fd462a598750e96558f9",
    "google": "8effcdcfd65db98a6c678e2897c77d91094aa4e79cab9fcef309f1dfc842ff81",
}
TARGETS = {12: PACKAGES, 13: DASHBOARD, 14: SEAT, 15: BATCH, 16: FOLLOWUP, 17: GUIDED,
           18: MAINTENANCE, 19: WEB_VENDOR, 20: LEARNER, 21: OPENING}
TRANSITIONS = {
    21: "first-course-r10.49.20-r10.49.21",
    20: "learner-save-r10.49.19-r10.49.20",
    19: "web-vendor-r10.49.18-r10.49.19",
    18: "maintenance-r10.49.17-r10.49.18",
    17: "guided-r10.49.16-r10.49.17",
    16: "followup-r10.49.15-r10.49.16",
    13: "dashboard-r10.49.12-r10.49.13",
    14: "seat-r10.49.13-r10.49.14",
    15: "batch-r10.49.14-r10.49.15",
}


def _read(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit
            or path.resolve(strict=True) != path):
        raise ValueError("원본 파일 경로, 크기와 권한을 확인하세요.")
    return path.read_bytes()


def identify(root):
    data = json.loads(_read(root / "source/.autograde-source-manifest.json", 1 << 20))
    digest = sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest not in MANIFESTS:
        raise ValueError(f"지원하는 R10.49.11~{max(TARGETS)} 기관 평가판을 확인하지 못했습니다. 설치를 변경하지 않았습니다.")
    return MANIFESTS[digest]


def unpack(bundle, edition, parent):
    # Hash the same immutable bytes that will be extracted and executed.
    data = _read(bundle / edition / (KIT + ".tar.gz"), 16 << 20)
    digest = sha256(data).hexdigest()
    target = next((version for version, pins in TARGETS.items() if digest == pins.get(edition)), None)
    if target is None:
        raise ValueError("기관 평가판 압축 파일이 변경되었습니다. 검증한 원본을 다시 받으세요.")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        paths = set()
        for item in archive:
            path = Path(item.name)
            if (not item.isfile() or not path.is_relative_to(KIT) or ".." in path.parts
                    or path in paths or "\\" in item.name):
                raise ValueError("압축 파일 내부 경로를 확인하세요.")
            paths.add(path)
        archive.extractall(parent, filter="data")
    candidate = parent / KIT
    if identify(candidate) != (edition, target):
        raise ValueError("대상 버전과 설치된 판이 일치하지 않습니다.")
    return candidate, target


def plan(root, source):
    command = [sys.executable, "-ESB", str(source / "scripts/deploy/deploy.py"), "upgrade-plan",
               "--profile", str(root / "deployment.json"), "--source-root", str(source)]
    result = subprocess.run(command, capture_output=True, timeout=300)
    if result.returncode:
        raise ValueError("설치 대조에 실패했습니다. 배포 기록과 설치 파일이 같은 판인지 확인하세요. "
                         "중단된 갱신 기록이 있으면 먼저 복구 안내를 확인하세요.")
    return json.loads(result.stdout)["result"]


def prepare(root: Path, bundle: Path, destination: Path | None = None):
    root = root.absolute()
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("기관 설치 폴더의 실제 경로를 지정하세요.")
    config = json.loads(_read(root / "deployment.json", 1 << 20))
    if not isinstance(config, dict) or config.get("install_dir") != str(root):
        raise ValueError("설치 기록의 경로와 선택한 폴더가 다릅니다. 원래 설치 위치를 확인하세요.")
    if os.path.lexists(root / "run/upgrade.json"):
        raise ValueError("중단된 전환이 있습니다. 준비해 둔 새 배포본에서 recover-upgrade를 먼저 실행하세요.")
    edition, current = identify(root)
    if destination is not None:
        destination = destination.absolute()
        if (destination.parent.resolve(strict=True) != destination.parent or destination.is_relative_to(root)
                or os.path.lexists(destination)):
            raise ValueError("설치 폴더 밖에 아직 존재하지 않는 준비 경로를 지정하세요.")
    parent = destination.parent if destination else Path(tempfile.gettempdir()).resolve(strict=True)
    # On case-insensitive filesystems a different spelling may address the same directory.
    if any(path.samefile(root) for path in (parent, *parent.parents)):
        raise ValueError("임시 폴더도 기관 설치 폴더 외부에 두세요.")
    with tempfile.TemporaryDirectory(dir=parent) as working:
        candidate, target = unpack(bundle, edition, Path(working))
        if current > target:
            raise ValueError("이전 버전으로 되돌릴 수 없습니다. 설치 버전을 확인하세요.")
        if current + 1 < target:
            raise ValueError(f"먼저 R10.49.{current + 1} 버전으로 갱신하고 첫 기동과 새 백업까지 완료하세요.")
        upgrading = current < target
        report = plan(root, candidate / "source")
        compatibility = report["compatibility"]
        if (report["will_change"] is not False or report["started"] is not False
                or report["backup_required"] is not upgrading
                or compatibility["edition"] != edition
                or compatibility["migration_required"] is not (current == 11)
                or (target in TRANSITIONS and (
                    compatibility.get("source_platform_schema") != 28 or
                    compatibility.get("reviewed_transition") != (TRANSITIONS[target] if upgrading else None)))
                or compatibility["platform_schema"] != 28 or compatibility["rollback_supported"] is not False
                or report["status"] != ("upgrade-available" if upgrading else "up-to-date")):
            raise ValueError("예상한 프로그램 전환 계획과 다릅니다. 진행을 중단하세요.")
        if upgrading and destination:
            # mkdir is exclusive, even if another operator prepared this path in the meantime.
            destination.mkdir(mode=0o700)
            candidate.rename(destination / KIT)
    return edition, current, report


def main(argv=None):
    parser = argparse.ArgumentParser(description="기관 평가판 종류와 갱신 계획 확인", allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True, help="설치된 deployment.json이 있는 폴더")
    parser.add_argument("--prepare", type=Path, help="선택 사항. 검증한 새 프로그램을 풀 별도 경로")
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 12) or sqlite3.sqlite_version_info < (3, 37):
            raise ValueError("Python 3.12와 SQLite 3.37 이상을 확인하세요.")
        edition, current, report = prepare(args.root, Path(__file__).resolve().parent, args.prepare)
        name = {"standard": "표준판", "google": "Google 선택판"}[edition]
        print(f"{name} · R10.49.{current} · {report['status']}")
        print(f"{report['current_release']} → {report['target_release']}")
        if report["status"] == "upgrade-available":
            print(report["compatibility"]["migration_notice"] if current == 11 else
                  f"R10.49.{current + 1} 버전으로 갱신합니다. 스키마 28을 유지하며 전환 전 최신 백업이 필요합니다.")
            print("갱신 파일을 준비했습니다." if args.prepare else "계획 확인만 마쳤습니다.")
        else:
            print(f"프로그램은 이미 R10.49.{current}입니다. 첫 기동과 백업 상태는 별도로 확인하세요.")
        print("서버와 수업 데이터는 변경하지 않았습니다.")
        return 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError, tarfile.TarError) as exc:
        print(str(exc) if type(exc) is ValueError else "경로와 검증 파일을 확인하세요. 전환을 진행하지 마세요.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
