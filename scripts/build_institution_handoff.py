"""Build unsigned offline verifiers for a reviewed institution pair or the recovery ZIP."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy


DELIVERY = runpy.run_path(str(Path(__file__).resolve().with_name("build_delivery_signature.py")))
CLI = DELIVERY["CLI"]
RELEASE = "R10.10"
EVALUATION = f"Autograde-Institution-Evaluation-{RELEASE}.zip"
REVIEW = f"Autograde-Installation-Review-{RELEASE}.zip"
RECOVERY_RELEASE = "R10.11"
RECOVERY = f"Autograde-Python-Recovery-{RECOVERY_RELEASE}.zip"
OPENING_RELEASE = "R10.49.21"
OPENING = f"Autograde-Python-Opening-{OPENING_RELEASE}.zip"
OPENING_REVIEW = f"Autograde-Python-Review-{OPENING_RELEASE}.zip"
READINESS_RELEASE = "R10.49.22"
READINESS = f"Autograde-Python-Readiness-{READINESS_RELEASE}.zip"
READINESS_REVIEW = f"Autograde-Python-Review-{READINESS_RELEASE}.zip"
DELIVERY_RELEASE = "R10.49.23"
DELIVERY_KIT = f"Autograde-Python-Delivery-{DELIVERY_RELEASE}.zip"
DELIVERY_REVIEW = f"Autograde-Python-Review-{DELIVERY_RELEASE}.zip"
DELIVERY_PINS = {
    DELIVERY_KIT: (19720308, "69b5c6ed834ffc8acbd8eb4326eb60f2fba9b4273f91aa55a19897dee76ecd69"),
    DELIVERY_REVIEW: (525289, "0bc8acabbdfe126983face3fb9763daddca7ef85458de53206e8198337369f34"),
}
# Reviewed independently of the files supplied at build time. Never accept
# caller-selected identities or trust a checksum file supplied with a ZIP.
OPENING_PINS = {
    OPENING: (19680832, "fd109f1b153a849c0b296a6c70ca7a6a6c4756e0bb8b9050e5d74e688695abd8"),
    OPENING_REVIEW: (525289, "3e4a448d69a1d8de41a24f27447827225665b29fe590a8afc4c31ed86e606591"),
}
READINESS_PINS = {
    READINESS: (19695512, "6f7af5d03b2aeccee961cabd8d683ace742adf619686d9a5d550a96a6d59f0b4"),
    READINESS_REVIEW: (525283, "ed91e551f6f8157355ba679af00bc5760b68c2f71fe22a86e7939575b8c0b0b3"),
}
# Only these reviewed pairs support a single receipt for both files.
PYTHON_PAIRS = {OPENING_RELEASE: OPENING_PINS, READINESS_RELEASE: READINESS_PINS, DELIVERY_RELEASE: DELIVERY_PINS}

# A standalone operations ZIP, not a legacy two-archive signing pair.
OPERATIONS_RELEASE = "R10.49.28"
OPERATIONS_KIT = f"Autograde-Python-Operations-{OPERATIONS_RELEASE}.zip"
OPERATIONS_PINS = {
    OPERATIONS_KIT: (21584756, "0445f349977e2d9ada6d34d28011320964a439b6e1a6da7ea533a0ff16060768"),
}


def matches_review_kit(report):
    """Do not reuse an earlier installation's evidence on a different release."""
    if report.get("schema") != "autograde.opening-inventory.v1":
        return False
    if report.get("release") == "R10.49.29":
        from scripts.build_classroom_receiving import UPDATE_PIN
        return report.get("opening_sha256") == UPDATE_PIN[1]
    for version, kit, pins in ((READINESS_RELEASE, READINESS, READINESS_PINS),
                               (DELIVERY_RELEASE, DELIVERY_KIT, DELIVERY_PINS),
                               (OPERATIONS_RELEASE, OPERATIONS_KIT, OPERATIONS_PINS)):
        if report.get("release") == version:
            return report.get("opening_sha256") == pins[kit][1]
    return False


