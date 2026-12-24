"""Offline, searchable evidence for the Python classroom evaluation."""
from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re
from string import Template

from delivery_pip import PREFIX as PIP_FOLDER, STATUS as PIP_STATUS

TEMPLATE = Path(__file__).with_name("delivery_review.html")


def catalog(report, evidence):
    rows = []

    def add(group, name, version, location, label, status, originals=()):
        # No link is taken directly from package metadata. Only text files
        # under the generated notice tree can be targets in the search results.
        links = []
        for title, path in originals:
            if (path not in evidence or not re.fullmatch(r"notices/[a-zA-Z0-9_./+-]+\.txt", path)
                    or any(p in ("", ".", "..") for p in path.split("/"))):
                raise ValueError("고지 원문 경로가 일치하지 않습니다.")
            links.append([title, path])
        rows.append(dict(group=group, name=name, version=version, path=location,
                         label=label, status=status, links=links))

    for wheel in report["wheels"]["components"]:
        flag = "자체 제품" if wheel["first_party"] else "동봉" if wheel["notices"] else "원문 확인"
        add("교수자 키트", wheel["name"], wheel["version"], wheel["path"],
            wheel["declared"], flag, [(Path(p).name.removesuffix(".txt"), p) for p in wheel["notices"]])
    supplement = report["graders"].get("pip_source")
    if (report["release"] in {"R9.0", "R9.5"}) != bool(supplement):
        raise ValueError("배포 버전과 pip 고지 자료를 확인하세요.")
    sources = {}
    if supplement:
        if supplement["shipped_in_grader"] is not False:
            raise ValueError("pip 소스 고지는 별도 검토 자료입니다.")
        source = json.loads(evidence[supplement["review_path"]])
        sources = {(item["name"], item["version"]): [
            (Path(n["source"]).name, PIP_FOLDER + n["path"]) for n in item["notices"]
        ] for item in source["vendors"]}
    for image in report["graders"]["images"]:
        group = "채점기 " + image["arch"]
        folder = image["inventory_path"].rsplit("/", 1)[0] + "/"
        inv = json.loads(evidence[image["inventory_path"]])
        packages = {p["notice"]: p for p in inv["debian_packages"]}
        for path in sorted(inv["notices"]):
            item = packages.get(path)
            name = item["name"] if item else Path(path).stem
            version = item["version"] if item else {"CPython": image["python_version"],
                                                     "pip": image["pip_version"]}.get(name, "")
            add(group, name, version, path, "Debian" if item else "실행 환경", "동봉", [("원문", folder + path)])
        for item in inv["pip_vendored"]:
            links = sources.get((item["name"], item["version"]), [])
            if supplement and not links:
                raise ValueError("pip 내장 라이브러리와 고지 원문이 일치하지 않습니다.")
            add(group, item["name"], item["version"], "pip/_vendor/vendor.txt",
                "pip " + image["pip_version"] + " 내장", PIP_STATUS if supplement else "원문 확인", links)
    ide = report["ide"]
    review = json.loads(evidence[ide["review_path"]])
    index = json.loads(evidence[ide["index_path"]])
    sources = ide.get("sources")
    if (report["release"] == "R9.5") != bool(sources):
        raise ValueError("배포 버전과 IDE 추가 고지를 확인하세요.")
    origins = json.loads(evidence[sources["catalog"]])["platforms"] if sources else {}
    for key, group in (("macos-native", "Mac IDE"), ("linux-native", "Linux IDE")):
        platform = review["platforms"][key]
        paths = index[key]
        linked = set()
        candidates = {r["ref"]: r for r in origins.get(key, {}).get("rows", [])
                      if r["kind"] in {"builtin", "supplemental"}}
        for item in platform["components"]:
            labels = item["declarations"]
            status = ("선언 확인" if not labels or any(x in ("NOASSERTION", "UNLICENSED") for x in labels)
                      else "원문 확인" if not item["notice_paths"] else "동봉")
            links = [(Path(n).name, paths[n]) for n in item["notice_paths"]]
            label = " · ".join(labels)
            if item["ref"] in candidates:
                candidate = candidates.pop(item["ref"])
                kind = "상위 고지 후보" if candidate["kind"] == "builtin" else "별도 원문 후보"
                if status == "원문 확인":
                    status = kind
                label = " · ".join([label or "선언 없음", kind, *candidate["attention"], candidate["note"]])
                links = [(Path(n).name, target) for n, target in candidate["docs"]]
            add(group, item["name"], item["version"], item["ref"], label, status, links)
            linked.update(item["notice_paths"])
        if candidates:
            raise ValueError("설치 구성표에 없는 IDE 고지 후보입니다.")
        for path in sorted(paths.keys() - linked):
            add(group, Path(path).parent.name, "", path, "구성요소 연결 확인", "선언 확인",
                [(Path(path).name, paths[path])])
    for path, dest in index["vsix"].items():
        add("VSIX", Path(path).name, ide["extension"], path,
            "확장 " + ide["extension"] + "에 포함", "동봉", [("원문", dest)])
    for item in report["server"]["python"]:
        label = "교수자 wheel 해시 일치" if item["matched_wheel"] else "서버 설치 후보"
        add("서버 Python", item["name"], item["version"], item["marker"] or "모든 환경",
            label, "설치 목록")
    for item in report["server"]["web"]:
        kind = "개발" if item["dev"] else "선택" if item["optional"] else "일반"
        add("서버 웹", item["name"], item["version"],
            ("직접" if item["direct"] else "간접") + " · " + kind + " · " + item["path"],
            item["declared"], "설치 목록")
    return rows


