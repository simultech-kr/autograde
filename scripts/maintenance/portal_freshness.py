"""Compare the reviewed portal and its rollback source with the current packaging inputs.

Read-only, offline. Exit 0 for an exact current match, 1 for source drift, 2 for
missing or inconsistent evidence. No version selection by filename or file age.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_candidate as candidate
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require


REFERENCE = ROOT / "docs/testing/assets/grade216/pack-tests/inputs-delta.json"
PIN = "afd8b9245766f13797bc687c1aa2dd6999f9fff48c248056f55be1c610a17b3b"
ERROR = "후보판 두 개와 검토 기록을 대조할 수 없습니다. 원본과 작업 중인 파일을 보존하세요."


def _references():
    raw = _read(REFERENCE, 256 << 10)
    _require(sha256(raw).hexdigest() == PIN, ERROR)
    review = json.loads(raw, object_pairs_hook=_unique)
    return {role: review[role] for role in ("current", "previous")}


def _load(media, ref):
    # verify() checks the complete set, both SHA256SUMS and the out-of-band pair pin.
    label = ref["source_commit"][:12]
    path = media / ("Autograde-Portal-Review-" + label) / "candidate"
    candidate.verify(path, ref["candidate_sha256"])
    raw = _read(path / "source/inputs.json", 2 << 20)
    release = json.loads(_read(path / "portal/release.json", 8192), object_pairs_hook=_unique)
    inputs = json.loads(raw, object_pairs_hook=_unique)
    pin = sha256(json.dumps(inputs["inputs"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(release["production_approved"] is False and release["trial"] is True
             and release["source_commit"] == ref["source_commit"]
             and pin == inputs["inputs_sha256"] == ref["inputs_sha256"], ERROR)
    return inputs


def _diff(snapshot, working):
    return {
        "added": len(working.keys() - snapshot.keys()),
        "removed": len(snapshot.keys() - working.keys()),
        "changed": sum(snapshot[name] != working[name] for name in snapshot.keys() & working.keys()),
    }


def check(media):
    refs = _references()
    working = candidate.source.inspect(ROOT)[0]
    results = {}
    for role, ref in refs.items():
        archived = _load(media, ref)
        results[role] = dict(
            release=ref["source_commit"][:12], matches=archived == working,
            differences={k: _diff(archived["inputs"][k], working["inputs"][k]) for k in ("installation", "build")},
        )
    _require(working == candidate.source.inspect(ROOT)[0], "비교 중 설치 입력이 변경됐습니다.")
    # Check both pinned directories again after the slower source inspection.
    for ref in refs.values():
        candidate.verify(media / ("Autograde-Portal-Review-" + ref["source_commit"][:12]) / "candidate",
                         ref["candidate_sha256"])
    return dict(reviewed_inputs_match=results["current"]["matches"], versions=results,
                inputs_sha256=working["inputs_sha256"], installation_files=working["installation_files"],
                build_files=working["build_files"], production_approved=False)


def describe(row):
    print(f"포털 설치 입력 {row['installation_files']}개 · 제작 입력 {row['build_files']}개")
    for key, title in (("current", "검토판"), ("previous", "복귀용 보존판")):
        item = row["versions"][key]
        counts = [sum(change[k] for change in item["differences"].values()) for k in ("added", "changed", "removed")]
        result = "일치" if item["matches"] else "불일치 · 추가 {}개, 변경 {}개, 삭제 {}개".format(*counts)
        print(f"{title} {item['release']}  {result}")
    if not row["reviewed_inputs_match"]:
        print("검토판에 현재 개발 내용이 모두 반영되지 않았습니다. 새 검토판을 준비하세요.")
    print("두 판 모두 보존합니다. 실제 설치 상태와 출하 승인은 별도로 확인하세요.")


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, default=ROOT.parent / "output")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        row = check(args.media)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        if args.json:
            print(json.dumps(dict(error="comparison_unavailable", production_approved=False)))
        else:
            print(ERROR, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(row, indent=2, sort_keys=True))
    else:
        describe(row)
    return 0 if row["reviewed_inputs_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
