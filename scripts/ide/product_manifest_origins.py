"""Offline origin evidence for the four first-party entries in the 0.5.34 IDE inventory."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import zipfile


COMMIT = "d497c6af72536fadd8e41ad1377edcd88591af2d"
INVENTORY = "ide/code-oss/distribution-inventory.mjs"
RECIPE = "ide/code-oss/manage.mjs"
PROFILE = "ide/code-oss/profile/package.json"
PINS = {
    INVENTORY: "d989f6fbfd33e349b93a20f156b7dc0940325ec7abd21410a6c506a74e3ee16d",
    RECIPE: "30bda1c327d0be481feb1406a7a00d6fc7406b12489ce7f37ec6c2a3311dd6da",
    PROFILE: "fb4aadbab1ef98b0f5adbbe71d2e2ae3882c27625c18f818e0d2f686d461a8b7",
}
VSIX = "autograde-vscode-0.5.34.vsix"
VSIX_SHA256 = "d09112c54de000c223d5197998d6fa7d4ab01edeefc5ad65624dc64311b6dd5f"
MEMBER = "extension/package.json"
MEMBER_SHA256 = "3744c86d178ec008791ab95331c7e6367098e9584f26d1da59c29886d76bd5ed"
EXT_REF = "extensions/autograde/package.json"
PROFILE_REF = "extensions/autograde-ide-profile/package.json"
PRODUCT_ROOTS = frozenset(ref.removesuffix("package.json") for ref in (EXT_REF, PROFILE_REF))
_README_LINK = b"https://github.com/simultech-kr/autograde/blob/main/extensions/vscode/"
_VSIX_ONLY = frozenset({"extension.vsixmanifest", "[Content_Types].xml", "extension/DEVELOPMENT.md",
                       "extension/changelog.md"})


def _git_sources(source: Path) -> dict[str, bytes]:
    """Read the reviewed sources without loading JavaScript or using working files."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    sources = {}
    for name, expected in PINS.items():
        try:
            raw = subprocess.run(
                ["git", "--no-replace-objects", "--git-dir", str(source / ".git"),
                 "cat-file", "blob", f"{COMMIT}:{name}"],
                capture_output=True, check=True, timeout=15, env=env,
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"Autograde Git 원본을 읽을 수 없습니다. {COMMIT}:{name}") from exc
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Autograde Git 원본 해시가 다릅니다. {name}")
        sources[name] = raw
    return sources


def _expected(origin, path, raw, runtime=None, **evidence):
    return dict(origin=origin, source_path=path, source_sha256=sha256(raw).hexdigest(),
                sha256=sha256(raw if runtime is None else runtime).hexdigest(), **evidence)


