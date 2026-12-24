"""Prepare pinned, offline-only inputs for the Mac classroom's supplemental notices.

Only this explicit command fetches upstream data. The installer and signing
commands use the pinned receipt and exact text files, never the registry.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256, sha512
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory

NEXT = "https://raw.githubusercontent.com/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/"
PW = ("https://raw.githubusercontent.com/microsoft/playwright/3c14ce782706e0a5c474a7034e5eafbd4fe0b7a4/"
      "packages/web/src/third_party/vscode/")
CODE = "https://raw.githubusercontent.com/microsoft/vscode/7c310e7b31e011bda853bc0808905d0320b344f8/"
FONT = "0f1d5219934e96e83b8db162d60b4d8c09b5de1e7d38031cbafe4a3c0f2889c9"
FIXED = {
    "lock": (NEXT + "pnpm-lock.yaml", "0088a7882b8dbf35ecc9b828ead837bba4ac1d1f23f31adfed119515840f4924"),
    "deps": (NEXT + "packages/next/package.json", "47ba4667e4904b7810b1533629969569b0e31663d81a0e8ec1f942b23b95917a"),
    "task": (NEXT + "packages/next/taskfile.js", "07a09b731c54c8fb34bbf2fd8a6b461a84f1360043692d98bb4cdbf50daf86dd"),
    "babel": (NEXT + "packages/next/src/bundles/babel/packages-bundle.js",
              "8a716c5819d39dd7ec76dfebfef240ca75087636541c519435690b2223ef8026"),
    "font": (NEXT + "packages/font/package.json", "2f42225c5455a41318fa97385a140887ac297ce3644aaab39a0e934638dab192"),
    "kit": (NEXT + "packages/font/fontkit.js", "602a499aaf9887ef161c2d0829921fd6c49be0415c398fbfe6c35a134aa64500"),
    "pw": (PW + "codicon.ttf", FONT),
    "code": (CODE + "src/vs/base/browser/ui/codicons/codicon/codicon.ttf", FONT),
    "license": (PW + "LICENSE.txt", "20535828272932407c2f5172aeb714ac7b374a34e5ecb1825af509f2902cde54"),
    "attribution": (CODE + "ThirdPartyNotices.txt", "3cb854fc881dff62dadd75670ff4e2d30d65a3e559f0ebab4cfcd1c4b72e40b3"),
}
README = {
    "constants-browserify": (33, None), "data-uri-to-buffer": (61, b"\n[rfc]:"),
    "http-proxy-agent": (49, None), "https-proxy-agent": (110, b"\n[CONNECT]:"),
    "string-hash": (15, None), "unistore": (250, b"\n\n[preact]:"), "fontkit": (263, None),
}
NAMED = {
    **{"@edge-runtime/" + p: "LICENSE.md" for p in ["cookies", "ponyfill", "primitives"]},
    "setimmediate": "LICENSE.txt", "punycode": "LICENSE-MIT.txt", "css.escape": "LICENSE-MIT.txt",
}
# Both 0.0.1 tarballs contain three files, including an empty JS module.
# These pins also apply to the installed trees, independently of Next's pin.
MARKERS = {
    "client-only": "0787c13085c2222b016897fe4e177219bfcbf416d5575dce2f4663ee55fc0a8d",
    "server-only": "7b3c30dcb3dc674c00538e040e2f73c1874ae2401c4f25110a7c2efda66f8279",
}
RECEIPT = "origins.json"
PIN = "534220873b7c09877d246057bf3d580bf9540758eb53f1082bc24bcae5db2bbd"


def check(ok):
    if not ok:
        raise ValueError("배포본의 고지 출처 또는 파일 해시를 다시 확인하세요.")


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def matches_marker(name, tree):
    """Match every relative filename and SHA-256, including zero-length files."""
    return len(tree) == 3 and digest(encode(tree)) == MARKERS[name]


def _fetch(url):
    check(url.startswith((NEXT, PW, CODE, "https://registry.npmjs.org/")))
    return subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "6",
                           "--max-time", "35", "--max-filesize", "3000000", "--retry", "1", url],
                          stdout=subprocess.PIPE, check=True, timeout=90).stdout


def _fixed(key):
    url, pin = FIXED[key]
    value = _fetch(url)
    check(digest(value) == pin)
    return key, value


def _plan(inputs):
    # Parse just the two importers in this specific authenticated lockfile.
    lock = inputs["lock"].decode()
    deps = json.loads(inputs["deps"])
    font = json.loads(inputs["font"])
    check(deps["version"] == font["version"] == "16.4.6" and font["name"] == "@next/font")
    babel = re.findall(r"require\('([^']+)'\)", inputs["babel"].decode())
    check(len(set(babel)) == len(babel) == 17)
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}", lock, re.M))
    result = []
    for name in [*README, *NAMED, *MARKERS, *babel]:
        package = "font" if name == "fontkit" else "next"
        section = lock.split(f"\n  packages/{package}:\n")[1].split("\n  packages/")[0]
        versions = dict(re.findall(r"^      '?([@./a-zA-Z0-9_-]+)'?:\n        specifier: [^\n]+\n"
                                   r"        version: ([^ (\n]+)", section, re.M))
        version = versions[name]
        check((font if name == "fontkit" else deps)["devDependencies"][name] == version)
        check(re.fullmatch(r"\d+\.\d+\.\d+", version) and re.fullmatch(r"(?:@[a-z-]+/)?[a-z0-9.-]+", name))
        result.append((name, version, integrity[name + "@" + version], name in babel))
    return result


def _excerpt(name, data):
    first, end = README[name]
    section = b"".join(data.splitlines(keepends=True)[first:])
    if end:
        check(section.count(end) == 1)
        section = section.partition(end)[0]
    check(b"License" in section.splitlines()[0])
    if name in ("constants-browserify", "http-proxy-agent", "https-proxy-agent", "data-uri-to-buffer"):
        check(b"Copyright" in section and b"Permission is hereby granted" in section and b"THE SOFTWARE." in section)
    return section


def _npm(plan):
    name, version, sri, babel = plan
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    data = _fetch(url)
    check(len(data) <= 3_000_000 and "sha512-" + b64encode(sha512(data).digest()).decode() == sri)
    member = "package/" + ("README.md" if name in README else NAMED.get(name, "LICENSE"))
    if name in MARKERS:
        member = "package/package.json"
    selected = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for item in archive:
            check(item.isfile() or item.isdir())
            if name in MARKERS:
                check(item.name.startswith("package/") and len(selected) < 3 and 0 <= item.size <= 1024)
            elif item.name not in ("package/package.json", member):
                continue
            else:
                check(0 < item.size < 250000)
            check(item.name not in selected and item.isfile() and not item.issparse())
            selected[item.name] = archive.extractfile(item).read()
    if name in MARKERS:
        check(matches_marker(name, {k.removeprefix("package/"): digest(v) for k, v in selected.items()}))
    manifest = json.loads(selected["package/package.json"])
    check(manifest["name"] == name and manifest["version"] == version)
    ref = dict(name=f"{name} {version}", url=url, sha256=digest(data), member=member)
    notice = None
    if name not in MARKERS:
        notice = selected[member]
        if name in README:
            notice = _excerpt(name, notice)
            ref["member"] += " · License"
        check(notice.decode("utf-8").strip() and b"\0" not in notice)
    return name, version, babel, ref, notice


def prepare():
    with ThreadPoolExecutor(max_workers=5) as pool:
        inputs = dict(pool.map(_fixed, FIXED))
        packages = list(pool.map(_npm, _plan(inputs)))

    def ref(key, title, part=""):
        url, pin = FIXED[key]
        return dict(name=title, url=url, sha256=pin, member=part)

    def record(scope, note, refs, files):
        return dict(scope=scope, note=note, sources=refs, files=files)

    shared = [ref("deps", "Next.js 16.4.6 · 빌드 의존성"), ref("lock", "Next.js · 잠금 파일"),
              ref("task", "Next.js · 포함 방식")]
    babel = record("bundle", "직접 불러오는 패키지 17개의 고지입니다. 하위 의존성과 적용 범위는 별도 검토 대상입니다.",
                   [ref("babel", "Babel 번들 · 직접 의존성"), *shared], [])
    records = {"babel-packages": babel}
    files = {}
    for name, version, part, source, data in packages:
        if name in MARKERS:
            records[name] = record("unlinked", "패키지에 MIT 표기가 있으나 독립된 고지 원문을 확인하지 못했습니다.",
                                   [source, *shared], [])
            continue
        filename = name.replace("@", "").replace("/", "-") + "-" + version + ".txt"
        check(filename not in files)
        files[filename] = data
        if part:
            babel["sources"].append(source)
            babel["files"].append(filename)
            continue
        refs = [source, *shared]
        scope = "direct"
        note = f"Next.js의 빌드 입력 {name} {version}에서 가져온 고지입니다."
        if name == "fontkit":
            refs = [source, ref("font", "@next/font"), ref("kit", "fontkit 가져오기"), *shared]
            scope, note = "declaration", "fontkit 2.0.2 README에서 MIT 표기만 확인했습니다. 고지 전문을 확인해야 합니다."
        elif name == "unistore":
            scope, note = "declaration", "unistore 3.4.1 README에는 저작자와 MIT 링크가 있습니다. 고지 전문을 확인해야 합니다."
        elif name == "string-hash":
            note = "string-hash 1.1.3 README의 저작자 선언과 CC0 참조 주소입니다."
        records[name] = record(scope, note, refs, [filename])
    records["@next/font"] = record("reference", "Next.js 16.4.6 저장소의 고지입니다. 내장 fontkit은 별도 항목으로 확인하세요.",
                                   [ref("font", "@next/font · 같은 저장소"), *shared], [])
    excerpt = b"".join(inputs["attribution"].splitlines(keepends=True)[2063:2461])
    check(digest(excerpt) == "7e5e83dc38753c1ff6fb0fb5a25162ae5013a41fec0deffb66c5e5345e41ae77")
    files["codicon-attribution.txt"], files["codicon-license.txt"] = excerpt, inputs["license"]
    records["Codicon"] = record(
        "reference", "Playwright의 글꼴 3개가 아래 두 저장소의 파일과 일치합니다. 참고 고지에 적힌 버전은 글꼴의 확정 버전이 아닙니다.",
        [ref("pw", "Playwright · 글꼴"), ref("code", "VS Code · 글꼴"),
         ref("attribution", "VS Code · Codicon 고지", "2064–2461"), ref("license", "Playwright · 같은 폴더의 고지")],
        ["codicon-attribution.txt", "codicon-license.txt"])
    check(len(records) == 18 and len(files) == 32)
    receipt = encode(dict(records=records, hashes={k: digest(v) for k, v in files.items()}))
    return {RECEIPT: receipt, **files}


def verify(read):
    """Validate only fixed paths from an authenticated receipt, before reading any member."""
    raw = read(RECEIPT)
    check(digest(raw) == PIN)
    receipt = json.loads(raw)
    files = {RECEIPT: raw}
    for key, pin in receipt["hashes"].items():
        check(re.fullmatch(r"[a-z0-9][a-z0-9.-]+\.txt", key))
        files[key] = read(key)
        check(digest(files[key]) == pin)
    return files


def inputs(folder):
    def read(key):
        path = folder / key
        check(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size < 1 << 20)
        return path.read_bytes()
    check(folder.is_dir() and not folder.is_symlink())
    return verify(read)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--offline", action="store_true", help="Check an already prepared folder without downloading")
    args = parser.parse_args()
    os.umask(0o077)
    folder = args.output.absolute()
    if not args.offline:
        if os.path.lexists(folder):
            parser.error("새 폴더를 사용하거나 --offline으로 기존 파일을 확인하세요.")
        files = verify(prepare().__getitem__)
        with TemporaryDirectory(dir=folder.parent) as scratch:
            result = Path(scratch) / "notices"
            result.mkdir()
            for name, value in files.items():
                (result / name).write_bytes(value)
            result.rename(folder)
    data = inputs(folder)
    print(f"추가 고지와 출처 파일 {len(data)}개를 확인했습니다.")


if __name__ == "__main__":
    main()
