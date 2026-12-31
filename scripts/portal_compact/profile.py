"""Pin installed paths independently of the .51 package, and select review records by bytes."""
from base64 import b64decode
from collections import Counter, defaultdict
from hashlib import sha512
from io import BytesIO
import json
import tarfile
from zipfile import ZipFile

from scripts import build_cohort_receiving as kit
from scripts.institution_packages import digest, require
from scripts.installed_portal import baseline, scan
from scripts.portal_inventory import medium
from scripts.portal_update import ops_release as release

WHEEL = release.WHEEL
INSPECTOR = "7fa598ad5badfd291f53a6db4b86e2d94db648cd537257be180e62e4132da3a6"
TARGETS = ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
FLAGS = dict(trial=True, production_approved=False, redistribution_approved=False, signed=False,
             full_sbom=False, license_review_complete=False)


def previous(folder):
    """Use the frozen board, not the mislabeled release field inside its per-case files."""
    name = "Autograde-Portal-Evidence-" + baseline.VERSION
    data = kit._read(folder / name / (name + ".zip"), 8 << 20)
    require(digest(data) == baseline.EVIDENCE, "이전 배포본의 검토 자료가 다릅니다.")
    with ZipFile(BytesIO(data)) as z:
        reports = {name: json.loads(z.read(name + ".json")) for name in ("review", "inventory", "packages")}
        require(all(v["release"] == baseline.VERSION for v in reports.values())
                and digest(z.read("packages.json")) == baseline.INDEX_PIN, "이전 배포본과 목록을 대조하세요.")
        reports["texts"] = {n: z.read(n) for n in z.namelist() if n.startswith("notices/")}
    path = folder / ("Autograde-Portal-Inspect-" + baseline.VERSION) / ("Autograde-Inspect-" + baseline.VERSION + ".pyz")
    raw = kit._read(path, 2 << 20)
    require(digest(raw) == INSPECTOR, "설치 파일 대조 도구의 지문이 다릅니다.")
    with ZipFile(BytesIO(raw)) as z:
        ref = z.read("reference.json")
    require(digest(ref) == scan.REFERENCE, "설치 파일 기준이 다릅니다.")
    reports["ref"] = json.loads(ref)
    return reports


def server(folder, edition, *, release=release):
    path = folder / f"Autograde-Operations-{edition}-trial.tar.gz"
    blob = kit._read(path, 16 << 20)
    return server_bytes(blob, edition, release=release)


def server_bytes(blob, edition, *, release):
    """Validate a server from an already pinned update without extracting it onto disk."""
    require(digest(blob) == release.ARCHIVES[edition], "수업 운영 시험판의 서버 파일 지문을 확인하세요.")
    core, npm, python = baseline._server(blob, edition)
    core[0]["version"] = release.VERSION
    require(core[1]["origin_sha256"] == release.WHEEL, "서버 프로그램이 기준과 다릅니다.")
    with tarfile.open(fileobj=BytesIO(blob), mode="r:gz") as tar:
        packages = json.load(tar.extractfile(
            "Autograde-Institution-Python/source/web/package-lock.json"))["packages"]
    # No runtime or build dependency in a supported profile may acquire a new edge to these.
    edges = {(name, dep, rel) for name, row in packages.items()
             for rel in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
             for dep in row.get(rel, {}) if dep in baseline.FALLBACK}
    require(edges == {("node_modules/@img/sharp-" + os + "-wasm32", "@img/sharp-wasm32", "dependencies")
                      for os in ("freebsd", "webcontainers")} |
            {("node_modules/@img/sharp-wasm32", "@emnapi/runtime", "dependencies")}
            and packages["node_modules/@img/sharp-freebsd-wasm32"]["os"] == ["freebsd"]
            and packages["node_modules/@img/sharp-webcontainers-wasm32"]["cpu"] == ["wasm32"],
            "웹 선택 패키지의 사용 조건이 바뀌었습니다.")
    return blob, core, npm, python


