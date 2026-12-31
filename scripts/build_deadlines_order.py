"""Issue a deadline-edition offline evaluation delivery with two detached catalog signatures."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_delivery as original, build_deadlines_offline as build_portal_offline
from scripts import build_offline_order as prior
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _read, _require

CATALOG = "77ef88cadf7a7078db168dd253939ce1c9b6775f371a950167df0a243bc50274"
PROFILES = ROOT / "docs/testing/assets/grade212/offline-profiles.json"
PROFILES_PIN = "253bfb2c139204b56dcaa44666f0e505df8b6330cecf7bea5febe65d2bf5e490"
offline = _private(prior.offline, "847f2fab79f957801ce3db64324d1b88f20067b6436f8bb34f97379a8320a251")
offline.intake = intake = original.intake
io, trust = offline.io, offline.trust
FOLDER = "Autograde-Offline-Intake-" + intake.RELEASE
ERROR, LOCATION, TOOL, digest = prior.ERROR, prior.LOCATION, prior.TOOL, prior.digest
_require(intake.RELEASE == build_portal_offline.VERSION and prior.intake.RELEASE != intake.RELEASE, ERROR)


def profiles():
    raw = _read(PROFILES, 32 << 10)
    _require(digest(raw) == PROFILES_PIN, ERROR)
    run = json.loads(raw)
    rows = run["profiles"]
    _require(run["release"] == intake.RELEASE and run["builds"] == 12 and run["passed"]
             and run["temporary_removed"] and not run["production_approved"]
             and set(rows) == {ed + "-" + target for ed in offline.LABELS for target in offline.TARGETS}, ERROR)
    for key, profile in rows.items():
        edition = profile["edition"]
        _require(key == edition + "-" + profile["target"] and profile["release"] == intake.RELEASE
                 and profile["installer_sha256"] == original.INSTALLERS[edition, 2]
                 and profile["sums_sha256"] == build_portal_offline.SUMS[edition]
                 and profile["npm"] == 68 and profile["python"] == build_portal_offline.PYTHON[edition]
                 and profile["production_approved"] is profile["redistribution_approved"] is False, ERROR)
    return rows


def guide(edition, target):
    """Only the selected machine and edition should be visible, including in the script."""
    offline.names(edition, target)
    page = replace_once(prior.guide(edition, target).decode(), prior.intake.RELEASE, intake.RELEASE)
    page = replace_once(page, "Python 수업 서버를 새 시험 장비에 설치합니다.",
                        "학생별 마감을 지원하는 Python 수업 서버를 새 시험 장비에 설치합니다.")
    page = replace_once(page, "‘설치 중단 점검’", "‘신규 설치 오류 점검’")
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    key = edition + "-" + target
    profile = profiles()[key]
    old, = re.findall(r"^const records = (.+);$", script, re.M)
    data = json.dumps({key: [profile["sha256"], profile["bytes"]]}, separators=(",", ":"))
    current = replace_once(script, old, data)
    current = replace_once(current, "Apple Silicon에서 두 판의 신규 설치와 반복 설치를 확인했습니다.",
                           "Apple Silicon Mac에서 먼저 파일을 확인하고 빌드 시험을 진행하세요.")
    current = replace_once(current, "ARM64 가상 서버에서 두 판의 설치, HTTPS 접속과 모의 수업 채점을 확인했습니다.",
                           "Ubuntu 24.04 ARM64에서 먼저 파일을 확인하고 빌드 시험을 진행하세요.")

    def csp(body):
        return "script-src 'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'"

    return replace_once(replace_once(page, script, current), csp(script), csp(current)).encode()


_engine = _private(prior, "042b09fb3a35a4c661c6fcb67a61e184f4e8bc2bb5f2863ef8a185ecb5cd153d")
_engine.intake, _engine.offline, _engine.original = intake, offline, original
_engine.build_portal_offline = build_portal_offline
_engine.FOLDER, _engine.CATALOG = FOLDER, CATALOG
_engine.guide, _engine.profiles = guide, profiles
catalog, handout, publish, issue, main = _engine.catalog, _engine.handout, _engine.publish, _engine.issue, _engine.main


if __name__ == "__main__":
    raise SystemExit(main())
