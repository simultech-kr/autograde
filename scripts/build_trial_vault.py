"""Package only the reviewed sources and build inputs for private vendor recovery."""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
try:
    import python_source_4942
    import python_trial_history as history
finally:
    sys.path.pop(0)

engine = python_source_4942.load_engine()
read, require, sha = engine.read, engine.require, engine.sha
INPUTS_PIN = "7611b35ef642f86a602d5804d64ca461dd9a19329922e40a2a756fa14214a2ba"
CHANGES = {
    "config/nginx-autograde-portal.conf.example",
    "web/src/features/student/client.ts",
    "web/src/features/student/PracticeDraftPanel.tsx",
    "web/tests/practice-editor.test.ts",
    "web/tests/student-client-retry.test.ts",
}
RELEASES = (engine.PRACTICE, engine.RELEASES[42])
NAME = "Autograde-Python-Vendor-Source-41-42"
HANDOFFS = {
    "R10.49.41": {
        "Setup": "1eabfec5b0dde08b0589fb272d1966b3d3a64e8707af240d6837fe09616b71ac",
        "Update": "50fc12179f7b2eb7ce0a53c88f9abcfb3184dcb12a8f3e80ed6617135bd7d9e2",
    },
    "R10.49.42": {
        "Setup": "c2558fe388d81292f84313ddaa13aef6a3e3a7630532143f177415aa1ef45d02",
        "Update": "5dd5ea9055705a8c2ae110ff0a83a52e5b612427ddb44ba4c38d1322efc78a17",
    },
}


def packaging(folder, version, archives, payload):
    """Preserve edition-specific instructions and launchers, never a packaged server."""
    for kind, expected in HANDOFFS[version].items():
        stem = f"Autograde-Python-{kind}-{version}"
        raw = read(folder / (stem + ".zip"), 24 << 20)
        require(sha(raw) == expected, "검토한 신규 설치·갱신 ZIP이 필요합니다. " + stem)
        prefix = stem + "/" if kind == "Setup" else ""
        servers = {f"server/{key}.tar.gz": pin for key, pin in archives.items()}
        with ZipFile(io.BytesIO(raw)) as archive:
            for entry in archive.infolist():
                name = entry.filename.removeprefix(prefix)
                data = archive.read(entry)
                if name in servers:
                    require(sha(data) == servers.pop(name), "서버 판이 다릅니다.")
                    continue
                require(len(data) < 1 << 20 and name.endswith((".md", ".json", ".py", ".sh",
                        ".html", ".example", "SHA256SUMS")), "예상하지 못한 배포 보조 자료입니다.")
                payload[f"packaging/{version}/{kind}/{name}"] = data
        require(not servers, "서버가 빠져 있습니다.")


def inputs():
    data = read(HERE / "python_trial_inputs.json", 8192)
    require(sha(data) == INPUTS_PIN, "승인한 추가 입력 목록이 필요합니다.")
    return json.loads(data)


# Only these two reviewed recipes changed after .42. Reconstruct their exact
# earlier bytes in memory. The original inventory remains authoritative and
# all other drift must still fail the build.
CATALOG_RECIPES = {
    "examples/python-workshop/build_kit.py": (
        "54d30257f2bd79d6399b79118c32b5176631c13d81b8ad65dcd69159fa65fca6",
        (b',\n        "autograde/workshops/python_score_catalog.json"',),
    ),
    "scripts/build_python_institution.py": (
        "6086ac26cdb51706493f9a236d0232b392e584c2a771308fa3d02376a936c4cd",
        (b" deploy.SCORE_CATALOG_ASSETS |", b"    deploy.check_score_catalog_source(root, files)\n"),
    ),
}


def selected(root, pins, *, historical_recipes=False):
    result = {}
    for name, pin in pins.items():
        data = read(root / name, 8 << 20)
        if historical_recipes and name in CATALOG_RECIPES and sha(data) != pin:
            expected, additions = CATALOG_RECIPES[name]
            require(sha(data) == expected, "검토한 제작 스크립트가 아닙니다. " + name)
            for fragment in additions:
                require(data.count(fragment) == 1, "제작 스크립트의 변경 내역을 확인하세요.")
                data = data.replace(fragment, b"")
        require(sha(data) == pin, "추가 빌드 입력이 달라졌습니다. " + name)
        result[name] = data
    return result