def render(report: dict, evidence: dict[str, bytes]) -> bytes:
    if (report["production_approved"] is not False or report["license_review_complete"] is not False
            or report["server"]["release"]["production_approved"] is not False):
        raise ValueError("평가용 자료만 만들 수 있습니다.")
    rows = catalog(report, evidence)
    ide, images, server = report["ide"], report["graders"]["images"], report["server"]
    platforms = ide["platforms"]
    mac, linux = platforms["macos-native"], platforms["linux-native"]
    artifacts = list(report["kits"].items()) + [(a["path"], a["sha256"]) for a in ide["artifacts"]]
    artifacts.append(("기관 ZIP 내부 · 서버 설치본", server["sha256"]))
    artifacts.extend(("기관 ZIP 내부 · " + a["path"], a["sha256"]) for a in images)
    supplement = report["graders"].get("pip_source")
    if supplement:
        artifacts.append((supplement["path"], supplement["sha256"]))
    sources = ide.get("sources")
    if sources:
        artifacts.extend([(sources["ubuntu_path"], sources["ubuntu_sha256"]),
                          (sources["path"], sources["sha256"])])
    hashes = "".join(f"<dt>{escape(name)}</dt><dd><code>{escape(pin)}</code></dd>" for name, pin in artifacts)
    third_party = [r for r in report["wheels"]["components"] if not r["first_party"]]
    sign = ("임시 서명(adhoc) · 내부 무결성 검사 통과" if
            report["mac"]["signature"] == "adhoc" and report["mac"]["deep_strict"] is True
            else "이 자료를 생성한 환경에서 서명 검사 미실시")
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    catalogs = [(i["inventory_path"], "채점기 " + i["arch"]) for i in images]
    if supplement:
        catalogs.append((supplement["review_path"], "pip 소스 대조표"))
    if sources:
        catalogs += [(sources["catalog"], "IDE 추가 고지 색인"), (sources["report"], "외부 패키지 대조표"),
                     (sources["builtin"], "내장 구성요소 대조표")]
    catalogs += [(mac["sbom_path"], "Mac 구성표"), (linux["sbom_path"], "Linux 구성표"),
                 (ide["index_path"], "고지 색인"), (ide["review_path"], "IDE 전체 분석"),
                 (ide["priority_path"], "IDE 확인 목록")]
    if not all(p in evidence and re.fullmatch(r"notices/[\w.-]+(?:/[\w.-]+)+\.(?:json|txt)", p)
               and ".." not in p for p, _ in catalogs):
        raise ValueError("참조하는 검토 파일을 확인하세요.")
    links = "".join(f'<a href="{escape(p)}">{escape(title)}</a>' for p, title in catalogs)
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        release=escape(report["release"]), sign=sign, hashes=hashes, resources=links,
        wheel_count=len(third_party), wheel_match=sum(bool(w["notices"]) for w in third_party),
        wheel_notices=sum(len(w["notices"]) for w in third_party), image_count=len(images),
        image_notices=sum(i["notice_count"] for i in images),
        unique_ide=sources["unique_texts"] if sources else ide["unique_notices"],
        ide_count_note=(f'설치본과 보완 자료의 원문 경로 {sources["text_files"]}개에서 중복 제외'
                        if sources else '동일한 파일은 한 번만 보관'),
        pip_note=(f'두 채점기의 pip 내장 라이브러리 {supplement["vendor_count"]}개를 소스와 대조했습니다. '
                  f'고지 원문 {supplement["notice_count"]}개는 pip 소스에서 가져온 검토 자료입니다. '
                  '채점기에는 포함되지 않으므로 배포 조건을 확인하세요.' if supplement else
                  f'채점기마다 pip 내장 라이브러리 {images[0]["pip_vendored_count"]}개의 개별 고지를 확인하세요.'),
        pip_button="pip 소스 고지" if supplement else "pip 내장 목록",
        pip_filter=f'choice==="pip"?"{PIP_STATUS}":' if supplement else "",
        version=escape(ide["extension"]),
        ide_note=('설치본의 직접 고지 외에 내장 구성요소의 상위 고지와 외부 패키지의 별도 원문을 연결했습니다. '
                  '두 종류 모두 적용 범위를 확인할 후보입니다. 원문 미연결은 각 플랫폼의 자체 구성요소 '
                  f'{sources["counts"]["macos-native"]["own"]}곳입니다. Ubuntu 학생 ZIP은 서명 전 평가판입니다.'
                  if sources else f'고지 경로가 연결되지 않은 IDE 구성요소는 Mac {mac["without_notice_paths"]}곳, '
                  f'Linux {linux["without_notice_paths"]}곳입니다. 자체 모듈과 중복 설치도 포함됩니다.'),
        py=len(server["python"]), web=len(server["web"]), dev=sum(x["dev"] for x in server["web"]),
        optional=sum(x["optional"] for x in server["web"]), commit=escape(server["release"]["source_commit"][:12]),
        source="변경 사항 포함" if server["release"]["modified"] else "커밋 기준",
        data=data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e"),
    ).encode("utf-8")
