"""Explain four installation differences from already authenticated archives.

Readers return member bytes. No member is executed, extracted or fetched. The
source comparison is the one recorded in the review, not a fresh npm download.
"""
from __future__ import annotations

from hashlib import sha256
import json
import re
import struct


ORIGINS = "notices/ide-sources/origins.json"
APP = "Contents/Resources/editor/app/"
FS = "node_modules/@vscode/fs-copyfile/"
GIT, CORE = APP + "extensions/git/" + FS, APP + FS
NODE = APP + "extensions/typescript-language-features/node_modules/@vscode/ts-package-manager/node-maintainer/"
EXAMPLE = APP + "node_modules/github-from-package/example/"
PKG = "package.json"
BINARY = "build/Release/vscode_fs.node"
NATIVE_FILES = (PKG, ".gitattributes", "README.md", "SECURITY.md", "binding.gyp", BINARY,
                "lib/cp.d.ts", "lib/cp.js", "lib/index.d.ts", "lib/index.js", "lib/native.d.ts",
                "lib/native.js", "src/copyfile.cc")
NODE_FILES = (PKG, "README.md", "node_maintainer.d.ts", "node_maintainer.js", "node_maintainer_bg.wasm",
              "node_maintainer_bg.wasm.d.ts", "snippets/wasm-streams-42e57edbcd526312/inline0.js")
NATIVE = ("@vscode/fs-copyfile", "2.0.0", "MIT", "@vscode/fs-copyfile@2.0.0", NATIVE_FILES)
CASES = {
    GIT: NATIVE, CORE: NATIVE,
    NODE: ("node-maintainer", "0.3.23", "Apache-2.0", "@vscode/ts-package-manager@0.0.2", NODE_FILES),
    EXAMPLE: ("beep-boop", "1.2.3", "NOASSERTION", "github-from-package@0.0.0", (PKG, "url.js")),
}


def _require(ok):
    if not ok:
        raise ValueError("Mac IDE 설치 파일과 검토 자료의 차이 근거가 일치하지 않습니다.")


def _record(evidence, source, path, data):
    _require(isinstance(data, bytes) and data)
    evidence.append(dict(source=source, path=path, sha256=sha256(data).hexdigest()))
    return data


def _installed(root, row, origin, ide):
    name, version, label, owner, paths = CASES[root]
    native = root in (CORE, GIT)
    attention = ["파일 차이"] if native else (["선언 확인", "상위 선언과 다름"] if root == EXAMPLE else ["상위 선언과 다름"])
    _require(row["name"] == origin["name"] == name and row["version"] == origin["version"] == version
             and row["attention"] == attention and row["label"] == label and origin["declarations"] == [label]
             and origin["ref"] == "package:" + row["location"] and origin["owner"] == owner
             and origin["kind"] == ("npm" if native else "nested")
             and origin["owner_declaration"] == ("" if native else "MIT")
             and origin["source_path"] == (PKG if native else root.rstrip("/").rsplit("/", 1)[1] + "/" + PKG))
    _require(set(origin["files"]) == set(paths) and origin["installed"] == len(paths)
             and origin["changed"] == origin["not_checked"] == 0
             and origin["missing"] == int(native) and origin["matched"] == len(paths) - int(native)
             and origin["differences"] == ([BINARY] if native else []))
    installed = {}
    for path in paths:
        raw = ide(root + path)
        digest = sha256(raw).hexdigest()
        state, source = ("missing", None) if path == BINARY else ("matched", digest)
        _require(origin["files"][path] == dict(sha256=digest, source_sha256=source, state=state))
        installed[path] = raw
    pkg = json.loads(installed[PKG])
    _require(origin["manifest_sha256"] == sha256(installed[PKG]).hexdigest()
             and pkg["name"] == name and pkg["version"] == version and pkg.get("license", "NOASSERTION") == label)
    return installed, pkg


def _image(raw):
    """Return comparable Mach-O bytes after locating UUID and signature via the load commands."""
    magic, cpu, _, kind, count, length, _, _ = struct.unpack_from("<8I", raw)
    _require((magic, cpu, kind) == (0xfeedfacf, 0x0100000c, 8) and 2 <= count <= 128)
    pos, end = 32, 32 + length
    uuid = signature = None
    for _ in range(count):
        command, size = struct.unpack_from("<II", raw, pos)
        _require(size >= 8 and size % 8 == 0 and pos + size <= end <= len(raw))
        if command == 0x1b:  # LC_UUID
            _require(uuid is None and size == 24)
            uuid = pos + 8
        if command == 0x1d:  # LC_CODE_SIGNATURE
            _require(signature is None and size == 16)
            signature, span = struct.unpack_from("<II", raw, pos + 8)
            _require(end < signature and signature + span == len(raw)
                     and raw[signature:signature + 4] == b"\xfa\xde\x0c\xc0")
        pos += size
    _require(pos == end and uuid is not None and signature is not None)
    return raw[:uuid] + bytes(16) + raw[uuid + 16:signature], raw[uuid:uuid + 16], raw[signature:]


def _native(files, pkg):
    target, = json.loads(files["binding.gyp"])["targets"]
    condition, = target["conditions"]
    _require(pkg["scripts"]["install"] == "node-gyp rebuild" and target["target_name"] == "vscode_fs"
             and condition[0] == "OS=='mac'" and condition[1]["sources"] == ["src/copyfile.cc"]
             and b"NODE_API_MODULE(vscode_fs, Init)" in files["src/copyfile.cc"]
             and b"require('../build/Release/vscode_fs.node')" in files["lib/native.js"])
    return _image(files[BINARY])