def sources(folder, work, extra):
    editions = {}
    previous = None
    for release in RELEASES:
        version = release.version
        base = folder / ("Autograde-Python-Institution-" + version) / "server"
        files, _ = engine.reviewed_sources(base, release)
        require(len(files) == 422 and not files.keys() & extra.keys(), "중복되거나 누락된 원본입니다.")
        if previous:
            require(files.keys() == previous.keys()
                    and {k for k in files if files[k] != previous[k]} == CHANGES,
                    "두 버전의 변경 내역이 검토 범위와 다릅니다.")
        previous = files
        # Keep only the exact build dependency out of Git during smoke builds.
        tree = {**files, **extra, ".gitignore": f"/.cache/python-institution-build/{engine.SETUP}\n".encode()}
        engine.write_new(work / version, tree)
        for name in tree:
            if name.endswith(".sh"):
                (work / version / name).chmod(0o700)
        editions[version] = {
            "archives": {key: pin for key, (_, pin) in release.archives.items()},
            "tree_sha256": sha(engine.encoded({name: sha(raw) for name, raw in tree.items()})),
        }
    return editions


def assemble(folder, runtime, setup, work):
    inventory = inputs()
    extra = selected(ROOT, inventory["extras"], historical_recipes=True)
    editions = sources(folder, work, extra)
    bundle = work / "source.bundle"
    info = history.create_bundle(*(work / v for v in editions), bundle)
    for version, item in editions.items():
        item["commit"] = info["commits"][version]
    payload = {
        "source.bundle": read(bundle, 32 << 20),
        "python_trial_history.py": read(HERE / "python_trial_history.py", 64 << 10),
        "python_source_4930.py": read(HERE / "python_source_4930.py", 64 << 10),
        "READ-ME.md": read(HERE / "python_trial_vault.md", 32 << 10),
        **{"runtime/" + n: raw for n, raw in selected(runtime, inventory["runtime"]).items()},
        **selected(setup, {engine.SETUP: engine.SETUP_HASH}),
    }
    require(sha(payload["source.bundle"]) == info["sha256"]
            and sha(payload["python_source_4930.py"]) == python_source_4942.ENGINE, "복구 도구가 바뀌었습니다.")
    for version, meta in editions.items():
        packaging(folder, version, meta["archives"], payload)
        meta["handoffs"] = HANDOFFS[version]
    index = engine.encoded(dict(schema=1, trial=True, production_approved=False,
                                versions=editions, changed=sorted(CHANGES),
                                files={n: sha(raw) for n, raw in payload.items()}))
    verifier = read(HERE / "verify_trial_vault.py", 64 << 10)
    marker = b"@PIN_FROM_VENDOR_BUILD@"
    require(verifier.count(marker) == 1, "검증 도구의 기준값을 확인하세요.")
    return {**payload, "CONTENTS.json": index, "verify.py": verifier.replace(marker, sha(index).encode())}


def build(folder, runtime, setup, target):
    target = target.absolute()
    require(target.parent.resolve(strict=True) == target.parent and not os.path.lexists(target),
            "기존 폴더와 다른 새 출력 경로가 필요합니다.")
    with TemporaryDirectory(dir=target.parent) as temp:
        work = Path(temp)
        payload = assemble(folder, runtime, setup, work)
        deliver = work / "deliver"
        deliver.mkdir()
        engine.write_new(deliver / NAME, payload)
        subprocess.run([sys.executable, "-ISB", deliver / NAME / "verify.py", "--check"],
                       cwd=work, check=True, timeout=180)
        path = deliver / (NAME + ".zip")
        with ZipFile(path, "x") as z:
            for name, data in sorted(payload.items()):
                entry = ZipInfo(NAME + "/" + name)
                entry.create_system = 3
                entry.external_attr = 0o100600 << 16
                z.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=6)
        with ZipFile(path) as z:
            require({k.removeprefix(NAME + "/"): z.read(k) for k in z.namelist()} == payload,
                    "압축한 후 내용이 달라졌습니다.")
        pin = sha(read(path, 64 << 20))
        path.with_suffix(".zip.sha256").write_text(f"{pin}  {path.name}\n", encoding="ascii")
        require(not os.path.lexists(target), "출력 경로가 이미 사용 중입니다.")
        deliver.rename(target)
        return pin


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issued", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, default=ROOT / "build/python-class-demo/python-browser-r10/runtime")
    parser.add_argument("--tools", type=Path, default=ROOT / ".cache/python-institution-build")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.issued.absolute(), args.runtime.absolute(), args.tools.absolute(), args.output))
