"""Reinspect the five .49 wheel questions from pinned local copies, without installing.

The older transfer archives are byte sources only. Every wheel must match
the current inventory on both edition and platform. A producer declaration,
a symbol match and a local installation are deliberately separate facts.
"""
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

from scripts import build_portal_inventory as inventory
from scripts import coaching_wheel_sources as coaching
from scripts import institution_wheel_lineage as lineage
from scripts import maintenance_notices
from scripts.institution_packages import MIB, _inspect_wheel, digest, require


SAMPLES = "python-offline-1049-3"
ARCHIVES = {key.removeprefix("R10.49.17-"): pin for key, pin in maintenance_notices.PACKS.items()
            if key.startswith("R10.49.17-")}
ASN1 = "pyasn1_modules-0.4.2-py3-none-any.whl"
ASN1_PIN = "29253a9207ce32b64c3ac6600edc75368f98473906e8fd1043bd6b5b1de2c14a"
ASN1_NOTICE = "2aad5fc00f705c4a1addb83eed10a6a75d286a3779f0cf8519d87e62bc4735fd"
EXPECTED = {
    "component-0235": ("cffi", "macos-arm64"),
    "component-0236": ("cffi", "ubuntu-amd64"),
    "component-0239": ("cryptography", "macos-arm64"),
    "component-0240": ("cryptography", "ubuntu-amd64"),
    "component-0252": ("pyasn1-modules", "any"),
}


def _reference(raw):
    size, pin = inventory.INPUTS[inventory.REFERENCE][2:]
    require(len(raw) == size and digest(raw) == pin, "wheel 검토 원본 ZIP을 확인하세요.")
    with ZipFile(BytesIO(raw)) as ref:
        index = json.loads(ref.read("wheels/index.json"))
        documents = index["documents"]
        for path, expected in documents.items():
            require(digest(ref.read("wheels/" + path)) == expected, "네이티브 고지 원문을 확인하세요.")
        supplier = json.loads(ref.read("wheels/native-sources.json"))
    require(len(documents) == 85 and supplier["documents"].items() <= documents.items(),
            "공급자 명세와 고지 원문이 다릅니다.")
    return index, supplier


def _rows(components, index):
    selected = [row for row in components if row["group"] == "python" and row["issues"]]
    rows = {row["reference_id"]: row for row in selected}
    require(len(selected) == len(EXPECTED) and rows.keys() == EXPECTED.keys(),
            "Python 검토 대상 다섯 건과 식별자를 확인하세요.")
    by_key = {(r["name"], r["platform"]): r for r in index["items"]}
    by_key["pyasn1-modules", "any"] = dict(origin=ASN1, evidence=ASN1_PIN, version="0.4.2",
                                          targets=["google/macos-arm64", "google/ubuntu-amd64"])
    for key, (name, platform) in EXPECTED.items():
        row = rows[key]
        prior = by_key[name, platform]
        require(row["name"] == name and row["note"].endswith(" · " + prior["origin"])
                and all(row[k] == prior[k] for k in ("evidence", "targets", "version")),
                "wheel의 이름과 적용 환경, 버전, 지문을 확인하세요.")
        yield key, row, prior, platform


def _samples(folder, rows):
    # Keep only five wheels. Hash each entire bundle before touching its directory.
    samples = {}
    require(ARCHIVES.keys() == {target for _, row, _, _ in rows for target in row["targets"]},
            "wheel 대조 대상 네 환경을 확인하세요.")
    for target, pin in sorted(ARCHIVES.items()):
        path = folder / SAMPLES / (target + ".zip")
        try:
            raw = inventory.kit._read(path, 128 * MIB)
        except (OSError, ValueError):
            raise ValueError(f"{SAMPLES}/{target}.zip 원본을 확인하세요.") from None
        require(digest(raw) == pin, f"{target} 의존성 ZIP의 지문이 다릅니다.")
        with ZipFile(BytesIO(raw)) as archive:
            for key, row, prior, _ in rows:
                member = "wheels/" + prior["origin"]
                count = archive.namelist().count(member)
                require(count == int(target in row["targets"]), "wheel의 설치 환경과 적용 범위가 다릅니다.")
                if count:
                    payload = archive.read(member)
                    require(digest(payload) == row["evidence"], "wheel의 SHA-256이 다릅니다.")
                    samples[key] = payload
        del raw
    return samples


