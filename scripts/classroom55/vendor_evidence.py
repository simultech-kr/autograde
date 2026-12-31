"""Match Classroom's two delivered Python images to the pinned offline pip supplement.

Neither a package from the carrier nor code in the supplement is imported.
The separate notices remain source evidence, never a redistribution decision.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import zlib

from scripts.classroom_trial import GRADERS, IMAGES
from scripts.delivery_wheels import MIB, _members, _read, _require, _unique
from scripts.institution_grader_review import pip, vendor


CPU = ("arm64", "amd64")


def _inventories(graders):
    _require(isinstance(graders, dict) and graders.keys() == set(CPU),
             "두 기종의 채점기를 모두 지정하세요.")
    images, files = [], {}
    for arch in CPU:
        data = graders[arch]
        name = f"Autograde-Python-Grader-linux-{arch}.pyz"
        _require(isinstance(data, bytes) and 0 < len(data) <= 64 * MIB
                 and sha256(data).hexdigest() == GRADERS[arch] == vendor.GRADERS[name],
                 "통합판에 포함된 채점기와 고지 검토 대상의 지문이 다릅니다.")
        with ZipFile(BytesIO(data)) as package:
            inventory = _read(package, _members(package).get("inventory.json"), 2 * MIB)
        facts = json.loads(inventory, object_pairs_hook=_unique)
        manifest, archive = vendor.IMAGES[arch]
        _require(IMAGES[arch] == manifest, "채점 이미지 지문이 다릅니다.")
        path = f"{arch}/inventory.json"
        files[path] = inventory
        # inspect_pip compares each inventory to these independent image pins
        # and all 18 name/version pairs to the reviewed pip source declaration.
        images.append(dict(arch=arch, path=name, sha256=GRADERS[arch], inventory_path=path,
                           archive_sha256=archive, manifest_sha256=manifest, pip_version=facts["pip_version"]))
    return {"images": images}, files


def collect(graders: dict[str, bytes], source: Path) -> tuple[dict, dict[str, bytes]]:
    """Return source references and the 21 original texts, shared by both CPUs."""
    try:
        images, inventories = _inventories(graders)
        summary, files = pip.inspect_pip(source, images, inventories)
        review = json.loads(files.pop(summary["review_path"]), object_pairs_hook=_unique)
        for expected in review["images"]:
            arch = expected["arch"]
            # Re-read the exact delivered bytes, one CPU at a time. The OCI
            # verifier reads bounded layers and never mounts or runs them.
            with TemporaryDirectory(prefix="ag-classroom-pip-") as tmp:
                work = Path(tmp).resolve()
                (work / f"Autograde-Python-Grader-linux-{arch}.pyz").write_bytes(graders[arch])
                actual = vendor._image(work, arch, review["matched_sha256"])
                _require(actual == expected, "설치된 pip 파일과 원본 대조 기록이 다릅니다.")
        texts = {}
        for package in review["vendors"]:
            for notice in package["notices"]:
                member = notice["path"]
                data = files.pop(pip.PREFIX + member)
                notice["path"] = pip.PREFIX + member.removeprefix("notices/")
                texts[notice["path"]] = data
        _require(not files and len(texts) == summary["notice_count"] == 21,
                 "소스 고지와 구성요소 연결을 확인하세요.")
        evidence = dict(source_url=review["source_url"], source_sha256=review["source_sha256"],
                        supplement_sha256=summary["sha256"], vendor_count=summary["vendor_count"],
                        notice_count=len(texts), matched_per_image=summary["matched_per_image"],
                        images=review["images"], vendors=review["vendors"], shipped_in_grader=False,
                        license_review_complete=False, production_approved=False, redistribution_approved=False)
        return evidence, texts
    except (KeyError, AttributeError, TypeError, IndexError, OSError, EOFError, RuntimeError,
            BadZipFile, tarfile.TarError, zlib.error) as exc:
        raise ValueError("통합판의 채점기와 pip 고지 보충 파일을 확인하세요.") from exc
