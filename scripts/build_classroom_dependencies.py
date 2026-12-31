"""Build and recheck the local institution dependency explorer without importing any delivery."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_portal_sources as sources
from scripts.check_mac_trial_sbom import validate_schema
from scripts.classroom55 import dependency_inventory as graph
from scripts.classroom55.distribution_review import APPROVALS, encoded
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require as require

HERE = Path(__file__).resolve().parent / "classroom55"
TESTS = tuple("classroom_" + module for module in (
    "debian_graph", "wheel_graph", "npm_graph", "dependencies", "debian_evidence",
    "distribution_review", "review_media", "helper_evidence", "vendor_evidence")) + ("server_trial",)
TITLES = {"prior-notice-sha256": "서버 참고 자료", "notice_sha256": "채점 이미지",
          "source_notice_sha256": "pip 소스 보충 자료"}


def node_index(bom, groups, cases, texts):
    """Keep file membership and declared package dependencies distinct in the UI."""
    area = {ref: k for k, group in groups.items() for ref in group["edges"]}
    rows = {}

    def visit(items, parent=None):
        for item in items:
            ref = item["bom-ref"]
            require(ref not in rows, "중복된 구성 요소가 있습니다.")
            row = dict(name=item["name"], group=area.get(ref, "other"))
            if parent:
                row["parent"] = parent
            if item.get("version"):
                row["version"] = item["version"]
            if item.get("hashes"):
                row["sha"] = graph._hash(item)
            if ref in cases:
                require(cases[ref]["title"] == item["name"], "서버 검토 항목 이름이 다릅니다.")
                row["question"] = cases[ref]["remaining"]
            for p in item.get("properties", ()):
                key, val = p["name"].removeprefix("autograde:"), p["value"]
                if key in TITLES:
                    for pin in val.split(","):
                        require(pin in texts, "연결한 고지문 원본이 없습니다.")
                        row.setdefault("texts", []).append([TITLES[key], pin])
                elif key == "npm:scope":
                    row["dev"] = val == "dev-only"
                elif key == "version:source" and val == "prior-reference":
                    row["prior"] = True
            rows[ref] = row
            visit(item.get("components", ()), ref)

    visit(bom["components"])
    require(cases.keys() <= rows.keys(), "검토 항목이 구성 목록에서 빠졌습니다.")
    for dep in bom["dependencies"]:
        rows[dep["ref"]]["uses"] = dep["dependsOn"]
    return rows


def exports(files):
    """Reuse repeated lines across editions without changing the bytes on download."""
    lines, recipes = {}, {}
    for name, raw in sorted(files.items()):
        if name.endswith(".json"):
            recipes[name] = [lines.setdefault(line, len(lines)) for line in raw.decode().split("\n")]
    return {"lines": list(lines), "recipes": recipes}


def render(profiles, files):
    template = _read(HERE / "dependencies.html", 32 << 10).decode()
    for ext in ("css", "js"):
        body = _read(HERE / ("dependencies." + ext), 40 << 10)
        template = template.replace("@@" + ext + "hash@@", b64encode(sha256(body).digest()).decode())
        template = template.replace("@@" + ext + "@@", body.decode())
    payload = {"profiles": profiles, **exports(files)}
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).replace("<", r"\u003c")
    require(template.count("@@data@@") == 1, "화면 자료 표시 위치를 확인하세요.")
    return template.replace("@@data@@", data).encode()


def artifacts(report, texts, outputs, schemas):
    require(report["release"] == graph.release.VERSION and outputs.keys() == report["profiles"].keys()
            and len(outputs) == 6
            and all(report[k] is False for k in APPROVALS), "평가판 범위를 확인하세요.")
    require(set().union(*(p["review_ids"] for p in report["profiles"].values())) == report["server_review"].keys(),
            "설치판별 검토 항목을 확인하세요.")
    profiles, boards, files = {}, {}, {}
    for pin, raw in texts.items():
        require(graph.kits.digest(raw) == pin, "원문 지문이 다릅니다.")
        files[f"notices/{pin}.txt"] = raw
    for key, (bom, groups) in outputs.items():
        require(re.fullmatch(r"(standard|google)/(macos-arm64|ubuntu-(arm64|amd64))", key),
                "설치 대상을 확인하세요.")
        validate_schema(schemas, bom)
        stem = key.replace("/", "-")
        record = report["profiles"][key]
        root = bom["metadata"]["component"]
        require(root["name"] == record["name"] and root["version"] == report["release"]
                and graph._hash(root) == record["zip_sha256"]
                and bom["compositions"][0]["aggregate"] == "incomplete",
                "통합 설치판의 지문을 확인하세요.")
        cases = {ref: report["server_review"][ref] for ref in record["review_ids"]}
        rows = node_index(bom, groups, cases, texts)
        files[stem + ".cdx.json"] = encoded(bom)
        files[stem + ".excluded.json"] = encoded(dict(
            profile=key, release=report["release"], zip_sha256=record["zip_sha256"],
            excluded={name: group["excluded"] for name, group in groups.items()}, **APPROVALS))
        stats = dict(components=len(rows), connections=sum(len(n.get("uses", ())) for n in rows.values()),
                     inspected=len(bom["dependencies"]), pending=len(cases),
                     counts={name: group["counts"] for name, group in groups.items()},
                     name=record["name"], zip_sha256=record["zip_sha256"], stem=stem,
                     bom_sha256=graph.kits.digest(files[stem + ".cdx.json"]),
                     excluded_sha256=graph.kits.digest(files[stem + ".excluded.json"]))
        profiles[key] = stats
        boards[key] = dict(stats, items=rows)
    summary = dict(schema="autograde.classroom-dependencies.v1", release=report["release"], internal_only=True,
                   profiles=profiles, distinct_notices=len(texts), schema_checked=True, **APPROVALS,
                   pending_distinct=len(report["server_review"]), components_sha256=report["components_sha256"])
    files["summary.json"] = encoded(summary)
    files["START.html"] = render(boards, files)
    files["SHA256SUMS"] = graph.kits.sums(files)
    return files


def verify_tests(media, output, files, report):
    with qa_run.attempt(report, media) as (root, record):
        passed = qa_run.run_tests(HERE.parents[1], media, root, TESTS)
        sources.publish(output, media / ("Autograde-Server-" + graph.release.VERSION), files, True)
        record.update(passed=True, production_approved=False, release=graph.release.VERSION,
                      tests=passed, modules=TESTS, sums_sha256=graph.kits.digest(files["SHA256SUMS"]),
                      temporary_file_bytes=sum(f.stat().st_size for f in root.rglob("*")
                                               if not f.is_symlink() and f.is_file()))


def build(media, output, schemas, check, test_report=None):
    media, output, schemas = map(_cli_path, (media, output, schemas))
    require(output.parent.resolve(strict=True) == output.parent and
            (not output.is_relative_to(media) or output.parent == media) and not output.is_relative_to(schemas)
            and (output.is_dir() if check else not os.path.lexists(output)),
            "원본 밖의 새 경로를 지정하세요. 기존 결과는 --check로 검사하세요.")
    if test_report is not None:
        test_report = _cli_path(test_report)
        require(check and not os.path.lexists(test_report) and test_report.resolve() == test_report
                and all(not test_report.is_relative_to(p.resolve()) for p in (output, media, schemas)),
                "회귀시험은 --check와 함께 원본과 결과 밖의 새 기록 경로를 지정하세요.")
    files = artifacts(*graph.collect(media), schemas)
    sources.publish(output, media / ("Autograde-Server-" + graph.release.VERSION), files, check)
    if test_report is not None:
        verify_tests(media, output, files, test_report)
    return dict(checked=True, mode="verify" if check else "build", files=len(files), bytes=sum(map(len, files.values())),
                sums_sha256=graph.kits.digest(files["SHA256SUMS"]), **json.loads(files["summary.json"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=Path)
    cli.add_argument("--schemas", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--test-report", type=Path, help="Run release tests after --check. Keep scratch only on failure.")
    args = cli.parse_args()
    try:
        result = build(args.media, args.output, args.schemas, args.check, args.test_report)
    except subprocess.CalledProcessError:
        cli.error(f"회귀시험 실패. {args.test_report}/work-*/tests.log를 확인하세요.")
    except (ValueError, OSError, KeyError, TypeError, BadZipFile, RuntimeError, ImportError) as exc:
        cli.error(str(exc))
    print(encoded(result).decode(), end="")


if __name__ == "__main__":
    main()
