"""Unify the verified package inventory and origin evidence for offline review."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from verify_builtin_origins import digest, require


PLATFORMS = ("macos-native", "linux-native")
OWN = ("application", "profile", "extension")
KINDS = {
    "included": "설치본 고지", "builtin": "상위 프로젝트", "supplemental": "추가 고지 후보",
    "own": "자체 구성요소", "orphan": "미연결 파일", "sub": "하위 매니페스트",
}


def _document(filename, expected, files, seen):
    """Only link immutable plain-text copies, never the original file extension or URL."""
    require(re.fullmatch(r"[0-9a-f]{64}", expected) and filename in (
        "notices/ides/text/" + expected + ".txt", "notices/" + expected + ".txt"),
        "원문 파일 이름과 검사값이 일치하지 않습니다.")
    if filename not in seen:
        require(filename in files and digest(files[filename]) == expected, "원문이 없거나 변경되었습니다.")
        seen.add(filename)
    return filename


def collect(report, builtin, delivery, files):
    """Every component must have exactly one provenance route, including the product aliases."""
    require(all(v["license_review_complete"] is False and v["deployment_ready"] is False
                and set(v["platforms"]) == set(PLATFORMS) for v in (report, builtin, delivery)),
            "검토 상태와 플랫폼을 확인하세요.")
    raw = files[delivery["review_path"]]
    require(digest(raw) == report["review_sha256"] == builtin["review_sha256"]
            and report["ide_version"] == builtin["ide_version"] == delivery["extension"],
            "설치본 검토 버전이 일치하지 않습니다.")
    review = json.loads(raw)
    index = json.loads(files[delivery["index_path"]])
    seen = set()
    result = {"schema": "autograde.ide-notice-catalog.v1", "extension": delivery["extension"],
              "deployment_ready": False, "license_review_complete": False,
              "review_sha256": digest(raw), "artifacts": delivery["artifacts"], "platforms": {}}

    for platform in PLATFORMS:
        summary = report["platforms"][platform]
        source = review["platforms"][platform]
        archive = source["archive_sha256"]
        require(archive == summary["archive_sha256"] == builtin["platforms"][platform]["archive_sha256"],
                "설치본 해시가 다릅니다.")
        rows, counts = [], Counter()
        pins = source["notice_sha256"] | source["supplemental_notice_sha256"]
        by_path = index[platform]
        require(pins.keys() == by_path.keys(), "설치본 고지 목록이 일치하지 않습니다.")
        for path, pin in pins.items():
            _document(by_path[path], pin, files, seen)
        extras = {x["ref"]: x for x in summary["additional"]}
        prefix = summary["manifest_prefix"]
        builtin_paths = {"package:" + prefix + x["path"]: x for x in builtin["manifests"]}
        require(len(extras) == len(summary["additional"]) and not extras.keys() & builtin_paths.keys(),
                "고지 후보가 중복되었습니다.")
        installed, linked = set(), set()
        for component in source["components"]:
            ref = component["ref"]
            require(ref not in installed, "중복 구성요소입니다.")
            installed.add(ref)
            declared = component["declarations"]
            attention = []
            if not declared or {"NOASSERTION", "UNLICENSED"}.intersection(declared):
                attention.append("선언 확인")
            docs = []
            note = ""
            if component["notice_paths"]:
                kind = "included"
                for path in component["notice_paths"]:
                    linked.add(path)
                    docs.append([path, by_path[path]])
            elif ref in builtin_paths:
                kind = "builtin"
                record = builtin_paths.pop(ref)
                require(record["sha256"] == component["manifest_sha256"], "내장 확장 해시가 다릅니다.")
                docs = [[prefix + p, by_path[prefix + p]] for p in sorted(summary["root_notices"])]
                note = "상위 Git 커밋의 매니페스트와 일치합니다. 상위 고지의 적용 여부를 확인하세요."
            else:
                require(ref in extras, "출처 대조가 누락된 항목입니다.")
                extra = extras.pop(ref)
                require(all(component.get(k) == extra.get(k) for k in
                            ("name", "version", "declarations", "manifest_sha256")), "추가 검토의 설치 정보가 다릅니다.")
                kind = "own" if extra["kind"] in OWN else "supplemental"
                for item in extra["notices"]:
                    docs.append([item["path"], _document(item["file"], item["sha256"], files, seen)])
                if kind == "own":
                    note = ("제품 식별자입니다. 파일 수에 중복 반영하지 않습니다." if not extra["installed"]
                            else f'원본과 같은 파일 {extra["direct"]}개, 변환을 재현한 파일 {extra["transformed"]}개입니다.')
                else:
                    note = extra.get("repository_check", {}).get("basis", "고지 후보와 설치 위치의 관계를 확인하세요.")
                    if "repository_check" in extra:
                        attention.append("커밋 확인")
                    if not docs:
                        attention.append("원문 없음")
                    if extra.get("owner_declaration") and declared and extra["owner_declaration"] not in declared:
                        attention.append("상위 선언과 다름")
                    if extra["missing"] or extra["changed"] or extra["not_checked"]:
                        attention.append("파일 차이")
                    note += " 대조 원본 " + extra["owner"]
            counts[kind] += 1
            rows.append(dict(kind=kind, name=component["name"], version=component["version"], ref=ref,
                             declared=declared, attention=attention, note=note, docs=docs))
            if kind in ("supplemental", "own"):
                rows[-1]["detail"] = "ref-" + digest((platform + "/" + ref).encode())

        require(not extras and not builtin_paths and len(rows) == summary["components"]
                and len(rows) == delivery["platforms"][platform]["components"]
                and counts["included"] == summary["directly_linked"]
                and counts["builtin"] == summary["upstream_candidates"], "대조 결과와 구성요소 수가 다릅니다.")
        leftovers = pins.keys() - linked
        require(leftovers == set(source["unmatched_notice_paths"]), "고지 미연결 경로가 다릅니다.")
        for path in sorted(leftovers):
            rows.append(dict(kind="orphan", name=path.rsplit("/", 1)[-1], ref=path, docs=[[path, by_path[path]]],
                             note="파일명으로 수집한 항목입니다. 실제 고지문인지 원문을 확인하세요."))
        subs = summary["submanifests"]
        paths = source["manifest_files_without_name_or_version"]
        require(subs["targets_checked"] and sorted(s["path"] for s in subs["rows"]) == sorted(paths)
                and len(set(paths)) == len(paths), "하위 매니페스트 분류가 일치하지 않습니다.")
        for s in subs["rows"]:
            owner = s.get("owner_ref")
            require(not owner or owner in installed, "확인되지 않은 상위 구성요소입니다.")
            note = "상위 구성요소 " + (owner or "확인 필요")
            for issue in s["missing_targets"]:
                note += f' · {issue["field"]} 경로에 파일 없음　{issue["target"]}'
            rows.append(dict(kind="sub", name=s["category"], ref=s["path"], docs=[],
                             note=note, sha256=s["sha256"],
                             attention=["하위 경로 확인"] if s["requires_review"] else []))
        counts.update(orphan=len(leftovers), sub=len(paths))
        result["platforms"][platform] = dict(archive_sha256=archive, components=len(installed), counts=dict(counts),
                                             subcategories=subs["counts"], rows=rows)
    result["text_files"] = len(seen)
    return result


def render(catalog):
    from base64 import b64encode
    template = Path(__file__).with_name("ide_notice_catalog.html").read_text(encoding="utf-8")
    # A manifest string must never end an inline data block or become executable markup.
    data = json.dumps(catalog, sort_keys=True, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", template, re.S)
        template = template.replace("{{" + tag + "}}", b64encode(sha256(body.encode()).digest()).decode())
    return template.replace("{{catalog}}", data).encode()