def _vsix_payload(path: Path, platform):
    """Map the reviewed VSIX to the actual built-in extension, including its dependencies."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 10 << 20:
        raise ValueError("Autograde 0.5.34 VSIX 원본을 확인하세요.")
    data = path.read_bytes()
    if sha256(data).hexdigest() != VSIX_SHA256:
        raise ValueError("Autograde VSIX 해시가 다릅니다.")
    payload = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist().count(MEMBER) != 1 or archive.getinfo(MEMBER).file_size > 256 << 10:
            raise ValueError("VSIX 확장 매니페스트를 확인하세요.")
        entries = archive.infolist()
        if len(entries) > 1024 or sum(item.file_size for item in entries) > 32 << 20:
            raise ValueError("VSIX 파일 수 또는 크기를 확인하세요.")
        seen = set()
        for item in entries:
            name = item.filename
            if (item.orig_filename != name or name.casefold() in seen or "\\" in name or ":" in name
                    or any(part in {"", ".", ".."} for part in name.split("/"))
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError("VSIX 파일 경로와 중복 여부를 확인하세요.")
            seen.add(name.casefold())
            if name in _VSIX_ONLY:
                continue
            if not name.startswith("extension/"):
                raise ValueError("VSIX 확장 디렉터리 밖에 파일이 있습니다.")
            raw = archive.read(item)
            key = name.removeprefix("extension/")
            if name == MEMBER:
                if sha256(raw).hexdigest() != MEMBER_SHA256:
                    raise ValueError("VSIX 확장 매니페스트 해시가 다릅니다.")
                # Reproduce manage.mjs:26,72–75 on the pinned JSON only.
                manifest = json.loads(raw)
                del manifest["scripts"], manifest["devDependencies"]
                runtime = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
                payload[key] = _expected("vsix", name, raw, runtime, transform="runtime_manifest",
                                         recipe_path=RECIPE, recipe_sha256=PINS[RECIPE])
            elif key == "readme.md" and platform == "macos-native":
                # The Mac build uses a local README. Reproduce it from the VSIX
                # by restoring only the 14 reviewed markdown link prefixes.
                prefix = b"](" + _README_LINK
                if raw.count(prefix) != 14:
                    raise ValueError("VSIX README의 링크 구성이 다릅니다.")
                restored = raw.replace(prefix, b"](")
                payload["README.md"] = _expected("vsix", name, raw, restored,
                                                  transform="restore_markdown_links", links=14,
                                                  prefix=_README_LINK.decode("ascii"))
            else:
                # Linux changes the filename case but retains the VSIX bytes.
                payload["README.md" if key == "readme.md" else key] = _expected("vsix", name, raw)
    return runtime, payload


def _verified_files(root, actual, expected):
    """A match requires the full file set in both directions, not just common files."""
    if actual is None:
        raise ValueError(f"설치 디렉터리를 찾을 수 없습니다. {root}")
    if actual.keys() != expected.keys():
        name = min(actual.keys() ^ expected.keys())
        raise ValueError(f"설치 파일이 추가되거나 누락됐습니다. {root}{name}")
    files = {}
    for name, item in sorted(expected.items()):
        if actual[name] != item["sha256"]:
            raise ValueError(f"설치 파일 해시가 다릅니다. {root}{name}")
        files[name] = dict(item, state="matched")
    transformed = sum("transform" in item for item in files.values())
    return dict(files=files, differences=[], installed=len(files), matched=len(files),
                direct=len(files) - transformed, transformed=transformed, missing=0, changed=0, not_checked=0)


def product_evidence(ide_dir: Path, package_json: dict[str, bytes], *,
                     installed: dict[str, dict[str, str]] | None = None,
                     platform: str | None = None,
                     source: Path = Path(__file__).resolve().parents[2]) -> dict:
    """Verify manifests and optionally all files from scan(), keyed by extension root.

    Include node_modules in the extension tree. Its files are compared to the
    VSIX only, without implying a separate check of the dependency sources.
    """
    if installed is not None and platform not in ("macos-native", "linux-native"):
        raise ValueError("설치 파일에 해당하는 플랫폼을 지정하세요.")
    originals = _git_sources(source)
    if package_json.get(PROFILE_REF) != originals[PROFILE]:
        raise ValueError(f"Git 프로필 원본과 다릅니다. {PROFILE_REF}")
    runtime, payload = _vsix_payload(ide_dir / VSIX, platform)
    if package_json.get(EXT_REF) != runtime:
        raise ValueError(f"VSIX에서 생성한 확장 매니페스트와 다릅니다. {EXT_REF}")

    def record(kind, owner, path, **extra):
        return {"kind": kind, "owner": owner,
                "evidence": {"commit": COMMIT, "path": path, "sha256": PINS[path], **extra}}

    def identity(ref, owner, **extra):
        prefix = ("{type: 'application', 'bom-ref': '" + ref + "',").encode()
        matches = [i for i, line in enumerate(originals[INVENTORY].splitlines(), 1)
                   if line.lstrip().startswith(prefix)]
        if len(matches) != 1:
            raise ValueError(f"제품 식별자를 확인하세요. {ref}")
        return record("application", owner, INVENTORY, line=matches[0], **extra)

    rows = {
        "autograde-ide": identity("autograde-ide", "Autograde IDE 제품 식별자"),
        "autograde-extension": identity("autograde-extension", "Autograde 확장 식별자", manifest=EXT_REF),
        PROFILE_REF: record("profile", "Autograde IDE 학습 기본 설정", PROFILE),
        EXT_REF: record("extension", "Autograde 내장 확장", RECIPE,
                        vsix=VSIX, vsix_sha256=VSIX_SHA256, member=MEMBER,
                        member_sha256=MEMBER_SHA256, runtime_sha256=sha256(runtime).hexdigest()),
    }
    if installed is not None:
        for alias in ("autograde-ide", "autograde-extension"):
            rows[alias].update(_verified_files("", {}, {}))
        profile = {"package.json": _expected("git", PROFILE, originals[PROFILE], commit=COMMIT)}
        for ref, expected in ((PROFILE_REF, profile), (EXT_REF, payload)):
            root = ref.removesuffix("package.json")
            rows[ref].update(_verified_files(root, installed.get(root), expected))
    return rows
