"""Compare the .60 and .61 server media offline. No installation or review decisions."""
from argparse import ArgumentParser
from collections import Counter
from csv import DictReader
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _stamp
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.portal_followup import first_party as own
from scripts.portal_update import ide_release as current
from scripts.qa_files import _cli_path, _read
from scripts.rebuild_ide_server import EDITIONS, TARGETS


ASSETS = ROOT / "docs/testing/assets"
PRIOR_INTAKE = "348439380dd0cd97e223ed683ef3bec5d0f356b4122308c469e107a13b8fbdf8"
LOCKS = ("release/Autograde-Python-Lab.zip", "release/server-requirements.txt",
         "uv.lock", "web/package-lock.json", "web/package.json")


def _pinned(path, expected, limit, inputs):
    before = _stamp(path.lstat())
    raw = _read(path, limit)
    require(digest(raw) == expected and _stamp(path.lstat()) == before, "원본 지문을 확인하세요.")
    inputs[path] = before
    return raw


def _index(spec, inputs):
    path = ASSETS / ("compact" + spec.VERSION.split(".")[-1]) / "SHA256SUMS"
    raw = _pinned(path, spec.SUMS_PIN, 4096, inputs)
    pins = {name: pin for pin, name in (line.split("  ") for line in raw.decode("ascii").splitlines())}
    expected = {f"Autograde-Compact-{ed}-{target}.zip" for ed in EDITIONS for target in TARGETS}
    require(pins.keys() == expected | {"START.html"} and own.sums(pins) == raw, "설치본 목록이 다릅니다.")
    return pins


def _packages(raw, manifest):
    rows = {item["member"]: item for item in manifest["packages"]}
    counts = Counter(item["kind"] for item in rows.values())
    require(len(rows) == len(manifest["packages"]) and set(counts) == {"npm", "wheel"},
            "의존성 목록을 확인하세요.")
    with ZipFile(BytesIO(raw)) as packages:
        require(len(packages.namelist()) == len(rows) and set(packages.namelist()) == rows.keys(),
                "의존성 파일과 목록이 다릅니다.")
        for name, row in rows.items():
            item = packages.getinfo(name)
            require(item.file_size == row["size"] and 0 < item.file_size <= 128 << 20
                    and digest(packages.read(item)) == row["sha256"], "의존성 파일의 지문이 다릅니다.")
    return dict(sha256=digest(raw), size=len(raw), counts=dict(counts),
                inventory_sha256=digest(json.dumps(rows, sort_keys=True).encode()))


def _installer(media, spec, edition, target, server, pins, inputs):
    folder = "Autograde-Server-" + spec.VERSION
    name = f"{folder}-{edition}-{target}.zip"
    inner = f"Autograde-Compact-{edition}-{target}.zip"
    raw = _pinned(media / folder / name, spec.DELIVERIES[name], 160 << 20, inputs)
    with ZipFile(BytesIO(raw)) as outer:
        require(digest(outer.read("Autograde-Operate.pyz")) == spec.OPERATIONS_PIN
                and digest(outer.read("Autograde-Setup.pyz")) == spec.SETUP_PIN,
                "설치·운영 도구 지문이 다릅니다.")
        compact = outer.read(inner)
    del raw
    require(digest(compact) == pins[inner], "내부 설치본 지문이 다릅니다.")
    with ZipFile(BytesIO(compact)) as kit:
        manifest = json.loads(kit.read("manifest.json"))
        require((manifest["release"], manifest["edition"], manifest["target"]) == (spec.VERSION, edition, target)
                and manifest["production_approved"] is False and manifest["wheel_sha256"] == spec.WHEEL
                and kit.read("server.tar.gz") == server, "설치본과 갱신본이 일치하지 않습니다.")
        raw = kit.read("packages.zip")
        require(manifest["files"]["packages.zip"] == dict(size=len(raw), sha256=digest(raw)),
                "의존성 ZIP의 지문이 다릅니다.")
    return _packages(raw, manifest)


def _program(raw, spec, edition):
    # The first-party checker verifies TAR coverage, RECORD, metadata and each packaged source.
    files, _ = own._server(raw, SimpleNamespace(release=spec), edition)
    with ZipFile(BytesIO(files[own.WHEEL])) as wheel:
        metadata = wheel.read(own.INFO + "METADATA")
    info = own._wheel(files, metadata)
    dependencies = {"source/" + name for name in LOCKS}
    dependencies.update(k for k in files if k.startswith("source/scripts/deploy/web_vendor/"))
    require(len(dependencies) > len(LOCKS), "웹 내장 코드가 없습니다.")
    return (info["member_sha256"], {k: digest(files[k]) for k in dependencies},
            {k: digest(v) for k, v in files.items() if k.startswith("source/") and not k.startswith(own.SOURCE)
             and k not in (own.MANIFEST, own.WHEEL)})


