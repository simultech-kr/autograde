"""Standalone upgrade_web.py for the reviewed institution releases, R10.49.32–36.

The frozen switcher verifies the stopped installation, installed wheel, web
build, backup and database schema. This policy verifies the two source trees
and wheel payloads without opening a school database or importing either app.
"""
import json
from pathlib import Path
import re
import zipfile
import zlib


RELEASES = {
    "16c9f8004db87d98095a7b2092bdcb6949fd0a74c7560c4d03967ae4688f931a": ("standard", 32),
    "4302e5a2c1c408f584eb61428ffe008cdb0917262c671e5d37a984f046cafc92": ("google", 32),
    "c6fee1359c9c8127fc7e138c31452a83d5282bef68219901e88848d93fe8e936": ("standard", 33),
    "d6b4b93e0529baa30ca6fa966b815007ef135a530943229c5e7647965151eec8": ("google", 33),
    "589bacd8b8f5743d13f42c0118e0c1ecccd9c2e77eb4ee14857891797339db0c": ("standard", 34),
    "e39242048316efa1b64dc8abfd0252f576975a88f47a7e1ac844de81fa466279": ("google", 34),
    "c838556d9ac0565bdd00c66ba3eb23e1921602f4b2028db316204fa212dcadbe": ("standard", 35),
    "ced3b51defb7a1aaef4748ac6f7ad2089a51284c0eb038e9992b30ac5f07f9b9": ("google", 35),
    "feefef852aa1f0f0cd3cef4642dd41f9b2546af9d9accfbd023f2a3d9e7729b0": ("standard", 36),
    "7f3e19cabb8df53a33f0cb96fa69209ca0b8da7d63dd424759bad85babd07ddd": ("google", 36),
}
PAYLOADS = {
    ("standard", 32): "1bbbd72eb71e5044d36fd599bd1ada94edbd7eb1968d5279335065abdf3ac733",
    ("google", 32): "ad2e298dc4a4d2306aff34b8ba8a673c861fbbd0c1a4e1e88f6792a448a370c8",
    ("standard", 33): "b5ddd9bc2dc59f5711a4d3f6525189fb74c9b223a4a424826bbf5477691223f8",
    ("google", 33): "307f167240c5624b401e0c46b0cbb5fe0a3044755dbc54d716fe4c641e2b8a86",
    ("standard", 34): "5e1073aa6c2dd8879f1f2e7017218e5d9397e2dc77d616c09b22e6d07a4c0167",
    ("google", 34): "ec3b82f381c70a2f187363ced39be730ac4e431aaa95f28a6d45f867aaffbc48",
    ("standard", 35): "cd4166bfd67e1d14af0af8bcf9bc76d75529503a33bbf459cfc62cdc27303965",
    ("google", 35): "90dcb4c58b6c474847df0a994cd88cf2e8e1f65c577746df4e22fb2b3bf91f5b",
    ("standard", 36): "85ad08809952573476ca508d0e719c2a182c8fb3cf47f849ba690ca1946b6e27",
    ("google", 36): "73fc7f78b0b33b761c35199102f7131e4ca9e2cb9fe86a6e33e6090b24bc43f5",
}
BICYCLE = {
    "standard": "66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf",
    "google": "7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed",
}
# The tarballs include operator docs and sample profiles. The installer's
# _copy_snapshot copies only the manifest, so a live installation lacks these.
_EXAMPLES = {
    "standard": "cebb7e6c8e37c4721b1d516b1cab28a718407cb0bc5a6fe5d6a149e36e3eb505",
    "google": "3dffe2455e7996730992a857b139a5dc41fe9d6b7fb874a1eb50a1339bf79797",
}
_MANIFEST = ".autograde-source-manifest.json"


def transition(start):
    if type(start) is not int or start not in range(32, 36):
        raise ValueError("R10.49.32부터 R10.49.35까지의 설치본을 확인하세요.")
    return f"bicycle-r10.49.{start}-r10.49.36"


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("설치 목록에 중복된 파일이 있습니다.")
    return values


def _check_tree(core, root, files, edition, installed):
    seen = set()
    extras = {}

    def visit(folder):
        for path in folder.iterdir():
            name = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise ValueError("설치 원본에 링크가 있습니다.")
            if path.is_dir():
                # The switcher checks installed web outputs separately. Never
                # accept prebuilt trees as part of a new candidate archive.
                if installed and name in ("web/.next", "web/node_modules"):
                    continue
                visit(path)
                continue
            if not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError("설치 원본의 일반 파일을 확인하세요.")
            if name == _MANIFEST:
                continue
            if installed and path.parent == root / "scripts/deploy/__pycache__":
                match = re.fullmatch(r"([a-z_]+)\.cpython-[0-9]+(?:\.opt-[12])?\.pyc", path.name)
                if match and f"scripts/deploy/{match[1]}.py" in files:
                    continue
            if name not in files and not name.startswith(("config/deployment/", "docs/operations/")):
                raise ValueError("설치 목록에 없는 파일이 있습니다.")
            digest = core._sha(core._file(root, name).read_bytes())
            if name not in files:
                extras[name] = digest
            elif digest != files[name]:
                raise ValueError("설치 목록과 실제 파일이 다릅니다. 원본 파일을 확인하세요.")
            else:
                seen.add(name)

    visit(root)
    if seen != files.keys() or (extras and core._fingerprint(extras) != _EXAMPLES[edition]):
        raise ValueError("설치 목록과 실제 파일이 다릅니다. 누락되거나 변경된 파일을 확인하세요.")


def _review(core, source: Path, *, installed):
    root = source.resolve(strict=True)
    if root != source.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    manifest = core._file(root, _MANIFEST)
    files = json.loads(manifest.read_bytes(), object_pairs_hook=_unique)
    fingerprint = core._fingerprint(files)
    if fingerprint not in RELEASES:
        raise ValueError("검증한 R10.49.32~36의 설치 목록을 확인하세요.")
    release = RELEASES[fingerprint]
    _check_tree(core, root, files, release[0], installed)
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if core._GUIDANCE_SCHEMA not in payload or digest != PAYLOADS[release]:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return release, fingerprint, digest


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("이전 버전 복귀 불가 · 완료된 전환은 자동으로 되돌릴 수 없습니다.")
    import upgrade_compatibility as core

    try:
        (before, start), previous, old = _review(core, current_source, installed=True)
        (edition, end), target, new = _review(core, candidate_source, installed=False)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    if before != edition or end != 36:
        raise ValueError("검증된 같은 판의 R10.49.36으로만 전환할 수 있습니다.")
    result = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        result.update(reviewed_transition=transition(start), target_sha256=new,
                      source_manifest_sha256=previous, target_manifest_sha256=target)
        if start == 32:
            # CourseAdminService initializes the additive draft table and
            # deletion trigger at startup, outside numbered platform migrations.
            result["practice_draft_initialization"] = "first-start"
        if start in (32, 33):
            result["proxy_policy"] = "manual-review-required"
    return result
