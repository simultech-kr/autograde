"""Compare Microsoft npm release manifests with pinned Git artifacts without running build code."""
from hashlib import sha256
import json


# Neither repository publishes gitHead on these four npm versions. Commits are
# review candidates only. Compare immutable files independently of mutable tags.
_SSH_COMMIT = "4f0fd6a4dd653801fae56743ad191cc75ae49f5b"
_PINS = {
    "@vscode/l10n@0.0.11": (
        "4f1b70b34414fc8303503cd73e67dfd3135bda52", "l10n",
        "9ff6a9bd76bb94ab677ca4edcc03e9f2508d1d9899c0951b65670d9cb8403645",
        "04fc163d720fee3643b7dc64be06fdb748513a3f19d4da406c0d516d424c1bfd",
    ),
    "@vscode/l10n@0.0.18": (
        "fc7e3d79ddb91a2cc24a9730aad912026a43dbf2", "l10n",
        "293375e8e1de0d54c2437079fdc47e6ee4f55a125ca346ac58e61cbd602e959a",
        "4aaa859447a3db374692b940cef70bb380160524db1203c26a969b2849e077f2",
    ),
    "@microsoft/dev-tunnels-ssh@3.12.22": (
        _SSH_COMMIT, "src/ts/ssh",
        "5410936097bb73b69f00535fbcda29696111b24fa624a52664df74a6e997560e",
        "dd146b864fa53c2de5dd20f021dfe579ffe06014c27799dedebe4458bb0abd4b",
    ),
    "@microsoft/dev-tunnels-ssh-tcp@3.12.22": (
        _SSH_COMMIT, "src/ts/ssh-tcp",
        "5aee0897e4c2f29118c9baf6150e39a07041479288b3699036d94b778d9028b3",
        "a0fcbd062fd2e879518e7bbad24b3847c334835b22bdd5fa6a8f00e7b736c19f",
    ),
}
_SSH_RECIPE = {
    "package.json": "b39e2c8eb92e7d54b9cd1b80b015b888a1e82c894da6b8df1619611be63467e0",
    "version.json": "9e2db2260930a5a0f7e96ed3a8bd90a1ad0e06baa4f0e654b9527648d933f84e",
    "build.js": "ba9c7d466e699ccbebc03ec84072af876290fc85ca8aac32add388ff037b4e39",
}
_LICENSE = "c2cfccb812fe482101a8f04597dfc5a9991a6b2748266c47ac91b6a5aae15383"


def _ssh_manifest(raw, recipe, version):
    # Mirror the pinned build.js, lines 105–130. The exact patch number is
    # supplied by the locked npm artifact. A 3.12 declaration alone cannot prove it.
    manifest = json.loads(raw)
    root = json.loads(recipe["package.json"])
    series = json.loads(recipe["version.json"])["version"]
    if series != version.rsplit(".", 1)[0]:
        raise ValueError("SSH 원본의 버전 계열이 다릅니다.")
    manifest["author"] = root["author"]
    manifest["version"] = version
    del manifest["scripts"]
    manifest["main"] = "./index.js"
    for name in manifest["dependencies"]:
        if name.startswith(root["name"]):
            manifest["dependencies"][name] = "~" + series
    return json.dumps(manifest, indent="\t", ensure_ascii=False).encode()


def verify(owner, commit, hashes, package, fetch):
    """Use only pinned paths below the caller-verified repository and commit."""
    pins = _PINS.get(owner)
    if not pins or pins[0] != commit or owner != f'{package.get("name")}@{package.get("version")}':
        raise ValueError("Microsoft 패키지, 버전 또는 검토 커밋을 확인하세요.")
    _, folder, manifest_pin, readme_pin = pins
    evidence = {}

    def read(path, pin):
        raw = fetch(path, pin)
        if sha256(raw).hexdigest() != pin:
            raise ValueError("Microsoft Git 원본 검사값 불일치 · " + path)
        evidence[path] = pin
        return raw

    manifest = read(folder + "/package.json", manifest_pin)
    readme = read(folder + "/README.md", readme_pin)
    if folder == "l10n":
        selection = "공개 태그 l10n/v0.0.18" if owner.endswith("@0.0.18") else "npm 게시 직전의 저장소"
        basis = f"{selection}에서 package.json과 README가 npm 원본과 일치했습니다."
    else:
        read(folder + "/LICENSE", _LICENSE)
        recipe = {path: read(path, pin) for path, pin in _SSH_RECIPE.items()}
        manifest = _ssh_manifest(manifest, recipe, package["version"])
        readme = readme.replace(b"\n", b"\r\n")
        basis = ("npm 버전으로 build.js의 매니페스트 변환을 재현했습니다. "
                 "README는 줄바꿈 변환 후 일치하며 패키지 폴더의 LICENSE도 대조했습니다.")
    if sha256(manifest).hexdigest() != hashes.get("package.json") or json.loads(manifest) != package:
        raise ValueError("Microsoft 매니페스트와 npm 원본이 다릅니다.")
    if sha256(readme).hexdigest() != hashes.get("README.md"):
        raise ValueError("Microsoft README와 npm 원본이 다릅니다.")
    return dict(basis=basis + " npm의 gitHead는 없어 커밋은 검토 후보입니다.",
                commit=commit, evidence=evidence, npm_git_head=False)
