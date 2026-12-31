"""Evidence specific to the reviewed .49 server, its web vendor override and npm sources."""
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
import tarfile
from zipfile import ZipFile

from scripts import next_semver_rebuild as replacement
from scripts.institution_packages import digest, require, _inspect_wheel


def _local(rows, kits):
    # Reconcile the exact changed JS, unchanged license and the original installed wheel.
    semver, = [r for r in rows if r["name"] == "semver" and r["group"] == "npm-nested" and r["issues"]]
    owner, = [r for r in rows if r["group"] == "server"]
    raw, inputs = None, {}
    for ed, package in kits.items():
        with tarfile.open(fileobj=BytesIO(package), mode="r:gz") as tar:
            def read(path):
                return tar.extractfile("Autograde-Institution-Python/" + path).read()
            vendor = Path(semver["origin"]).parent
            pins = {n: digest(read((vendor / n).as_posix())) for n in replacement.UPDATED}
            require(semver["version"] == "7.8.6" and semver["declared"] == "ISC" and
                    pins == replacement.UPDATED and pins["index.js"] == semver["evidence"] and
                    semver["notices"] == [f"notices/{pins['LICENSE']}.txt"] and
                    pins["LICENSE"] == replacement.ORIGINAL["LICENSE"], "교체한 semver와 고지 원문을 확인하세요.")
            installed = read(owner["origin"])
            require(digest(installed) == owner["evidence"] and (raw is None or installed == raw),
                    "설치판의 서버 wheel이 다릅니다.")
            raw = installed
            inputs[ed] = digest(package)
    require(set(inputs) == {"standard", "google"}, "두 설치판을 확인하세요.")
    inspected, texts = _inspect_wheel(Path(owner["origin"]).name, raw, local=True)
    require(len(inspected) == 1 and not texts and not inspected[0]["notices"]
            and not inspected[0]["declared"] and not owner["declared"], "자체 서버의 고지 파일을 확인하세요.")
    with ZipFile(BytesIO(raw)) as whl:
        files = {p.rsplit("/", 1)[1]: whl.read(p) for p in whl.namelist() if ".dist-info/" in p}
        meta = BytesParser().parsebytes(files["METADATA"], headersonly=True)
        require((meta["Name"], meta["Version"]) == (owner["name"], owner["version"])
                and not any(meta.get(k) for k in ("License", "License-Expression", "License-File"))
                and not owner["notices"], "자체 서버 배포 선언을 다시 검토하세요.")
        evidence = {p: digest(v) for p, v in files.items()}
    return {
        owner["reference_id"]: dict(
            summary="표준판과 Google 연동판의 자체 서버 wheel이 일치합니다. 패키지 명세에 사용 조건이나 별도 고지 파일 선언이 없습니다.",
            remaining="제품 책임자가 권리 주체와 기관의 설치·복제·갱신 범위를 확정하고 계약 문서와 대조하세요.",
            sources=[owner["origin"]], server_sha256=inputs, metadata_sha256=evidence,
            license_declaration=None, wheel_sha256=digest(raw)),
        semver["reference_id"]: dict(
            summary="Next.js 내장 semver 7.3.2를 교체하는 7.8.6 코드와 명세를 두 판에서 확인했습니다. 교체 전후 ISC 고지 파일은 동일합니다.",
            remaining="변경한 내장 코드의 고지와 별도로 설치되는 semver의 고지를 함께 대조하고 납품본의 교체 기록을 확인하세요.",
            sources=[semver["origin"], "next/dist/compiled/semver/LICENSE"],
            server_sha256=inputs, original=replacement.ORIGINAL, replacement=replacement.UPDATED,
            effective_installation_inspected=False),
    }


def _web(rows, items, missing, medium):
    available = {p["sha256"]: p for p in medium["packages"] if p["kind"] == "npm"}
    index = {(r["group"], r["name"]): r for r in rows if r["issues"]}
    result = {}
    for old in items:
        row = index[old["group"], old["name"]]
        identity = row["reference_id"]
        require(identity not in result and all(row[k] == old[k] for k in
                ("version", "evidence", "declared", "notices")), "이전 웹 근거가 현재 목록과 다릅니다.")
        if old["group"] == "npm":
            host, prefix = row, ""
        else:
            name, rest = old["entry"].split("/", 1)
            host, = [r for r in rows if r["group"] == "npm" and r["name"] == name]
            prefix = rest.rsplit("/", 1)[0] + "/"
        package = available[host["evidence"]]
        require(package["name"] == host["name"] and package["version"] == host["version"]
                and all(package["matched_files"][prefix + path] == pin
                        for path, pin in old["installed_files"].items()),
                "실제 압축 파일과 고지 근거가 다릅니다.")
        if old["group"] == "npm-nested":
            require(old["entry_sha256"] == old["evidence"], "내장 파일 근거가 다릅니다.")
        if identity in missing:
            detail = missing[identity]
        else:
            detail = dict(summary=old["finding"], remaining=old["remaining"],
                          sources=["web/index.json"] + ["web/" + p for p in old["supporting_files"]
                                                      if p.endswith((".json", ".txt"))])
        result[identity] = dict(**detail, matched_entry=old["entry"],
                                verified_web_files=len(old["installed_files"]),
                                archive_sha256=host["evidence"], archive_member=package["member"],
                                notice_sources=old["notice_sources"], actual_archives=package["targets"])
    require(len(result) == 25 and set(missing) <= result.keys(), "웹 검토 근거가 누락되었습니다.")
    return result


def collect(components, kits, items, medium, browser, wheels, missing):
    data = {}
    for subset in (browser, wheels, _local(components, kits), _web(components, items, missing, medium)):
        require(data.keys().isdisjoint(subset), "같은 검토 항목이 반복됩니다.")
        data.update(subset)
    require(len(data) == 38 and data.keys() == {r["reference_id"] for r in components if r["issues"]},
            "38개 검토 항목과 근거 파일이 일치하지 않습니다.")
    return data


def other_files(medium, components, arm):
    """Avoid equating a new platform build with its siblings, even if versions agree."""
    known = {r["evidence"] for r in components if r["group"] in ("npm", "python")}
    result = {}
    for item in medium["packages"]:
        pin = item["sha256"]
        if pin in known:
            continue
        count = len(item["included_notices"])
        if pin in arm:
            detail = arm[pin]
        else:
            require(count, "추가 고지 근거가 누락되었습니다.")
            if item["role"] == "qa":
                note = "시험에 사용하는 도구입니다."
                action = "시험 도구를 함께 전달하는 경우 해당 원문과 실제 전달 범위를 확인하세요."
            elif item["native_files"]:
                note = "네이티브 파일의 지문을 확인했습니다."
                action = "CPU와 운영체제에 맞는 내장 라이브러리의 출처와 추가 고지를 확인하세요."
            else:
                note = "선택 의존성으로 포함된 파일입니다."
                action = "전달하는 파일에 원문을 함께 제공하는지 확인하세요."
            detail = dict(summary=f"{note} 패키지에서 고지 관련 파일 {count}개를 확인했습니다.",
                          remaining=action, sources=[item["member"]])
        result[pin] = detail
    require(len(result) == 12 and len(arm) == 2 and arm.keys() <= result.keys(), "추가 파일 목록이 다릅니다.")
    return result
