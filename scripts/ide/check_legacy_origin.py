"""Compare selected files in four locked npm packages to later notice-bearing commits.

The caller validates the npm archive, repository URL, notice and cache. These commits
are not asserted to be the release commits, even when the package version matches.
"""
from hashlib import sha256
import json
import re


# All paths below are fixed here, never selected by package.json or a URL argument.
_COMMITS = {
    "boolbase@1.0.0": ("be0bcd8a4e917a0a5895e95b523fbbed05a64871", ("index.js", "README.md"),
                       "index.js와 README.md가 일치합니다. package.json에서 테스트 명령이 바뀌었습니다."),
    "format@0.2.2": ("91b6bd78af9b061c90010b86d83caa051edeb1ea", ("format.js", "format-min.js", "Readme.md"),
                     "format.js와 format-min.js가 일치합니다. 홈페이지 주소와 Readme.md가 바뀌었습니다. "
                     "소스와 고지문의 저작권 연도도 확인하세요."),
    "load-yaml-file@0.2.0": ("c4e5e906567e68d7dbb282ba45300af39767377c", ("index.js", "readme.md"),
                             "package.json, index.js, readme.md가 일치합니다."),
    "tr46@0.0.3": ("3a6f29721e7063b9ffd421e461a54beae6170001", ("index.js",),
                   "package.json과 index.js가 일치합니다. 생성 파일 lib/mappingTable.json은 별도 검토 대상입니다."),
}

# The differences are exact pairs (npm SHA-256, notice commit SHA-256).
_DIFFERENCES = {
    ("boolbase@1.0.0", "package.json"): (
        "ca09c0dccbfc43be6be0ac89e9ffa19b64b30f9c74c64da27f719a7244a25e30",
        "13a235c1d3370bd9d6e5b7cf1ffbba647ff6176de9d987c8f7908e9e9c7ccf4d"),
    ("format@0.2.2", "package.json"): (
        "0754698e3180d26da07fa0ca1fbfce331c0e1652db512aee35b443204bdec553",
        "107cad8fb7e9007ca8f66bdcde015d2d43eae4b7555a76653ba7f3d5ccdc818b"),
    ("format@0.2.2", "Readme.md"): (
        "e078ab4217332db9ac446cdf23e932eabd21d6db7c239a6495df4d3802251f20",
        "6a027723d5b9b480202de9f8e460f826c3f5258ca2c30c3689f22af3520ec54c"),
}
_MAPPING = "b6b39724dca9011113a08d9d6910204062b58169e98952acdfbd19bf2c31bbff"


def verify(owner, commit, hashes, package, fetch):
    """Return positive comparison evidence only for the pinned, selected file set."""
    if (owner not in _COMMITS or _COMMITS[owner][0] != commit
            or f"{package.get('name')}@{package.get('version')}" != owner):
        raise ValueError("검토할 npm 패키지와 고지문 커밋을 확인하세요.")
    _, selected, basis = _COMMITS[owner]
    evidence = {}
    for path in ("package.json", *selected):
        npm = hashes.get(path)
        pair = _DIFFERENCES.get((owner, path))
        if not isinstance(npm, str) or not re.fullmatch("[a-f0-9]{64}", npm) or (pair and npm != pair[0]):
            raise ValueError(f"npm 파일 검사값을 확인하세요. {owner} {path}")
        expected = pair[1] if pair else npm
        raw = fetch(path, expected)
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"고지문 커밋의 파일이 다릅니다. {owner} {path}")
        if path == "package.json":
            manifest = json.loads(raw)
            if owner == "boolbase@1.0.0" and manifest.get("scripts") == {"test": "node tests.js"}:
                manifest["scripts"] = {"test": 'echo "Error: no test specified" && exit 1'}
            elif owner == "format@0.2.2" and manifest.get("homepage") == "https://samhuri.net/projects/format":
                manifest["homepage"] = "http://samhuri.net/proj/format"
            if manifest != package:
                raise ValueError(f"패키지 정보에 검토되지 않은 변경이 있습니다. {owner}")
        evidence[path] = {"npm_sha256": npm, "git_sha256": expected,
                          "state": "different" if pair else "matched"}
    if owner == "tr46@0.0.3":
        if hashes.get("lib/mappingTable.json") != _MAPPING:
            raise ValueError("tr46 매핑 데이터 검사값이 다릅니다.")
        evidence["lib/mappingTable.json"] = {"npm_sha256": _MAPPING, "state": "not_compared"}
    return {"basis": "배포 후 같은 버전의 고지문 커밋과 대조했습니다. " + basis,
            "commit": commit, "files": evidence}