RECOVERY_PINS = {
    RECOVERY: (103849761, "195bef1dea7c961b099d26e7222f32d9f5218d07af77043c9cfb98afe12e0142"),
}
PINS = {
    EVALUATION: (103805344, "1bc1e39aea090e223607fbdee947ffe29ea041cbfa7802fc1799f8d3f418df14"),
    REVIEW: (9156374, "db1c12c47c5b7fb5785f46436d826fad09a20d9d155d0b05f003f53ff0ff90a7"),
}
PREVIOUS_PINS = {
    "Autograde-Institution-Evaluation-R10.8.zip": (
        103767224, "2e7292300493d0ce52fa04fec733f66459617754a5b8421a4cbe0181057291a2"),
    "Autograde-Installation-Review-R10.8.zip": (
        9141737, "1a17a889d944daff3db166039193e36c51bd4ba18d7f54f24bf80fcad5d0d381"),
}
R104_PINS = {
    "Autograde-Institution-Evaluation-R10.4.zip": (
        103753063, "88e1504c256ed0cb674fc18800252daadf1d3e232496ac5cdbe0955abee0d647"),
    "Autograde-Installation-Review-R10.4.zip": (
        9136721, "ffb747811425f38fcf00fa2fa8502e62eec41709b4654c1a9561391da01c89a8"),
}


def _record(path, pin, release):
    error = "검토된 원본의 용량과 SHA-256을 확인하세요."
    chunk = CLI["_CHUNK"]
    with CLI["_regular"](path) as (stream, size):
        if size != pin[0]:
            raise ValueError(error)
        whole, parts = sha256(), []
        for start in range(0, size, chunk):
            length = min(chunk, size - start)
            block = stream.read(length)
            if len(block) != length:
                raise ValueError(error)
            whole.update(block)
            if size > 32 << 20:
                parts.append(sha256(block).hexdigest())
        if stream.read(1) or whole.hexdigest() != pin[1]:
            raise ValueError(error)
    record = dict(name=path.name, audience="institution", release=release, size=size, sha256=pin[1])
    if parts:
        record["chunks"] = parts
    return record


def _reviewed_set(artifacts):
    names = {path.name for path in artifacts}
    for release, pins in (*PYTHON_PAIRS.items(), (RECOVERY_RELEASE, RECOVERY_PINS), (RELEASE, PINS),
                          ("R10.8", PREVIOUS_PINS), ("R10.4", R104_PINS)):
        if len(artifacts) == len(names) and names == pins.keys():
            return release, pins
    raise ValueError("복원 시험 ZIP 한 개 또는 같은 버전의 기관 설치·검토 ZIP 한 쌍을 지정하세요.")


