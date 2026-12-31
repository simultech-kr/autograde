"""Recheck the two approved trial inputs and local rehearsal records without installing."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_progress_update import NAME, package
from scripts.build_python_institution import installation_guides
from scripts.deploy.upgrade_compatibility import _fingerprint
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import progress_release
from scripts.qa_files import _read

RECORDS = ROOT / "docs/testing/assets/seat109"
UPDATER = "b70eb666cfea9c9ee5da92ab626c4b5eda841932f9e8d9c4f2f764e8728f4283"
CHECKS = {
    "standard": "8b5033a179d0b43bb76885c98e6c564cb940cd5deabcd1dd857f908f36b7987f",
    "google": "bc4b47218d5f617edb1bf313640c65ae8c7db0ab87db563c9bbe929ada88fb38",
}
INPUTS = {
    1: "a47e6fca7e9ec5f628ec0c63f955466e225b7b8f9ba7a04c8c10ab4de1481b0e",
    2: "ec1d04fafd2ea3c8ed1d0c8fd123ac3d4a17b35e2d7a2140dc216b3fecf87007",
}
BUNDLES = {
    1: "c147a8113dec9377f12bbff3c1e922c8285c9f63d845b62f04da13d079bb7cbc",
    2: "feb7ba12102008df0f80577eec9a1ef7f443a18a24532cd3c052ad720d06e082",
}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
MODULES = {"autograde/" + name + ".py" for name in (
    "instructor_results_query", "instructor_web_api", "operations", "platform_http",
)}


def checked(path, pin, limit=1 << 20):
    raw = _read(path, limit)
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"{path.name} 파일이 시험 원본과 다릅니다.")
    return raw


def require(condition):
    if not condition:
        raise ValueError("입력 목록 또는 양방향 전환 시험 기록이 다릅니다.")


def source(base, n, *, release=progress_release, bundles=BUNDLES, inputs=INPUTS):
    folder = base / (directory(n, release) + "-Source")
    checked(folder / "server.bundle", bundles[n], 8 << 20)
    info = json.loads(_read(folder / "source.json", 4096))
    manifest = json.loads(_read(folder / "inputs.json", 1 << 20))
    require(info["source_commit"] == release.COMMITS[n] and info["bundle_sha256"] == bundles[n]
            and info["production_approved"] is False and info["synthetic_snapshot"] is True
            and info["inputs_sha256"] == manifest["inputs_sha256"] == inputs[n] == _fingerprint(manifest["inputs"]))
    return manifest["inputs"]


def directory(n, release=progress_release):
    return "Autograde-Portal-Python-" + release.COMMITS[n][:12]


def installed(base, n, edition, inputs, *, release=progress_release, modules=MODULES):
    raw = checked(base / directory(n, release) / f"Autograde-Portal-{edition}.zip",
                  release.INSTALLERS[edition, n], 34 << 20)
    with ZipFile(BytesIO(raw)) as package_zip:
        digest = sha256(package_zip.read(edition + ".tar.gz")).hexdigest()
    require(n == 1 or digest == release.ARCHIVES[edition])
    files = verified_server(BytesIO(raw), edition, digest)
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    # The installer generates both operator READMEs from its fixed template.
    expected = inputs["installation"] | {k: sha256(text.encode()).hexdigest()
                                         for k, text in installation_guides().items()}
    require(release.RELEASES.get(_fingerprint(manifest)) == (edition, n) and len(manifest) == 459
            and json.loads(files["RELEASE.json"])["source_commit"] == release.COMMITS[n]
            and all(sha256(files["source/" + k]).hexdigest() == v for k, v in manifest.items())
            and expected.items() <= manifest.items())
    with ZipFile(BytesIO(files["source/" + WHEEL])) as wheel:
        members = {k: sha256(wheel.read(k)).hexdigest() for k in wheel.namelist()}
    require(len(members) == 299 and all(members[k] == manifest["src/" + k] for k in modules))
    return manifest, members


def changed(a, b):
    require(a.keys() == b.keys())
    return {key for key in a if a[key] != b[key]}


def round_trip(record, edition, *, release, updater, students):
    """Both rehearsals create two submissions per student, one on each release."""
    require(record["operator_zip"] == edition and record["google_available"] is (edition == "google")
            and record["production_approved"] is False and record["updater_sha256"] == updater
            and record["archive_sha256"] == release.INSTALLERS[edition, 1]
            and record["target_sha256"] == release.INSTALLERS[edition, 2]
            and all(record[k] is True for k in ("synthetic", "stopped", "up_to_date_verified", "stale_backup_rejected",
                                                "originals_matched", "passed", "scratch_removed"))
            and [record[k] for k in ("students", "submissions", "final_backup_receipts")]
            == [students, 2 * students, 2 * students] and record["instructor_exports"] == ["latest", "best"])
    for op, status, receipts in (("upgrade", "upgraded", students), ("rollback", "rolled-back", 2 * students)):
        require(record[op] == dict(backup_checks=2, status=status, receipts=receipts, runtime_verified=True,
                                   configuration_and_databases_unchanged=True))
    routes = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next", "student_bootstrap",
                            "student_portal", "web"), True)
    require(record["routes"] == [dict(internal=routes, https=routes)] * 3)


def proof(record, edition):
    round_trip(record, edition, release=progress_release, updater=UPDATER, students=1)
    require(record["latest_score"] == 60 and record["previous_best"] == 100)


def verify(base):
    require(package() == checked(base / (directory(2) + "-Update") / NAME, UPDATER))
    a, b = (source(base, n) for n in (1, 2))
    delta = changed(a["installation"], b["installation"])
    require(a["build"] == b["build"] and len(delta) == 17
            and {k for k in delta if not k.startswith("web/")} == {"src/" + k for k in MODULES})
    build = json.loads(checked(RECORDS / "build.json", "9878cf99ca24bcf249cdc2e6192fc74dd48fddb16fc0d07e006b0729ac1742e6"))
    for name, pin in build["outputs"].items():
        if not name.endswith(".zip"):
            checked(base / directory(2) / name, pin)
    for ed, pin in CHECKS.items():
        old, before = installed(base, 1, ed, a)
        new, after = installed(base, 2, ed, b)
        require(changed(old, new) == delta | {WHEEL}
                and changed(before, after) == MODULES | {"school_autograde-0.1.0.dist-info/RECORD"})
        proof(json.loads(checked(RECORDS / (ed + ".json"), pin)), ed)
    return dict(verified=True, read_only=True, server_installed=False, server_rebuilt=False, production_approved=False,
                editions=sorted(CHECKS), updated_server_modules=len(MODULES), updated_web_files=len(delta)-len(MODULES))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.media.absolute()), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile):
        parser.error("두 설치판과 원본 번들, 갱신 도구, 시험 기록 파일을 확인하세요.")
