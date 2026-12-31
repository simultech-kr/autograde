"""Compare the Mac bicycle web and browser runtimes with local review material.

The caller authenticates the enclosing app and reference report. No npm install,
JS execution, archive extraction to disk, network access or license decision.
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import file_digest, sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile

if __package__:
    from . import bicycle_web_runtime as runtime, mac_trial_lab_evidence as lab
    from . import next_semver_rebuild as semver
else:
    import bicycle_web_runtime as runtime
    import mac_trial_lab_evidence as lab
    import next_semver_rebuild as semver

SOURCE = "Room/Autograde-Institution-Python/source"
WEB = SOURCE + "/web"
STUDENT = "Room/Samples/student/Autograde-Student-Bicycle.zip"
PRACTICE = "c4bbbb7501e1fa0e23b375f6096cd681a947490046a9407eb4a54b10a11d1e42"
SEMVER = semver.TARGET.relative_to("node_modules").as_posix()


def _check(ok, what):
    if not ok:
        raise ValueError(f"Mac 웹 검토 자료가 일치하지 않습니다. {what}")


def _digest(data):
    return sha256(data).hexdigest()


def _notice(key, text, files):
    _check(key == f"notices/{_digest(text)}.txt" and text.strip(), "고지 원문")
    _check(files.setdefault(key, text) == text, "고지 중복")


def _row(item, group, origin, evidence, note, extra=()):
    issues = list(dict.fromkeys([*item["issues"], *extra]))
    if not item["version"] and not any("버전" in issue for issue in issues):
        issues.append("구성요소의 버전 근거를 확인하세요.")
    if not item["declared"]:
        issues.append("고지 원문에서 적용 라이선스 및 배포 조건 확인")
    if not item["notices"] and not any("고지" in issue for issue in issues):
        issues.append("적용할 고지 원문을 확인하세요.")
    return dict(group=group, name=item["name"], version=item["version"], origin=origin,
                evidence=evidence, note=note, declared=item["declared"], notices=item["notices"],
                issues=issues, targets=["mac-app"])


def _tar_members(raw, lock, ref):
    _check("sha512-" + b64encode(sha512(raw).digest()).decode() == lock["integrity"]
           == ref["integrity"] and _digest(raw) == ref["evidence"], "npm 원본")
    members = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name.partition("/")[2]
            _check(entry.isfile() and not entry.issparse() and "\\" not in entry.name
                   and all(p not in ("", ".", "..") for p in name.split("/"))
                   and name not in members, "npm 파일 경로")
            # The shipped runtime omits source maps and type declarations.
            if not name.endswith((".map", ".d.ts", ".d.cts", ".d.mts")):
                members[name] = _digest(archive.extractfile(entry).read())
    return members


def _replacement(members, receipt):
    prefix = "dist/compiled/semver/"
    _check({k.removeprefix(prefix): v for k, v in members.items() if k.startswith(prefix)}
           == semver.ORIGINAL and receipt["original"]["files_sha256"] == semver.ORIGINAL
           and receipt["replacement"] == {"component": "semver@7.8.6", "files_sha256": semver.UPDATED}
           and receipt["license"] == "ISC" and receipt["action"] == "verify"
           and receipt["ok"] is True, "semver 교체 기록")
    members.update({prefix + k: v for k, v in semver.UPDATED.items()})


def _verify_tree(directory, expected):
    _check(directory.is_dir() and not directory.is_symlink(), "웹 모듈 디렉터리")
    found = set()
    for path in directory.rglob("*"):
        _check(not path.is_symlink(), "웹 모듈 링크")
        if path.is_dir():
            continue
        key = path.relative_to(directory).as_posix()
        _check(path.is_file() and path.stat().st_nlink == 1 and key in expected, "웹 모듈 파일")
        with path.open("rb") as stream:
            _check(file_digest(stream, "sha256").hexdigest() == expected[key], key)
        found.add(key)
    _check(found == expected.keys(), "웹 모듈 누락")


def _packages(resources, components):
    web = resources / WEB
    runtime._pinned(web / "package.json", runtime.PACKAGE)
    runtime._pinned(web / "package-lock.json", runtime.LOCK)
    lock = json.loads((web / "package-lock.json").read_bytes())["packages"]
    receipt = json.loads((resources / "Engine/Web/web-runtime.json").read_bytes())
    shipped = {key.removeprefix("node_modules/"): pkg for key, pkg in lock.items()
               if key and not pkg.get("dev") and not pkg.get("optional")}
    _check(receipt["offline_sha256"] == runtime.ARCHIVE and receipt["lock_sha256"] == runtime.LOCK
           and receipt["packages"] == len(shipped) and receipt["modules"] == {
               name: {k: pkg[k] for k in ("version", "license", "integrity")}
               for name, pkg in shipped.items()}, "웹 모듈 목록")
    refs = {c["origin"]: c for c in components if c["group"] == "npm"}
    expected = {}
    packages = {}
    with runtime.OFFLINE.open("rb") as stream:
        _check(file_digest(stream, "sha256").hexdigest() == runtime.ARCHIVE, "Mac 오프라인 ZIP")
        with ZipFile(stream) as bundle:
            for name, pkg in shipped.items():
                ref = refs["node_modules/" + name]
                _check(ref["name"] == name and ref["version"] == pkg["version"]
                       and ref["declared"] == pkg["license"], "npm 식별 정보")
                raw = bundle.read("npm/" + name + "/" + pkg["resolved"].rsplit("/", 1)[1])
                members = _tar_members(raw, pkg, ref)
                if name == "next":
                    _replacement(members, receipt["embedded_semver"])
                expected.update({name + "/" + k: v for k, v in members.items()})
                packages[name] = ref
    _verify_tree(web / "node_modules", expected)
    return packages, expected


def _notices(ref, reference, parent, expected, files):
    sources = ref["notice_sources"]
    _check(set(ref["notices"]) == {source["file"] for source in sources}, "고지 목록")
    for source in sources:
        key = source["file"]
        _check(re.fullmatch(r"notices/[a-f0-9]{64}\.txt", key), "고지 경로")
        if source["kind"] == "package":
            _check(expected.get(parent + "/" + source["origin"]) == Path(key).stem, "내장 고지")
        else:
            _check(source["kind"] == "supplement", "고지 출처")
        _notice(key, (reference / key).read_bytes(), files)
    if any(s["kind"] == "supplement" for s in sources):
        return " R10.49.32 별도 수집 원문을 포함합니다."
    return ""


def _web(resources, reference, components, files):
    packages, expected = _packages(resources, components)
    rows = []
    for name, ref in packages.items():
        note = "잠금 파일과 R10.49.32 npm 원본을 대조하고 소스 맵·타입 선언을 제외한 배포 파일을 확인했습니다."
        if name == "next":
            note += " 내장 semver는 교체본으로 확인했습니다."
        note += _notices(ref, reference, name, expected, files)
        key = name + "/package.json"
        rows.append(_row(ref, "mac-web", WEB + "/node_modules/" + key, expected[key], note))

    nested = [c for c in components if c["group"] == "npm-nested"
              and c["origin"].startswith("next/dist/compiled/")]
    origins = {key for key in expected if key.startswith("next/dist/compiled/")
               and key.endswith("/package.json")}
    # ES module marker with no package identity. Satori only ships a license.
    origins.remove("next/dist/compiled/@babel/runtime/helpers/esm/package.json")
    origins.add("next/dist/compiled/@vercel/og/satori/LICENSE")
    _check(len(nested) == len(origins) and {c["origin"] for c in nested} == origins, "Next.js 내장 목록")
    for ref in nested:
        key = ref["origin"]
        _check(ref["parent_sha256"] == packages["next"]["evidence"], "Next.js 원본")
        if key == SEMVER + "/package.json":
            _check(ref["evidence"] == semver.ORIGINAL["package.json"] and ref["name"] == "semver"
                   and ref["version"] == "7.3.2"
                   and ref["declared"] == "ISC", "semver 원본")
            ref = dict(ref, version="7.8.6", issues=[*ref["issues"], "변경한 내장 코드의 사용 조건과 고지 범위를 검토하세요."])
            key = SEMVER + "/index.js"
            note = "Next.js 내장 7.3.2를 7.8.6으로 교체한 기록과 코드·명세·고지 파일 3개를 대조했습니다."
        else:
            _check(expected[key] == ref["evidence"], "Next.js 내장 파일")
            note = ("Next.js 배포 파일과 대조했습니다. 버전은 R10.49.32의 내장 구성요소 검토 자료 기준입니다."
                    if ref["version"] else "Next.js 배포 파일과 대조했습니다. 독립 버전은 확인하지 못했습니다.")
            if key.endswith("/LICENSE"):
                note += " 근거 지문은 내장 고지 원문입니다."
        note += _notices(ref, reference, "next", expected, files)
        rows.append(_row(ref, "mac-web-nested", WEB + "/node_modules/" + key, expected[key], note))
    return rows


def _browser_data(html, tree):
    data = json.loads(html.partition(b'id="data">')[2].partition(b"</script>")[0])
    _check(lab._embedded(data) == tree, "실습 런타임")
    texts = {f"notices/{_digest(n['text'].encode())}.txt": n["text"].encode() for n in data["notices"]}
    _check(len(texts) == len(data["notices"]), "실습 고지 중복")
    return texts


def _browser(resources, reference, components, files):
    practice = (resources / "Practice.html").read_bytes()
    with ZipFile(resources / STUDENT) as student:
        _check(_digest(practice) == PRACTICE and student.read(lab.HTML) == practice, "학생 실습 사본")
    tree = json.loads((reference / "browser/index.json").read_bytes())["runtime_tree_sha256"]
    texts = _browser_data(practice, tree)
    generic = resources / SOURCE / "release/Autograde-Python-Lab.zip"
    runtime._pinned(generic, lab.LAB_PIN)
    with ZipFile(generic) as archive:
        subset = _browser_data(archive.read(lab.HTML), tree)
    refs = [c for c in components if c["group"] == "browser"]
    _check(subset.keys() <= texts.keys() == {k for c in refs for k in c["notices"]}, "실습 고지 목록")
    rows = []
    for ref in refs:
        _check(f"notices/{ref['evidence']}.txt" in ref["notices"], "실습 주 고지")
        for key in ref["notices"]:
            _notice(key, texts[key], files)
        note = ("Practice.html과 학생 ZIP의 실습 파일이 같습니다. 일반 실습 ZIP과도 Pyodide 파일 5개를 대조했습니다. "
                "근거 해시는 주 고지 원문입니다. 내장 코드의 독립 버전은 확인하지 않았습니다.")
        extra = []
        if not set(ref["notices"]) <= subset.keys():
            extra.append("일반 실습 ZIP은 설치용 템플릿입니다. 서버가 학생용 ZIP을 만들 때 이 고지를 추가합니다. 학생용으로 배포하는지 확인하세요.")
        rows.append(_row(ref, "mac-browser", "Practice.html", ref["evidence"], note, extra))
    return rows


def collect(resources: Path, reference: Path, files: dict[str, bytes]) -> list[dict]:
    """Return reviewed file evidence only after both sets have been matched."""
    components = json.loads((reference / "report.json").read_bytes())["components"]
    additions = {}
    resources = Path(os.path.abspath(resources))
    rows = _web(resources, reference, components, additions)
    rows.extend(_browser(resources, reference, components, additions))
    _check(all(files.get(k, v) == v for k, v in additions.items()), "고지 키 충돌")
    files.update(additions)
    return rows
