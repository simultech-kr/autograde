"""Join the signed-package observations to the physical containment tree."""
from collections import Counter
import json
from pathlib import PurePosixPath
import re

from scripts.build_compact_portal import encode
from scripts.institution_packages import digest, require
from scripts.portal_components.evidence import pinned
from scripts.portal_followup import arm_node, arm_wheels, npm_origins, registry, releases
from scripts.portal_intake import catalog, notices
from scripts.portal_update import access_release as release

VERSION = release.VERSION
EXTRA = {"component-0093", "component-0043", "component-0114", "component-0201", "component-0221"}


def _sha(item):
    match = [h["content"] for h in item.get("hashes", ()) if h["alg"] == "SHA-256"]
    require(len(match) <= 1, "명세에 지문이 중복됐습니다.")
    return match[0] if match else None


def _physical(parts, packages, targets, profile, parent=None):
    """Use the parent's digest for association, never as a child's signature."""
    for item in parts:
        h = _sha(item)
        if h in packages:
            row = packages[h]
            require(profile in row["targets"] and (item["name"], item["version"]) ==
                    (row["name"], row["version"]) and h not in targets, "명세와 패키지 원본이 다릅니다.")
            targets.add(h)
            yield item["bom-ref"], ("package", h)
            yield from _physical(item.get("components", []), packages, targets, profile, h)
        else:
            if parent is not None:
                yield item["bom-ref"], ("container", parent)
            yield from _physical(item.get("components", []), packages, targets, profile, parent)


def _link(doc, packages, files, *, number=53):
    spec = releases.for_number(number).release
    profiles, links = [], {}
    known = {r["id"] for r in doc["rows"]}
    for source in [*doc["profiles"], {**doc["update"], "key": "update"}]:
        key = source["key"]
        ids = sorted(r["id"] for r in doc["rows"] if (r["update"] if key == "update" else key in r["targets"]))
        require((len(ids) if key != "update" else ids) == source["cases"] and
                spec.DELIVERIES[source["file"]] == source["sha256"], "배포 파일 범위 오류")
        raw = files["review/" + source["bom"]]
        bom = json.loads(raw)
        require(digest(raw) == source["bom_sha256"] and
                _sha(bom["metadata"]["component"]) == source["sha256"], "구성 명세가 다릅니다.")
        targets = set()
        for ident, pair in _physical(bom["components"], packages, targets, key):
            if ident in known:
                require(ident in ids and links.setdefault(ident, pair) == pair, "검토 대상이 다릅니다.")
        require(targets == {h for h, r in packages.items() if key in r["targets"]}, "실제 패키지 누락")
        profiles.append({**source, "cases": ids, "archives": len(targets)})
    return profiles, links


def _supplements(media, cache, files, *, number=53):
    rows = {}
    for reader, folder in ((arm_wheels, cache), (arm_node, cache / "arm-node"),
                           (npm_origins, cache / "npm-origins")):
        added, entries = reader.collect(media, folder, number=number)
        require(not set(entries).intersection(files), "보완 자료 중복")
        require(set(entries) == {path for r in added for path in r["proof"]}, "보완 자료 연결 오류")
        for row in added:
            require(row["id"] not in rows and row["checks"] and row["remaining"], "보완 항목 중복·누락")
            rows[row["id"]] = row
        files.update(entries)
    return rows


def _case(row, link, supplement, files):
    evidence = json.loads(files["review/" + row["path"]])
    require(row == evidence["item"] and row["sha256"] == evidence["evidence"]["sha256"],
            "기존 근거를 확인하세요.")
    if link[0] == "package":
        require(link[1] == row["sha256"], "배포 패키지와 검토 대상의 지문이 다릅니다.")
    if supplement:
        require(supplement["title"] == row["title"], "보완 자료의 대상을 확인하세요.")
    for path in row["notices"] + row["sources"]:
        require("review/" + path in files, "원문과 대조 자료를 확인하세요.")
    return {k: row[k] for k in ("id", "title", "sha256", "group", "targets", "topic", "update",
                                  "version", "summary", "remaining", "notices", "path", "declared")} | {
        "basis": evidence["evidence"], "reference": evidence["unsent_request_draft"],
        "archive_scope": link[0], "archive_sha256": link[1], "additional": supplement,
    }


