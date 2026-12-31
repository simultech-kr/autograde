"""Collect additional project notices for manual review, without altering a Mac installation.

An upstream file added later and a dynamic template are NOT version-specific
notices inside the original releases. Neither closes any license review item.
Only the fixed source URLs below are requested. No downloaded code is executed.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile


FONT = "https://raw.githubusercontent.com/foliojs/fontkit/"
OSS = "https://raw.githubusercontent.com/developit/oss.ninja/92643be13a90935a93b0c51e4ebf54e24371de1e/"
COMMENT = "https://github.com/foliojs/fontkit/pull/300#issuecomment-7012715374"
# A repository member responded to questions about older versions. Pin the
# relevant fields only; reactions and user avatars can change independently.
SOURCES = {
    "fontkit": (FONT + "d65a577ea30bfce9ce84dc8045860b2abbc1968b/LICENSE",
                "cf22b8198f0886a8d4626121579114f23141070e1fceab02ab3c1c361e163440"),
    "comment": ("https://api.github.com/repos/foliojs/fontkit/issues/comments/7012715374",
                "8d0d1dd32baac0f88efb3922707581e5427e824baa285c8d3c9b2ef782f6f155"),
    "oss_package": (OSS + "package.json", "8dfd67fa0f0061b6e5e704075902e3bbcf6488eec459e9aa5613809244eb9ee3"),
    "oss_worker": (OSS + "src/lib/ossninja-worker.js", "4bb6f1d04ab28a6dbeba9ca99aee5c8eea33cc029bc937519a40224ebad84dd6"),
    "oss_fields": (OSS + "src/routes/license/index.js", "4c94d0b4f84d0c44050f13c0af7c2dd94dbcaea96ac9c5c428c5d21fb7ddb630"),
    "oss_template": ("https://registry.npmjs.org/license.js/-/license.js-2.1.0.tgz",
                     "88848419a2b4808f65acff9a5fe04a2d9b5de5e0d554b60217339dd07fe6e0dc"),
}
PACKAGES = {
    "fontkit": ("2.0.2", "foliojs/fontkit", "bd386c393cbe7e247c382e2afb1bf25b39f4549b",
                "f9f926e7399a1a2533fd72614a2b2cdfab07e34a1d849c77a132f03a581b1510",
                "8a1cf12d8ae7277f047c3000af7677927f2da9243627223ba5715d40df4979d6"),
    "unistore": ("3.4.1", "developit/unistore", "c266d1fb93b7c585d1a9110f4da35af0991a624c",
                 "894e04593ba98d04f8225eb3f3a9505e232853b27a03ad7d84318a2cf2fbee83",
                 "9e24224113e53a805fe76ed8084e13697a070061191f627c2053c0ea67f5c364"),
}
for name, (version, repo, commit, package, readme) in PACKAGES.items():
    SOURCES[name + "_npm"] = (f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz", package)
    SOURCES[name + "_readme"] = (f"https://raw.githubusercontent.com/{repo}/{commit}/README.md", readme)

TEMPLATE = "a568830569a01ce0075873bba1637dc2b188939b87b11eb63a20df7cc3460e13"
CATALOG = "cb352088a5bbd8fb92cc3c01bfb287fabb38d7bb5ae32c74e87c03883db714e8"
CATALOG_1046 = "3994605ff810333207dfbfb0268add03f9ee16faa3336664697156f21d2f11c5"
CATALOG_1046_1 = "aa15a6e4446d4263696f2729a38041a897b1a1c5662b5ea33bf8508adf1b02bb"
CATALOG_1047 = "285d732655874cffadad7e2a53e3e486837c0777ba0922bbac27432fbf103b54"
CATALOG_1048 = "71dae541dc8311c36d4760bc2b2c62b12df7ff3798149fc4d03d97bc6cc38e70"
CATALOG_1049 = "61d464082a30cb2dc1b302e1c3dd0bcd3036972fee05fb6e3f9577072add46c9"
CATALOG_1049_2 = "14e286b331e729095e9876889169524597bd5bad3179c18474139e506c0be819"
CATALOG_1048_1 = "3d6bc127251dcb66909cd6f98ff33b3c7eb3703a8198c351164b032b14fafd30"
FILES = {"fontkit": "fontkit-project-LICENSE.txt", "oss_template": "oss-ninja-MIT-template.txt"}
NOTES = {
    "fontkit": "2.0.2에는 MIT 선언만 있습니다. 프로젝트가 뒤에 추가한 고지 전문과 전체 출시판의 MIT 적용에 관한 구성원의 설명을 대조하세요. 이전 배포본에 대한 정확한 표기와 제3자 코드 범위는 추가 검토 대상입니다.",
    "unistore": "3.4.1 README는 Jason Miller와 동적 고지 생성기를 명시합니다. 연결된 생성기의 MIT 서식입니다. 연도와 조직을 임의로 채우지 않았습니다. 원래 웹사이트에서 사용한 배포본과 당시 출력은 확인되지 않았습니다.",
}


def check(condition):
    if not condition:
        raise ValueError("원본 출처, 설치본 고지 목록 또는 검토 자료의 검증값이 다릅니다.")


def digest(data):
    return sha256(data).hexdigest()


def fetch(key):
    url, pin = SOURCES[key]
    raw = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "--fail", "--silent", "--show-error",
                          "--connect-timeout", "6", "--max-time", "30", "--max-filesize", "1500000", url],
                         check=True, capture_output=True, timeout=35).stdout
    if key == "comment":
        # Retain the comment reference and verification digest, not the author's profile.
        issue = json.loads(raw)
        check(issue["author_association"] == "MEMBER" and issue["html_url"] == COMMENT)
        fields = {k: issue[k] for k in ("html_url", "author_association", "body", "updated_at")}
        fields["user"] = issue["user"]["login"]
        raw = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    check(digest(raw) == pin)
    return raw


def member(raw, filename):
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        item = archive.getmember("package/" + filename)
        check(item.isfile() and 0 < item.size < 40000)
        return archive.extractfile(item).read()


def collect():
    with ThreadPoolExecutor(4) as pool:
        data = dict(zip(SOURCES, pool.map(fetch, SOURCES)))
    for name, (version, *_) in PACKAGES.items():
        raw = data[name + "_npm"]
        package = json.loads(member(raw, "package.json"))
        check((package["name"], package["version"], package["license"]) == (name, version, "MIT"))
        check(member(raw, "README.md") == data[name + "_readme"])
    check(b"https://oss.ninja/mit/developit" in data["unistore_readme"])
    check(json.loads(data["oss_package"])["dependencies"]["license.js"] == "^2.1.0")
    check(b"license.js/licenses" in data["oss_worker"] and b"getFullYear()" in data["oss_fields"])
    return {FILES["fontkit"]: data["fontkit"], FILES["oss_template"]: member(data["oss_template"], "licenses/MIT.txt")}


def manifest(catalog):
    catalog_pin = digest(catalog)
    check(catalog_pin in (CATALOG, CATALOG_1046, CATALOG_1046_1, CATALOG_1047, CATALOG_1048, CATALOG_1048_1,
                          CATALOG_1049, CATALOG_1049_2))
    rows = json.loads(catalog)["components"]
    entries = []
    for name, (version, _, commit, package, _) in PACKAGES.items():
        number, = [i for i, r in enumerate(rows, 1) if (r["name"], r["version"]) == (name, version)]
        original = rows[number - 1]["evidence"]
        check(original["scope"] == "declaration" and original["sources"][0]["sha256"] == package)
        entries.append(dict(catalog_row=number, name=name, version=version, source_commit=commit,
                            notice_in_release=False, review_required=True, note=NOTES[name],
                            file=FILES["fontkit" if name == "fontkit" else "oss_template"]))
    # Keep all three original unlinked copies visible. A React project link
    # or npm publisher name does not identify a package-specific notice.
    unlinked = [dict(catalog_row=i, name=r["name"], version=r["version"], review_required=True)
                for i, r in enumerate(rows, 1) if r["name"] in ("client-only", "server-only")
                and r["evidence"]["scope"] == "unlinked"]
    check(len(unlinked) == 3)
    sources = {k: dict(url=url, sha256=pin) for k, (url, pin) in SOURCES.items()}
    sources["comment"].update(link=COMMENT, digest_scope="canonical-json:author_association,body,html_url,updated_at,user.login as user")
    return dict(schema="autograde.mac-notice-evidence.v1", catalog_sha256=catalog_pin, sources=sources,
                files={FILES["fontkit"]: SOURCES["fontkit"][1], FILES["oss_template"]: TEMPLATE},
                entries=entries, unlinked=unlinked, license_review_complete=False, production_approved=False)


def run(catalog, target, offline):
    check(catalog.is_file() and catalog.stat().st_size <= 1000000)
    report = manifest(catalog.read_bytes())
    receipt = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if offline:
        check(target.is_dir() and not target.is_symlink())
        check({p.name for p in target.iterdir()} == {*report["files"], "sources.json"})
        for name, pin in {**report["files"], "sources.json": digest(receipt)}.items():
            path = target / name
            check(not path.is_symlink() and path.is_file() and path.stat().st_size <= 20000)
            check(digest(path.read_bytes()) == pin)
    else:
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        files = collect()
        check({name: digest(data) for name, data in files.items()} == report["files"])
        target.mkdir(mode=0o700)
        for name, raw in {**files, "sources.json": receipt}.items():
            with (target / name).open("xb") as stream:
                stream.write(raw)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", type=Path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify", type=Path)
    args = cli.parse_args()
    run(args.catalog, args.output or args.verify, bool(args.verify))
    print("고지 검토 자료 2건을 확인했습니다. 원문 미연결 3건을 포함한 5건 모두 검토 대기 중입니다.")
