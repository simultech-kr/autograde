"""Bind review decisions to the actual seven artifacts, keeping earlier citations separate."""
from collections import Counter, defaultdict
from io import BytesIO
import json
from zipfile import ZipFile

from scripts.build_compact_portal import encode, sums
from scripts.institution_packages import digest, require
from scripts.portal_intake import catalog, intake, notices
from . import cyclonedx as cdx
from . import evidence as ev


def write_bom(files, name, pin, key, parts, version):
    path = "sbom/" + key.replace("/", "-") + ".cdx.json"
    files[path] = encode(cdx.document(name, pin, key, parts, version=version))
    flat = list(cdx.flatten(parts))
    return dict(file=name, sha256=pin, bom=path, bom_sha256=digest(files[path]), components=len(flat),
                libraries=sum(c["type"] == "library" for c in flat))


def installation(media, source, pins, files, ed, target):
    name = catalog.install(ed, target, release=source.number)
    key = ed + "/" + target
    compact = f"Autograde-Compact-{ed}-{target}.zip"
    with ev.original(media, name, pins, source.number) as outer:
        raw = outer.read(compact)
        docs = {k: outer.read(k) for k in ("review.json", "NOTICES.txt")}
        with ZipFile(BytesIO(raw)) as inner:
            require(all(inner.read(k) == v for k, v in docs.items()), "내부 고지문이 외부 파일과 다릅니다.")
        review = json.loads(docs["review.json"])
        cases = {r["id"]: r for r in review["rows"]}
        require(review["profile"] == key and review["release"] == source.release.VERSION and
                review["previous_board_sha256"] == ev.ORIGINAL and len(cases) == len(review["rows"])
                and all(review[k] is v for k, v in notices.FLAGS.items()), "설치본의 검토 정보를 확인하세요.")
        assembly = cdx.Assembly(source, key, cases)
        parts = [cdx.binary(k, outer.read(k)) for k in ("Autograde-Setup.pyz", "Autograde-Operate.pyz")]
        parts.append(assembly.compact(compact, raw, ed))
    require(len(assembly.notices) == review["notice_count"], "고지문 수량이 다릅니다.")
    for path in assembly.notices:
        body = source.texts[path]
        require(path == f"notices/{digest(body)}.txt" and (path + "\n").encode() + body in docs["NOTICES.txt"],
                "현재 설치본의 고지문과 참고 자료가 다릅니다.")
        files["prior/" + path] = body
    for k, v in docs.items():
        files[f"current/{key}/{k}"] = v
    details = write_bom(files, name, pins[name], key, parts, source.release.VERSION)
    details.update(key=key, cases=len(cases), notices=len(assembly.notices),
                   version_sources=dict(Counter(r["version_source"] for r in assembly.evidence.values())))
    return details, assembly


def updater(media, source, pins, files, cases):
    name = catalog.update(release=source.number)
    data = cdx.Assembly(source, "update", cases)
    with ev.original(media, name, pins, source.number) as z:
        parts = [cdx.binary(k, z.read(k)) for k in z.namelist() if k.endswith(".py")]
        for ed in intake.EDITIONS:
            path = "server/" + ed + ".tar.gz"
            part, _ = data.server(path, z.read(path), ed, update=True)
            parts.append(part)
    result = write_bom(files, name, pins[name], "update", parts, source.release.VERSION)
    result["cases"] = sorted(cases.keys() & data.entries.keys())
    return result


LABELS = {"package-archive": "배포 패키지", "package.json": "내장 패키지 명세",
          "license-file": "내장 고지 파일", "source-file": "교체 소스 파일",
          "notice-text": "고지 원문", "server-wheel": "자체 서버 wheel"}


def entry(files, source, record, targets, proof, in_update):
    old = source.match(record)
    ident = record["id"]
    summary = old["summary"]
    if old["comparison"]:
        summary = f"다른 기종의 {old['comparison']} 자료는 비교용입니다. " + summary
    if ident == ev.SERVER:
        summary = "두 판의 서버 wheel이 일치합니다. 버전은 0.1.0으로 같아도 이전 파일과 지문이 달라졌습니다."
    basis = proof["kind"]
    extra = {"prior-reference": "버전은 이전 자료를 참조했습니다. ", "unknown": "버전은 확인되지 않았습니다. "}
    item = {k: record[k] for k in ("id", "group", "title", "version", "topic", "remaining", "sha256")}
    related = [n for ref in old["related"] for n in ref["paths"]]
    direct = list(dict.fromkeys([*old["sources"], *related]))
    sources = ["prior/" + n for n in direct]
    if ident == ev.SERVER:
        sources.insert(0, "current/server-METADATA.txt")
    item.update(summary=f"지문 대상은 {LABELS[basis]}입니다. " + extra.get(proof["version_source"], "") + summary,
                declared=old["declared"], targets=targets, update=in_update, path=f"cases/{ident}.json",
                notices=["prior/" + n for n in old["notices"]], sources=sources)
    require(all(p in files for p in item["notices"] + sources), "참고 파일이 누락되었습니다.")
    draft = "prior/" + old["draft"] if old["draft"] else None
    require(not draft or draft in files, "확인 요청 초안이 없습니다.")
    files[item["path"]] = encode(dict(
        release=source.release.VERSION, item=item, evidence=proof, previous_sha256=record.get("previous_sha256"),
        comparison_only=old["comparison"], unsent_request_draft=draft,
        related=[dict(r, paths=["prior/" + p for p in r["paths"]]) for r in old["related"]],
        original_reviews=[f"current/{k}/review.json" for k in targets], **notices.FLAGS))
    return item


def generate(media, number=52):
    pins = catalog.expected(release=number)
    source = ev.Evidence(media, number)
    files = {"prior/" + k: v for k, v in source.texts.items() if k.startswith("reference/")}
    profiles, cases, proofs, targets = [], {}, {}, defaultdict(list)
    for ed in intake.EDITIONS:
        for target in intake.TARGETS:
            profile, assembly = installation(media, source, pins, files, ed, target)
            profiles.append(profile)
            for key, row in assembly.cases.items():
                proof = assembly.evidence[key]
                require(cases.setdefault(key, row) == row and proofs.setdefault(key, proof) == proof,
                        "설치본 간에 검토 항목이 일치하지 않습니다.")
                targets[key].append(profile["key"])
    update = updater(media, source, pins, files, cases)
    meta, = {server["metadata"] for server in source.server_files.values()}
    files["current/server-METADATA.txt"] = meta
    rows = [entry(files, source, cases[k], targets[k], proofs[k], k in update["cases"])
            for k in source.cases if k in cases]
    counts = Counter(r["topic"] for r in rows)
    require(counts == dict(missing=6, version=8, source=24, extra=5) and len(source.cache) == 96,
            "현재 검토 범위와 실제 ZIP 구성이 다릅니다.")
    files["evidence.sha256"] = sums({k: digest(v) for k, v in files.items()})
    index = dict(release=source.release.VERSION, profiles=profiles, update=update, rows=rows,
                 original_board=ev.ORIGINAL, corrected_board=ev.PIN, evidence_sha256=digest(files["evidence.sha256"]),
                 unique_packages=len(source.cache), counts=counts, **notices.FLAGS)
    files["index.json"] = encode(index)
    return files
