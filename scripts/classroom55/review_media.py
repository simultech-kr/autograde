"""Reconcile on-demand Classroom installers with the receiver and server evidence."""
from io import BytesIO
import json
from zipfile import ZipFile

from scripts import build_classroom55 as kits, build_classroom55_receipt as receipt
from scripts import check_classroom55_components as check
from scripts.classroom55.selector import render
from scripts.delivery_signature.verify import _require


def _listing(media, number, records):
    """Recreate the published listing, including the updater, intake, manifest and selector."""
    board = kits.selected(number)
    spec = board.release
    intake = f"Autograde-Intake-{spec.VERSION}"
    for kind, name, path, pin in (
        ("update", spec.UPDATE, kits.catalog.source(media, spec.UPDATE, number), spec.DELIVERIES[spec.UPDATE]),
        ("intake", intake + ".zip", media / intake / (intake + ".zip"), board.intake),
    ):
        records[name] = dict(kind=kind, bytes=len(kits.checked(path, pin, 32 << 20)), sha256=pin)
    manifest = dict(release=spec.VERSION, production_approved=False, signed=False,
                    internal_only=True, files=records)
    pins = {k: v["sha256"] for k, v in records.items()}
    pins["manifest.json"] = kits.digest((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    pins["START.html"] = kits.digest(render(records, number=number))
    listing = "".join(f"{pin}  {name}\n" for name, pin in sorted(pins.items())).encode()
    _require(kits.digest(listing) == receipt.INDEXES[number], "통합판 전체 파일 목록이 다릅니다.")


def reconstruct(media, number):
    """Materialize a single ZIP in RAM, keeping only its server review and one grader per CPU."""
    spec = kits.selected(number).release
    rows = {r["name"]: r for r in json.loads(receipt.manifests(number)["classroom"])["artifacts"]}
    records, packages, graders, programs, reviews = {}, {}, {}, {}, {}
    for target in kits.guide.TARGETS:
        cpu = target.split("-")[1]
        for edition in kits.guide.EDITIONS:
            name = f"Autograde-Classroom-{spec.VERSION}-{edition}-{target}.zip"
            source = spec.DELIVERIES[kits.catalog.install(edition, target, number)]
            with BytesIO() as output:
                pin, size = kits.serialize(kits.assemble(media, target, edition, number), output)
                _require((pin, size) == (rows[name]["sha256"], rows[name]["size"]),
                         "통합판 ZIP 지문 또는 크기가 수령 목록과 다릅니다.")
                with ZipFile(output) as archive:
                    ids = check._server(archive, edition + "/" + target, spec.VERSION)
                    path = check._grader(archive, cpu, graders)
                    if cpu not in programs:
                        programs[cpu] = archive.read(path)
                    reviews[name] = json.loads(archive.read("server/review.json")), programs[cpu]
                    files = {n: kits.digest(archive.read(n)) for n in archive.namelist() if n != path}
                    files[path] = kits.GRADERS[cpu]
            packages[name] = dict(zip_sha256=pin, source_server_sha256=source, review_ids=ids,
                                  grader_cpu=cpu, files=files)
            records[name] = dict(kind="install", bytes=size, sha256=pin, target=target,
                                 edition=edition, source=source, grader=kits.GRADERS[cpu])
    _require(packages.keys() == rows.keys() and len(rows) == 6, "설치 대상 6종을 확인하세요.")
    _listing(media, number, records)
    return dict(schema=f"autograde.classroom{number}.components.v1", release=spec.VERSION,
                sums_sha256=receipt.INDEXES[number], packages=packages, graders=graders,
                server_review_id_count=len(set().union(*(p["review_ids"] for p in packages.values()))),
                full_sbom=False, license_review_complete=False, redistribution_approved=False,
                production_approved=False, signed=False), reviews


def server_evidence(media, number, profiles, servers):
    """Join all pending server rows and the six published server inventories by actual profile."""
    from scripts.build_portal_sources import index_pin

    version = kits.selected(number).release.VERSION
    index = f"Autograde-Provenance-{version}/index.json"
    pin = index_pin(number)
    source = json.loads(kits.checked(media / index, pin, 1 << 20))
    _require(source["release"] == version and len(source["cases"]) == len(servers) == 43
             and {r["id"] for r in source["cases"]} == servers.keys(), "공급 자료 43건을 확인하세요.")
    for case in source["cases"]:
        item = servers[case["id"]]
        targets = [p for p, record in profiles.items() if case["id"] in record["review_ids"]]
        _require(item == {key: case[key] for key in item} and sorted(targets) == sorted(case["targets"]),
                 "서버 검토 항목과 원자료 또는 대상 장비가 다릅니다.")
    inventories = {}
    for row in source["profiles"]:
        key = row["key"]
        if key == "update":
            continue
        profile = profiles[key]
        _require(key not in inventories and profile["source_server_sha256"] == row["sha256"]
                 and profile["review_ids"] == sorted(row["cases"])
                 and row["bom"] == "sbom/" + key.replace("/", "-") + ".cdx.json",
                 "서버 지문이나 구성 목록이 설치 대상과 다릅니다.")
        path = f"Autograde-Review-{version}/" + row["bom"]
        kits.checked(media / path, row["bom_sha256"], 2 << 20)
        inventories[key] = dict(path=path, sha256=row["bom_sha256"])
    _require(inventories.keys() == profiles.keys(), "서버 구성 목록이 빠졌습니다.")
    return dict(path=index, sha256=pin, inventories=inventories, matched_cases=len(servers),
                installer_source="reconstructed", full_sbom=False)