def _manifest(artifacts):
    if os.name != "posix":
        raise ValueError("macOS 또는 Ubuntu에서 실행하세요.")
    release, pins = _reviewed_set(artifacts)
    paths = {path.name: path for path in artifacts}
    if any(pin is None for pin in pins.values()):
        raise ValueError("검토가 끝나지 않은 기관 평가판입니다.")
    rows = [_record(paths[name], pin, release) for name, pin in pins.items()]
    document = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    raw = (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("ascii")
    for row in rows:
        CLI["_select"](raw, row["name"], "institution")
    return raw


def _page(manifest):
    """Fix the role on page load, restore and reset, without changing other releases."""
    records = json.loads(manifest)["artifacts"]
    html = DELIVERY["_page"](manifest).decode()
    script, = re.findall(r"<script>(.*?)</script>", html, re.S)
    selector, = re.findall(r'<label for="audience">.*?</select>', html, re.S)

    def policy(source):
        return "script-src 'sha256-" + b64encode(sha256(source.encode()).digest()).decode() + "'"

    def replace(text, old, new):
        if text.count(old) != 1:
            raise ValueError("기관용 검증 화면과 서명 도구의 버전을 대조하세요.")
        return text.replace(old, new)

    if len(records) == 1 and records[0]["name"] == RECOVERY:
        title = f"{RECOVERY_RELEASE} 복원 시험 파일 확인"
        intro = "전산 담당자 전용입니다. 정답과 비공개 채점 자료가 포함되어 있어 학생에게 전달하면 안 됩니다."
        details = f'<p>확인할 복원 시험 ZIP</p><code>{RECOVERY}</code>'
        hint = "원본 ZIP을 선택하세요. 배포자가 제공한 서명 파일과 별도로 확인한 공개키 지문이 필요합니다."
    elif records[0]["release"] in PYTHON_PAIRS:
        installation, review = PYTHON_PAIRS[records[0]["release"]]
        title = f"{records[0]['release']} Python 수업 기관 설치 파일 확인"
        intro = "전산 담당자 전용입니다. 두 ZIP을 모두 확인한 뒤 설치하세요. 학생에게 전달하지 마세요."
        details = (f'<p>1. Python 수업 설치와 갱신</p><code>{installation}</code>'
                   f'<p>2. 설치 구성과 고지 자료 검토</p><code>{review}</code>')
        hint = "같은 배포 목록 서명과 별도로 확인한 공개키 지문으로 ZIP을 하나씩 확인하세요."
    else:
        evaluation, review = records
        title = f"{evaluation['release']} 기관 설치 파일 확인"
        intro = "전산 담당자 전용입니다. 두 ZIP 모두 정답과 비공개 채점 자료가 포함되어 있어 학생에게 전달하면 안 됩니다."
        details = ('<details><summary>확인할 ZIP 두 개의 이름</summary>'
                   f'<p>기관 설치와 수업 시험</p><code>{evaluation["name"]}</code>'
                   f'<p>설치 파일과 구성 목록 대조</p><code>{review["name"]}</code></details>')
        hint = "ZIP을 하나씩 확인하세요. 배포자가 제공한 서명 파일과 별도로 확인한 공개키 지문이 필요합니다."
    html = replace(html, "배포 파일을 열기 전에 확인하세요", title)
    html = replace(html, "받은 파일이 수령 대상과 일치하는지, 배포 후 내용이 바뀌었는지 확인합니다.", intro)
    html = replace(html, selector, '<input id="audience" type="hidden" value="institution">' + details)
    updated = replace(script, "audience.value=sample ? 'student' : 'instructor';", "audience.value='institution';")
    updated = replace(updated, "reset(); audience.focus();", "reset(); input.focus();")
    updated = replace(updated, "기관 설치 평가판 또는 설치 점검 ZIP을 선택하세요.", hint)
    return replace(replace(html, script, updated), policy(script), policy(updated)).encode()


def build(output, artifacts):
    """Bind one complete reviewed set. Do not copy the originals or sign anything."""
    raw = _manifest(artifacts)
    pair = json.loads(raw)["artifacts"][0]["release"] in PYTHON_PAIRS
    files = {"delivery.json": raw, "Autograde-Verify.pyz": DELIVERY["_terminal"](raw, False, pair=pair),
             "VERIFY.html": _page(raw)}
    return DELIVERY["_publish"](output, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--artifact", type=Path, required=True, action="append",
                        help=f"Specify {DELIVERY_KIT} and {DELIVERY_REVIEW} once each, "
                        f"{READINESS} and {READINESS_REVIEW} once each, "
                        f"{OPENING} and {OPENING_REVIEW} once each, "
                        f"{RECOVERY} alone, {EVALUATION} and {REVIEW} once each, "
                        "or the matching R10.8 or R10.4 pair.")
    parser.add_argument("--output", required=True, type=Path, help="New directory for unsigned verifier files")
    args = parser.parse_args()
    try:
        release, _ = _reviewed_set(args.artifact)
        hashes = build(args.output, args.artifact)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"기관용 확인 도구 생성 실패 · {exc}\n")
    print(json.dumps(dict(release=release, audience="institution", signed=False,
                          production_approved=False, sha256=hashes), sort_keys=True))


if __name__ == "__main__":
    main()
