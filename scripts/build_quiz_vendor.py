"""Assemble the private R10.49.44 source kit without copying completed products."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import build_score_catalog_institution as release, pack_quiz_classroom as package
from scripts import python_trial_history, quiz_presentation_inputs as assets, quiz_source_history as history
from scripts.python_source_4930 import SETUP, SETUP_HASH, encoded, read, require, sha
from scripts.quiz_vendor_rebuild import FACULTY, INSTITUTION, SETUP as HANDOFF, VERSION
from scripts.verify_quiz_vendor import absolute, publish

NAME = "Autograde-Python-Vendor-Source-" + VERSION
BUNDLE = "6d8e68b56bc1086fd339d8d32b6363f23624b1ca349980911ca0b0772c67fa62"
INPUTS = "7611b35ef642f86a602d5804d64ca461dd9a19329922e40a2a756fa14214a2ba"
PRODUCTS = {
    **{INSTITUTION + "/" + path: pin for path, pin in package.PINS.items()},
    INSTITUTION + "/SHA256SUMS": "2cbdf9f69caf990283a29c8cf2587e0c77b97987cce06cc253948104ec3e7480",
    FACULTY: assets.FACULTY_SHA256, HANDOFF: assets.SETUP_SHA256,
}
RECIPES = {
    "quiz_source_history.py": "38c31073a5fda9c5b4782d859e7649cfb6df12eef5ab1233800b50265225bdc9",
    "python_trial_history.py": "858e0655510c5385e5c72da3729525e694312c3ee1552048ebc7c61fc09b461f",
    "build_workbook_institution.py": "acd21202f2a369910f05b6d1d97b2d6562232215f78adff38ef177b010bb928e",
    "build_score_catalog_institution.py": "8a8d8d71e375233708f34826590df043083a2ba96c459ebd53d0abc22a9f7010",
    "quiz_vendor_rebuild.py": "4331d7a9e8fdc570cbdfb0e730830452949627aea58f01aee511af650f641589",
}


def runtime(vault):
    raw = read(vault, 12 << 20)
    require(sha(raw) == release.previous.VAULT, "이전 개발사 복구본을 확인하세요.")
    inventory = read(HERE / "python_trial_inputs.json", 32 << 10)
    require(sha(inventory) == INPUTS, "기존 제작 입력 목록이 다릅니다.")
    pins = {"runtime/" + name: digest for name, digest in json.loads(inventory)["runtime"].items()}
    pins[SETUP] = SETUP_HASH
    with ZipFile(BytesIO(raw)) as archive:
        files = {name: archive.read(release.previous.PREFIX + name) for name in pins}
    require({name: sha(data) for name, data in files.items()} == pins, "제작 입력의 지문이 다릅니다.")
    return files


def versions(bundle, work):
    records = {}
    for version in history.VERSIONS:
        repo = work / version
        commit = history.checkout(bundle, BUNDLE, repo, version)
        names = history._git(repo, "ls-files", "-z").decode("utf-8").split("\0")[:-1]
        tree = {name: sha(read(repo / name, 16 << 20)) for name in names}
        records[version] = dict(version=version, commit=commit, tree=history.TREES[version], files=len(tree),
                                tree_sha256=sha(encoded(tree)))
    return records


def assemble(folder, work):
    vault = folder / "Autograde-Private-Recovery-41-42/Autograde-Python-Vendor-Source-41-42.zip"
    bundle = work / "source.bundle"
    record = history.build(vault, folder / "Autograde-Python-Institution-R10.49.43/server",
                           folder / INSTITUTION / "server", bundle)
    require(record["sha256"] == BUNDLE, "복원한 Git 번들의 지문이 다릅니다.")
    payload = {**assets.collect(), **runtime(vault), "source.bundle": read(bundle, 8 << 20),
               "READ-ME.md": read(HERE / "quiz_vendor.md", 32 << 10)}
    for name, pin in RECIPES.items():
        script = read(HERE / name, 64 << 10)
        require(sha(script) == pin, "제작 스크립트의 지문을 확인하세요. " + name)
        payload["scripts/" + name] = script
    index = encoded(dict(schema=1, version=VERSION, trial=True, production_approved=False, products=PRODUCTS,
                         versions=versions(bundle, work), files={key: sha(value) for key, value in payload.items()}))
    verifier = read(HERE / "verify_quiz_vendor.py", 32 << 10)
    slot = b"@PIN_FROM_VENDOR_BUILD@"
    require(verifier.count(slot) == 1, "복구 도구의 기준 지문 위치를 확인하세요.")
    return {**payload, "CONTENTS.json": index, "verify.py": verifier.replace(slot, sha(index).encode("ascii"))}


def build(issued, output):
    output = python_trial_history._new(absolute(output))
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        contents = assemble(absolute(issued), work)
        ready = work / "ready"
        ready.mkdir()
        archive = ready / (NAME + ".zip")
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as stream:
            for name, data in sorted(contents.items()):
                item = ZipInfo(NAME + "/" + name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                stream.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        digest = sha(read(archive, 16 << 20))
        (ready / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        (ready / "READ-ME.md").write_bytes(contents["READ-ME.md"])
        publish(ready, output)
        return dict(archive=archive.name, sha256=digest, files=len(contents))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issued", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.issued.absolute(), args.output.absolute()), sort_keys=True))
