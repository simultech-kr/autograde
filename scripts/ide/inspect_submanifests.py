"""Classify pinned package.json fragments without loading code or inheriting licenses."""
from collections import Counter
from hashlib import sha256
import json
import posixpath


_TYPES = {"module": "ESM 표시", "commonjs": "CommonJS 표시"}
_ENTRY_SETS = {
    frozenset(("main", "module", "types")): "진입점·타입",
    frozenset(("main", "module", "types", "sideEffects")): "진입점·타입",
    frozenset(("main", "module", "types", "sideEffects", "type")): "진입점·타입",
    frozenset(("main", "module")): "이중 진입점",
    frozenset(("main", "module", "react-native", "type")): "플랫폼별 진입점",
    frozenset(("main", "module", "react-native", "browser", "type")): "플랫폼별 진입점",
    frozenset(("main", "type")): "단일 진입점",
}


def _manifest(path):
    if (not isinstance(path, str) or not path.endswith("/package.json") or len(path) > 2048
            or any(s in {"", ".", ".."} for s in path.split("/"))
            or any(c in path for c in "\\:\0") or not path.isprintable()):
        raise ValueError("매니페스트 상대 경로를 확인하세요.")
    return path


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("매니페스트에 중복 키가 있습니다.")
    return data


def _invalid_number(_):
    raise ValueError("매니페스트 JSON에 잘못된 숫자가 있습니다.")


def _inside(value, folder, root):
    """Lexical check only. Some SWC entries use ../../ to reach the owner's cjs and esm."""
    if (not isinstance(value, str) or not value or not value.isprintable() or value.startswith("/")
            or any(c in value for c in "\\:?#%") or value.endswith(("/", "/.", "/.."))):
        return False
    target = posixpath.normpath(posixpath.join(folder, value))
    return target.startswith(root + "/") and "node_modules" not in target[len(root) + 1:].split("/")


def _category(doc, folder, root):
    if "type" in doc and (not isinstance(doc["type"], str) or doc["type"] not in _TYPES):
        return None
    if doc.keys() == {"type"}:
        return _TYPES[doc["type"]]
    category = _ENTRY_SETS.get(frozenset(doc))
    if not category or doc.get("sideEffects", False) is not False:
        return None
    for key, value in doc.items():
        if key in ("browser", "react-native") and isinstance(value, dict):
            if not value or not all(_inside(k, folder, root) and _inside(v, folder, root)
                                    for k, v in value.items()):
                return None
        elif key not in ("type", "sideEffects") and not _inside(value, folder, root):
            return None
    return category


def _missing_targets(doc, folder, installed_paths):
    """Compare exact regular-file paths for recognized local entries. No loader resolution."""
    missing = set()
    for field, entry in doc.items():
        if field in ("type", "sideEffects"):
            continue
        # For a browser or React Native remap, the key is a specifier and
        # the value is the replacement target referenced by this entry.
        for value in entry.values() if isinstance(entry, dict) else (entry,):
            target = posixpath.normpath(posixpath.join(folder, value))
            if target not in installed_paths:
                missing.add((field, target))
    return [dict(field=field, target=target) for field, target in sorted(missing)]


def classify(platform, contents, installed_paths=None):
    """Return static inventory evidence without inferring license terms or runtime behavior.

    contents must be exactly the package fragments read from the validated archive.
    Optional installed_paths is the set of regular files relative to that same installation.
    Reject duplicate or malformed inputs. Unknown declarations remain review items.
    """
    paths = [_manifest(p) for p in platform["manifest_files_without_name_or_version"]]
    if len(paths) != len(set(paths)) or set(paths) != contents.keys():
        raise ValueError("설치본의 하위 매니페스트 목록을 확인하세요.")
    if installed_paths is not None and (not isinstance(installed_paths, (set, frozenset))
                                        or not set(paths).issubset(installed_paths)):
        raise ValueError("설치 파일 목록의 기준 경로와 하위 매니페스트를 확인하세요.")
    owners = {}
    for component in platform["components"]:
        if "manifest" not in component:
            continue
        path = _manifest(component["manifest"])
        folder = posixpath.dirname(path)
        ref = component["ref"]
        if folder in owners or path in contents or ref != "package:" + path:
            raise ValueError("상위 구성요소의 SBOM 경로와 식별자를 확인하세요.")
        owners[folder] = ref
    rows = []
    for path in sorted(paths):
        raw = contents[path]
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 64 << 10:
            raise ValueError("하위 매니페스트가 비어 있거나 너무 큽니다.")
        try:
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid_number)
        except (RecursionError, ValueError) as exc:
            raise ValueError(f"하위 매니페스트 JSON을 확인하세요. {path}") from exc
        if not isinstance(doc, dict):
            raise ValueError("하위 매니페스트 JSON 객체를 확인하세요.")
        folder = posixpath.dirname(path)
        root = folder
        while root and root not in owners:
            root = posixpath.dirname(root)
        owner = owners.get(root)
        nested = "node_modules" in folder[len(root):].split("/")
        category = _category(doc, folder, root) if owner and not nested else None
        missing = _missing_targets(doc, folder, installed_paths) if category and installed_paths is not None else []
        if not owner:
            reason = "상위 항목 없음"
        elif nested or doc.keys() & {"name", "version", "dependencies", "scripts", "peerDependencies"}:
            reason = "별도 패키지 검토"
        else:
            reason = "선언·경로 검토"
        rows.append(dict(path=path, category=category or reason, owner_ref=owner,
                         sha256=sha256(raw).hexdigest(), keys=sorted(doc), missing_targets=missing,
                         requires_review=category is None or bool(missing)))
    return dict(total=len(rows), owner_count=len({r["owner_ref"] for r in rows if r["owner_ref"]}),
                targets_checked=installed_paths is not None, review_count=sum(r["requires_review"] for r in rows),
                counts=dict(sorted(Counter(r["category"] for r in rows).items())), rows=rows)