def select(source, key, raw, core, npm, python):
    """Omit only the five test wheels and two unreachable optional dependencies."""
    index = source["packages"]
    ref = source["ref"]
    require(digest(raw) == index["archives"][key]["sha256"], "원본 설치 패키지의 지문이 다릅니다.")
    records = [p for p in index["packages"] if key in p["targets"]]
    old = {k: ref["components"][k] for k in ref["profiles"][key]}
    active = {k: v for k, v in old.items() if not v.get("fallback")}
    for row in active.values():
        if row["group"] == "source":
            for path in ("release/Autograde-Python-Lab.zip", "release/server-requirements.txt",
                         "web/package-lock.json", "web/package.json", "uv.lock"):
                require(row["files"]["source/" + path] == list(core[0]["files"]["source/" + path]),
                        "설치에 필요한 원본 파일이 바뀌었습니다.")
        elif row["group"] == "semver":
            require(row["origin_sha256"] == core[2]["origin_sha256"], "교체한 웹 프로그램이 다릅니다.")
    picked, omitted, packages = [], [], {}
    with ZipFile(BytesIO(raw)) as z:
        require(sorted(z.namelist()) == sorted(["dependencies.json"] + [p["member"] for p in records]),
                "의존성 파일 개수와 대상이 다릅니다.")
        for item in sorted(records, key=lambda p: p["member"]):
            member, name = item["member"], item["name"]
            body = z.read(member)
            require(digest(body) == item["sha256"], "원본 패키지 지문이 다릅니다.")
            row = {k: item[k] for k in ("member", "kind", "name", "version", "role", "sha256")}
            row["size"] = len(body)
            if item["role"] == "qa":
                require(medium.QA[name] == row["sha256"] and name not in python, "서버 의존성과 시험 도구가 겹칩니다.")
                omitted.append(row)
                continue
            if item["kind"] == "npm":
                lock = npm[item["lock_path"]]
                row["sha512"] = sha512(body).hexdigest()
                require((lock["name"], lock["version"]) == (name, row["version"])
                        and b64decode(lock["integrity"][7:], validate=True).hex() == row["sha512"],
                        "웹 잠금 파일과 압축 파일이 다릅니다.")
                if name in baseline.FALLBACK:
                    require(lock["optional"] is True, "필수 웹 패키지를 제외할 수 없습니다.")
                    omitted.append(row)
                    continue
            else:
                require((item["kind"], item["role"], python.get(name)) == ("wheel", "python", row["version"]),
                        "Python 잠금 파일과 맞지 않습니다.")
            packages[member] = body
            picked.append(row)
    deps = [v for v in active.values() if v["group"] in ("npm", "python")]
    require(Counter(r["sha256"] for r in picked) == Counter(c["origin_sha256"] for c in deps)
            and {p["name"] for p in omitted} == set(medium.QA) | baseline.FALLBACK
            and len(omitted) == 7 and len(picked) == 66 + len(python)
            and {p["name"] for p in picked if p["kind"] == "wheel"} == set(python),
            "설치 후 대조 기준과 배포 파일 구성이 다릅니다.")
    return packages, picked, omitted, set(active), [*core, *deps]


def evidence(source, key, selected, picked, *, release=release):
    catalog = source["inventory"]["components"]
    board = source["review"]["rows"]
    known = {x["id"]: x for x in source["ref"]["review"]}
    require(len(known) == len(board) == 50, "이전 검토 항목을 확인하세요.")
    cases, elsewhere = [], []
    for case in board:
        old = known[case["id"]]
        require(case["sha256"] == old["sha256"], "이전 검토 항목의 지문이 잘못되었습니다.")
        if not selected.intersection(old["keys"]):
            elsewhere.append(case["id"])
            continue
        entry = {k: case[k] for k in ("title", "version", "id", "group", "remaining", "topic", "sha256")}
        entry["prior_board"] = {k: case[k] for k in ("notices", "related", "sources")}
        if entry["id"] == "component-0261":
            entry.update(previous_sha256=entry["sha256"], sha256=release.WHEEL)
        cases.append(entry)
    names = defaultdict(set)
    pins = {p["sha256"] for p in picked}
    ids = set()
    for item in catalog:
        if item["group"] in ("npm", "python") and item["evidence"] not in pins:
            continue
        ids.add(item["reference_id"])
        for path in item["notices"]:
            names[path].add(f'{item["name"]} {item["version"]}'.rstrip())
    for item in source["packages"]["packages"]:
        if item["sha256"] not in pins:
            continue
        ids.add("file-" + item["sha256"])
        for path in item["included_notices"].values():
            names[path].add(f'{item["name"]} {item["version"]}')
    expected = 33 + int(key.startswith("google/")) + int(key.endswith("ubuntu-arm64"))
    require(len(cases) == expected and {r["id"] for r in cases} <= ids and
            {r["sha256"] for r in cases if r["id"] == "component-0261"} == {release.WHEEL},
            "검토 항목과 설치본의 연결이 다릅니다.")
    sections = [f"Autograde {release.VERSION} - bundled and reference notice texts for review\n".encode()]
    for name, labels in sorted(names.items()):
        body = source["texts"][name]
        require(name == f"notices/{digest(body)}.txt", "고지 원문이 달라졌습니다.")
        sections.extend([("\n---- " + ", ".join(sorted(labels)) + "\n" + name + "\n").encode(), body, b"\n"])
    return (dict(release=release.VERSION, profile=key, rows=cases, outside_profile=elsewhere,
                 prior_board_release=baseline.VERSION, prior_board_index="review.json",
                 notice_count=len(names), previous_board_sha256=baseline.EVIDENCE, **FLAGS), b"".join(sections))
