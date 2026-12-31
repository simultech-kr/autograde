"""Check the latest portal source, both archived installers and wheels without extracting them."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile
import zlib

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import portal_freshness as review
from tests.isolated import check_portal_packages as packages

# Advance only after reviewing the paired build and its archived checks.
RECORD = ROOT / "docs/testing/assets/grade225/final/package.json"
PIN = "2cfcb9ab3f399ea8a1a1815ca0b1d76a863bb17b644222b49edabd679fccd0bd"
ERROR = "검토 기록과 두 설치 ZIP을 대조하지 못했습니다. 기존 파일을 보존하세요."


def check(media):
    raw = review._read(RECORD, 8192)
    review._require(sha256(raw).hexdigest() == PIN, ERROR)
    record = json.loads(raw, object_pairs_hook=review._unique)
    review._require(record["passed"] is record["scratch_removed"] is True and
                    record["production_approved"] is False, ERROR)
    saved = review._load(media, record)
    label = record["source_commit"][:12]
    root = media / f"Autograde-Portal-Review-{label}" / "candidate"
    working = review.candidate.source.inspect(ROOT)[0]
    release = json.loads(review._read(root / "portal/release.json", 8192), object_pairs_hook=review._unique)
    details = {}
    for edition in ("standard", "google"):
        zip_data = review._read(root / "portal" / f"Autograde-Portal-{edition}.zip", 34 << 20)
        review._require(sha256(zip_data).hexdigest() == record["installers"][edition], ERROR)
        files = packages.verified_server(BytesIO(zip_data), edition, release["editions"][edition]["server_sha256"])
        details[edition] = packages.compare(files, saved["inputs"]["installation"])
    review._require(review.candidate.source.inspect(ROOT)[0] == working, ERROR)
    review.candidate.verify(root, record["candidate_sha256"])
    return dict(release=label, reviewed_inputs_match=saved == working, editions=details,
                differences={k: review._diff(saved["inputs"][k], working["inputs"][k])
                             for k in ("installation", "build")}, production_approved=False)


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=review._cli_path, default=ROOT.parent / "output")
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args(argv)
    try:
        result = check(args.media)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, BadZipFile, zlib.error):
        if args.json:
            print(json.dumps(dict(error="comparison_unavailable", production_approved=False)))
        else:
            print(ERROR, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
    else:
        print("포털 검토판", result["release"], "· 표준판과 Google 연동판 보관본 대조 완료")
        for key, label in (("installation", "설치"), ("build", "제작")):
            delta = result["differences"][key]
            print(f'{label} 입력 · 추가 {delta["added"]}개 · 변경 {delta["changed"]}개 · 삭제 {delta["removed"]}개')
        print("현재 개발 입력과 일치합니다." if result["reviewed_inputs_match"] else "개발 입력이 다릅니다. 새 검토판을 준비하세요.")
        print("설치된 서버의 버전과 출하 승인은 별도로 확인하세요.")
    return 0 if result["reviewed_inputs_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