def _asn1(result, data, prefix):
    notice = data[prefix + "licenses/LICENSE.txt"]
    require(digest(notice) == ASN1_NOTICE and notice.count(b"  * Redistributions ") == 2
            and result["metadata_license"] == "BSD" and not any(
                name.endswith((".so", ".dylib", ".dll")) for name in data), "BSD 고지와 조건을 확인하세요.")
    result.update(
        summary="Google 연동판의 Mac과 Ubuntu에서 같은 wheel을 확인했습니다. 메타데이터는 BSD로 표기하며 "
                "고지 원문에는 소스와 바이너리 재배포 조건이 각각 한 항목씩 있습니다.",
        remaining="고지 원문을 대조해 BSD-2-Clause 분류와 실제 배포 형태에 따른 고지 위치를 확정하세요.",
        notice_member=prefix + "licenses/LICENSE.txt", notice_sha256=ASN1_NOTICE,
        redistribution_conditions=2, candidate_expression="BSD-2-Clause",
    )


def _native(result, data, prior, platform, index, supplier):
    name = prior["name"]
    module, = [p for p in data if p.endswith((".so", ".dylib", ".dll"))]
    binary = data[module]
    native = lineage._mach(binary) if platform == "macos-arm64" else lineage._elf(binary)
    native.update(member=module, sha256=digest(binary))
    require(native == prior["native"] and result["record_sha256"] == prior["record_sha256"]
            and result["verified_files"] == prior["files_per_target"], "네이티브 모듈과 RECORD를 확인하세요.")
    facts = dict(native=native, platform=platform)
    if name == "cffi":
        coaching._cffi(facts, data, binary, index["cffi"])
        notices = facts.get("candidate_notices", [])
        if notices:
            facts["workflow_libffi_version"] = index["cffi"]["linux_workflow_libffi"]
            facts["producer_build_attested"] = False
    else:
        binding = supplier["wheel_bindings"][platform]
        require(binding["wheel_sha256"] == result["wheel_sha256"]
                and all(digest(data[path]) == pin for path, pin in binding["sboms"].items()),
                "설치 wheel과 공급자 명세가 다릅니다.")
        coaching._crypto(facts, data, binary, supplier)
        notices = facts.pop("notices")
        facts["supplier_scope"] = supplier["scope"]
        result["sources"].append("wheels/native-sources.json")
    result["sources"].append("wheels/index.json")
    files = {"wheels/" + p: index["documents"][p] for p in sorted(notices)}
    result.update(summary=facts.pop("finding"), native_notice_files=list(files), native_notice_sha256=files, **facts)


def collect(components, folder, reference=None):
    """Return JSON-ready evidence by reference_id for the pinned .49 portal report."""
    folder = Path(os.path.abspath(folder))
    if reference is None:
        name = inventory.REFERENCE
        reference = inventory.kit.snapshot(folder, {name: inventory.INPUTS[name]})[name]
    index, supplier = _reference(reference)
    rows = list(_rows(components, index))
    samples = _samples(folder, rows)
    results = {}
    for key, row, prior, platform in rows:
        raw, filename = samples[key], prior["origin"]
        (component,), texts = _inspect_wheel(filename, raw)
        declared = "" if filename == ASN1 else component["declared"]
        require(all(row[k] == component[k] for k in ("name", "version", "evidence"))
                and row["declared"] == declared
                and row["notices"] == sorted("notices/" + digest(body) + ".txt" for body in texts.values()),
                "검토 목록과 wheel의 선언 또는 고지 원문이 다릅니다.")
        prefix = f"{row['name'].replace('-', '_')}-{row['version']}.dist-info/"
        data = lineage._contents(raw, prefix)
        bundles = {f"{SAMPLES}/{target}.zip": ARCHIVES[target] for target in row["targets"]}
        result = dict(wheel=filename, wheel_sha256=digest(raw), record_sha256=digest(data[prefix + "RECORD"]),
                      verified_files=len(data) - 1, metadata_license=component["declared"],
                      sources=[path + "!/wheels/" + filename for path in bundles],
                      sample_archives=bundles, live_host_inspected=False, license_review_complete=False)
        if filename == ASN1:
            _asn1(result, data, prefix)
        else:
            _native(result, data, prior, platform, index, supplier)
        results[key] = result
    return results