def _nested(root, files, pkg, owner, text, ide):
    parent = root.rstrip("/").rsplit("/", 1)[0] + "/"
    package = json.loads(ide(parent + PKG))
    _require(package["name"] + "@" + package["version"] == owner and package["license"] == "MIT"
             and ide(parent + "LICENSE") == text)
    if root == NODE:
        loader = ide(parent + "dist/index.js")
        _require(package["main"] == "dist/index.js" and pkg["module"] == "node_maintainer.js"
                 and b'require("../node-maintainer/node_maintainer")' in loader
                 and b'require("../node-maintainer/node_maintainer_bg.wasm")' in loader
                 and b"node_maintainer_1.initSync" in loader
                 and files["node_maintainer_bg.wasm"].startswith(b"\0asm\1\0\0\0")
                 and b"https://github.com/orogene/orogene/blob/main/LICENSE" in files["README.md"])
        return ("내장 실행 모듈",
                "상위 패키지는 MIT를 선언하지만 실행 진입점에서 Apache-2.0을 선언한 node-maintainer의 JS와 "
                "WebAssembly를 불러옵니다. 설치 파일 7개가 원본 대조 기록과 일치하며 연결된 고지는 상위 MIT 원문입니다.",
                "README가 가리키는 Orogene에서 0.3.23에 해당하는 소스와 LICENSE를 대조하고 NOTICE 유무를 확인하세요.")
    readme = ide(parent + "readme.markdown")
    _require("license" not in pkg and "licenses" not in pkg
             and b"# example\n" in readme and b"``` json\n" + files[PKG] + b"```" in readme
             and b"require('../')" in files["url.js"] and b"github(require('./package.json'))" in files["url.js"])
    return ("문서 예제",
            "상위 github-from-package의 README 예제와 package.json이 바이트 단위로 같습니다. "
            "url.js가 이 JSON을 예제 입력으로 사용합니다. 두 파일 모두 대조 기록과 일치하며 예제에는 별도 선언이 없습니다.",
            "상위 MIT 고지가 예제에도 적용되는지 확인하세요. 예제가 불필요하면 다음 빌드에서 제외하고 다시 검사하세요.")


def assess(report: dict, read_ide, read_review, *, baseline_1020=False) -> list[dict]:
    """Return four verified observations in report order, without changing any release decisions."""
    try:
        summary = report["ide_summary"]
        _require(type(baseline_1020) is bool)
        if baseline_1020:
            _require(report["release"] == "R10.20" and report["production_approved"] is False
                     and report["schema"] == "autograde.semester-review.v1"
                     and summary["extension"] == report["payload"]["ide_version"] == "0.5.38")
        else:
            _require(report["release"] == "R10.19" and summary["extension"] == "0.5.37")
        _require(summary["origins_path"] == ORIGINS and report["license_review_complete"] is False)
        rows = [r for r in report["rows"] if {"파일 차이", "상위 선언과 다름"}.intersection(r["attention"])]
        _require(len(rows) == len(CASES) and {r["location"] for r in rows} == {root + PKG for root in CASES})
        raw = read_review(ORIGINS)
        origins = json.loads(raw)
        _require(origins["schema"] == "autograde.instructor-mac-sources.v1"
                 and summary["artifacts"] == [dict(path="Autograde IDE.app.zip", sha256=origins["archive_sha256"])]
                 and origins["license_review_complete"] is False)
        result, binaries = [], {}
        for row in rows:
            location = row["location"]
            root = location.removesuffix(PKG)
            origin = origins["supplemental"]["package:" + location]
            evidence = []
            _record(evidence, "review", ORIGINS, raw)
            notice, = origin["notices"]
            digest = notice["sha256"]
            native = root in (GIT, CORE)
            folder = "notices/ide-sources/text/" if native else "notices/ides/text/"
            _require(re.fullmatch("[a-f0-9]{64}", digest) and notice["file"] == folder + digest + ".txt"
                     and notice["kind"] == ("cglicenses" if native else "parent")
                     and row["links"] == [[notice["path"], notice["file"]]])
            text = _record(evidence, "review", notice["file"], read_review(notice["file"]))
            _require(sha256(text).hexdigest() == digest and b"mit license" in text.lower())

            def ide(path):
                return _record(evidence, "ide", path, read_ide(path))

            files, pkg = _installed(root, row, origin, ide)
            if native:
                binaries[root] = (files[BINARY], _native(files, pkg), origin["source_sha256"])
                category = "네이티브 빌드 산출물"
                finding = ("13개 중 12개가 원본 대조 기록과 일치합니다. 추가된 vscode_fs.node는 node-gyp 설정과 "
                           "로더가 가리키는 Mac arm64 모듈입니다. 두 설치본의 차이는 UUID와 서명 영역에만 있습니다.")
                action = "동일한 도구와 원본으로 다시 빌드해 모듈을 대조하고 빌드 기록과 고지 출처를 보관하세요."
            else:
                category, finding, action = _nested(root, files, pkg, origin["owner"], text, ide)
            result.append(dict(location=location, name=row["name"] + "@" + row["version"],
                               category=category, finding=finding, action=action, evidence=evidence))
        _, (left, uid, sign), source = binaries[GIT]
        _, (right, uid2, sign2), source2 = binaries[CORE]
        _require(left == right and uid != uid2 and sign != sign2 and source == source2)
        for item in result:
            root = item["location"].removesuffix(PKG)
            if root in binaries:
                other = CORE if root == GIT else GIT
                _record(item["evidence"], "ide", other + BINARY, binaries[other][0])
        return result
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, struct.error, RecursionError) as exc:
        raise ValueError("Mac IDE의 네 가지 설치 차이를 확인할 수 없습니다.") from exc