def _edition_set(media, spec, inputs):
    pins = _index(spec, inputs)
    expected = {f"Autograde-Server-{spec.VERSION}-{ed}-{cpu}.zip" for ed in EDITIONS for cpu in TARGETS}
    require(spec.DELIVERIES.keys() == expected | {spec.UPDATE}, "7개 배포 파일의 기준이 필요합니다.")
    update = _pinned(media / Path(spec.UPDATE).stem / spec.UPDATE, spec.DELIVERIES[spec.UPDATE], 24 << 20, inputs)
    wheels, packages, locks, extras = [], {}, {}, {}
    with ZipFile(BytesIO(update)) as bundle:
        for edition in EDITIONS:
            server = bundle.read(f"server/{edition}.tar.gz")
            require(digest(server) == spec.ARCHIVES[edition], "서버 지문이 다릅니다.")
            members, locks[edition], extras[edition] = _program(server, spec, edition)
            wheels.append(members)
            for target in TARGETS:
                packages[f"{edition}/{target}"] = _installer(media, spec, edition, target, server, pins, inputs)
    require(wheels[0] == wheels[1], "설치판별 서버 wheel이 다릅니다.")
    return dict(release=spec.VERSION, verified_artifacts=spec.DELIVERIES, wheel_sha256=spec.WHEEL,
                update_servers=spec.ARCHIVES, members=wheels[0], packages=packages, locks=locks, extras=extras)


def _changes(old, new):
    return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                changed=sorted(k for k in old.keys() & new.keys() if old[k] != new[k]))


def collect(media):
    media = _cli_path(media)
    require(media.resolve(strict=True) == media and media.is_dir(), "원본 실제 경로를 지정하세요.")
    inputs = {}
    old, new = [_edition_set(media, spec, inputs) for spec in (current.previous, current)]
    earlier = _pinned(ASSETS / "dependencies60/handoff/intake.csv", PRIOR_INTAKE, 64 << 10, inputs)
    records = list(DictReader(StringIO(earlier.decode("utf-8-sig"))))
    require(len(records) == len({row["id"] for row in records}) == 43
            and all(row["release"] == old["release"] and row["current_state"] == "missing" for row in records),
            "이전 판의 초기 접수표가 다릅니다.")
    a, b = old.pop("members"), new.pop("members")
    code = _changes(*({k: v for k, v in members.items() if not k.startswith(own.INFO)} for members in (a, b)))
    metadata = _changes(*({k: v for k, v in members.items() if k.startswith(own.INFO)} for members in (a, b)))
    packages = _changes(old["packages"], new["packages"])
    locks = _changes(old["locks"], new["locks"])
    extras = {ed: _changes(old["extras"][ed], new["extras"][ed]) for ed in EDITIONS}
    for row in (old, new):
        del row["extras"]
    require(all(_stamp(path.lstat()) == stamp for path, stamp in inputs.items()), "검사 도중 원본이 바뀌었습니다.")
    return dict(schema="autograde.supply-delta.v1", previous=old, current=new, wheel_payload=code,
                wheel_metadata=metadata, non_wheel_source=extras, changed_package_profiles=packages,
                changed_dependency_inputs=locks, external_inputs_identical=not any(packages.values())
                and not any(locks.values()), verified_artifacts=14, previous_intake_sha256=PRIOR_INTAKE,
                previous_initial_missing=len(records), review_decisions_inherited=0, current_review_count=None,
                current_review_required=True, full_sbom=False, license_review_complete=False,
                redistribution_approved=False, signed=False, production_approved=False)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--output", type=_cli_path, help="결과를 저장할 새 JSON 파일. 생략 시 표준 출력")
    args = parser.parse_args(argv)
    try:
        if args.output:
            require(args.output.parent.resolve(strict=True) == args.output.parent
                    and not os.path.lexists(args.output) and not args.output.is_relative_to(args.media.resolve()),
                    "원본 밖의 새 출력 경로가 필요합니다.")
        raw = (json.dumps(collect(args.media), indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
        if args.output:
            receive._write(args.output, raw)
        else:
            sys.stdout.buffer.write(raw)
    except Exception:
        # OS and parser exceptions may contain local paths or archive contents.
        parser.exit(1, "검사를 완료하지 못했습니다. 배포판·지문·원본 경로와 새 출력 경로를 확인하세요.\n")


if __name__ == "__main__":
    main()