def collect(media, cache, *, number=53):
    board = releases.for_number(number)
    spec = board.release
    packages, files = registry.audit(media, cache / "registry", number=number)
    by_digest = {row["sha256"]: row for row in packages}
    source = media / board.review / (board.review + ".zip")
    with pinned(source, board.review_sha256, 4 << 20) as original:
        doc = json.loads(original.read("index.json"))
        require(doc["release"] == board.version and all(doc[k] is v for k, v in notices.FLAGS.items()),
                "검토 원본이 다릅니다.")
        # Reuse only data documents, never HTML, scripts or server source.
        for name in original.namelist():
            if name.endswith((".json", ".txt", ".md")):
                files["review/" + name] = original.read(name)
    profiles, links = _link(doc, by_digest, files, number=number)
    others = _supplements(media, cache, files, number=number)
    require(set(others) == EXTRA | {r["id"] for r in doc["rows"] if r["topic"] == "extra"}
            and len(others) == 10, "추가 조사 항목을 확인하세요.")
    rows = [_case(r, links.get(r["id"], ("server", None)), others.get(r["id"]), files) for r in doc["rows"]]
    require(Counter(r["archive_scope"] for r in rows) == {"package": 17, "container": 18, "server": 8}
            and all(r["update"] == (r["archive_scope"] == "server") for r in rows), "검토 범위가 다릅니다.")
    update = catalog.source(media, spec.UPDATE, number)
    with pinned(update, spec.DELIVERIES[spec.UPDATE], 32 << 20) as z:
        for ed, pin in spec.ARCHIVES.items():
            require(digest(z.read(f"server/{ed}.tar.gz")) == pin, "갱신 서버 지문 확인 필요")
    summary = {"signatures": sum(p["signatures"] for p in packages),
               "registry": dict(Counter(p["basis"] for p in packages)),
               "attestations": dict(Counter((p["attestation"] or {}).get("kind", "none") for p in packages)),
               "additional": len(others), "cases": len(rows), "packages": len(packages)}
    if number >= 54:
        from scripts.portal_followup import first_party, worklist
        own = first_party.collect(media, number=number) if number > 54 else first_party.collect(media)
        owned, = [r for r in rows if r["id"] == own["id"]]
        require(owned["sha256"] == own["wheel_sha256"] == spec.WHEEL and own["release"] == board.version,
                "자체 서버 검토 항목과 실제 배포본을 확인하세요.")
        comparison = own["comparison"]
        path = "first-party/changes.json"
        files[path] = encode(own)
        owned["first_party"] = dict(proof=path, previous=own["previous_release"],
                                    previous_sha256=own["previous_wheel_sha256"],
                                    changed=sorted(comparison["changed_payload_members"]),
                                    metadata=sorted(comparison["changed_metadata_members"]),
                                    unchanged=comparison["unchanged_members"])
        if number >= 55:
            owned["first_party"]["added"] = sorted(comparison["added_members"])
        for row in rows:
            team, text = worklist.brief(row, profiles, board, by_digest)
            path = f"worklist/{row['id']}.txt"
            require(path not in files, "요청서 경로가 중복됐습니다.")
            files[path] = text
            row["worklist"] = dict(team=team, path=path)
        summary.update(briefs=len(rows), first_party=1)
    for name, body in files.items():
        path = PurePosixPath(name)
        require(not path.is_absolute() and ".." not in path.parts and path.as_posix() == name and
                re.fullmatch(r"[a-zA-Z0-9_./@-]+\.(?:txt|json|md)", name) and body,
                "검토 자료의 파일명을 확인하세요.")
    index = dict(schema="autograde.sources.v1", release=board.version, summary=summary,
                 profiles=profiles, cases=rows, packages=packages, review_sha256=board.review_sha256,
                 registry_lock_sha256=registry.LOCK_PIN, files={k: digest(v) for k, v in files.items()},
                 **notices.FLAGS)
    return {**files, "index.json": encode(index)}
