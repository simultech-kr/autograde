"""Attach the cryptography wheel's two verified supplier inventories to its notices.

Review inputs come from python_class_native.inspect_native on the pinned PyPI
wheel and 34 hash-checked archives. Builds and signing consume only the shipped
files. Never execute a wheel or publish paths from the supplier's build host.
"""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import python_class_native as supplier
    from .mac_trial_wheel import verify_wheel
else:
    import python_class_native as supplier
    from mac_trial_wheel import verify_wheel


WHEEL = "wheels/" + supplier.WHEEL
_WHEEL_URL = ("https://files.pythonhosted.org/packages/e5/56/"
              "d194340cc4a57535e82e1bee9e89667ac4b7c13b5d3f59686deae3094dd5/" + supplier.WHEEL)
_SOURCE_URL = ("https://files.pythonhosted.org/packages/9d/af/"
               "182eb91b0df3fe75c4d9f26fe70684569566745f6ba7e5c9c73a862c5252/cryptography-50.0.2.tar.gz")
_SOURCE_PIN = "7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5"
_RUST = "cryptography/hazmat/bindings/_rust.abi3.so"
_RECORD = "cryptography-50.0.2.dist-info/RECORD"
_STABLE = "e94921f0290c03a9d54980e8ded1e20180bee11544264f81e2e9253a0c1d93bf"
_SBOMS = {
    supplier.RUST: "3e83e46564396b435608932504bdf782a7156b841c3b98c16c98c5c82ce6dc90",
    supplier.SSL: "eae61c5ad3197e6c0a30adb3eeab20fa085f1068607667b1137fccf458fe7958",
}
# Fingerprints of the 41 reviewed row-to-notice associations (sorted by
# name and version) and path-to-SHA256 map of 61 crate/OpenSSL + 3 parent texts.
_ROWS = "4acf3b7fe30e665181c765a61008cb4e868801768db31dc5e77d9362a825a3c2"
_TEXTS = "6b372f9a4878760feae2268e0494d8eba43231750ca643efd7d117d664eac01c"
_AUTHORS = "private-nginx/openssl@4/4.1.0/AUTHORS.md"
# openssl-4.0.3/AUTHORS.md in the supplier's source archive. Reuse identical
# bytes, not another distribution's version, scope, license or binary.
_AUTHORS_PIN = "b9f638dfc06b59c2d3b808186c3b30f713805a5db390f5b77b1703ac58acb83e"


def _check(ok):
    if not ok:
        raise ValueError("암호화 패키지의 공급자 명세와 고지 원문을 다시 확인하세요.")


def _pin(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _read(archive, index, path, limit):
    size = archive.getinfo(path).file_size
    _check(0 < size <= limit and not index[path][1])
    data = archive.read(path)
    _check(len(data) == size and sha256(data).hexdigest() == index[path][0])
    return data


def _inventory(data):
    # Re-signing changes the Mach-O payload and its RECORD line. All other
    # records and both SBOMs must still match the original supplier wheel.
    verify_wheel(data)
    with ZipFile(BytesIO(data)) as wheel:
        _check(wheel.getinfo(_RUST).file_size > 0)
        lines = wheel.read(_RECORD).splitlines(keepends=True)
        stable = b"".join(line for line in lines if not line.startswith((_RUST + ",").encode()))
        _check(sha256(stable).hexdigest() == _STABLE)
        specs = {}
        for path, pin in _SBOMS.items():
            _check(0 < wheel.getinfo(path).file_size < 128 << 10)
            raw = wheel.read(path)
            _check(sha256(raw).hexdigest() == pin)
            specs[path] = json.loads(raw)
    rust = specs[supplier.RUST]
    rows = [rust["metadata"]["component"], *rust["components"], *specs[supplier.SSL]["components"]]
    return rows


def _evidence(entry, notices):
    name, version = entry["name"], entry["version"]
    prefix = f"{name}-{version}/"
    cargo = entry["purl"].startswith("pkg:cargo/")
    scope = entry.get("scope", "unspecified")
    declared = next((v["expression"] for v in entry.get("licenses", [])), "")
    sbom = supplier.RUST if cargo else supplier.SSL
    sources = [dict(name="공급자 원본 wheel · 구성 명세", url=_WHEEL_URL, sha256=supplier.PIN, member=sbom)]
    if "hashes" not in entry:
        _check(cargo and name.startswith("cryptography-") and version == "0.50.2")
        folder = "src/rust/" + ("" if name == "cryptography-rust" else name + "/")
        for member in (folder + "Cargo.toml", "Cargo.toml", "LICENSE", "LICENSE.APACHE", "LICENSE.BSD"):
            sources.append(dict(name="cryptography 50.0.2 · 소스 배포본", url=_SOURCE_URL, sha256=_SOURCE_PIN,
                                member="cryptography-50.0.2/" + member))
        proof = "bundle"
        note = "소스 배포본에서 상위 작업 공간의 버전과 라이선스 선언을 상속합니다. 상위 고지 세 개는 wheel과 동일합니다."
    else:
        digest, = entry["hashes"]
        _check(digest["alg"] == "SHA-256")
        proof = "direct"
        if cargo:
            url = f"https://static.crates.io/crates/{name}/{name}-{version}.crate"
            members = [path.removeprefix("native/").removesuffix(".txt") for path in notices]
            _check(all(member.startswith(prefix) for member in members))
            note = ("공급자가 제외한 빌드 관련 항목입니다. 실행 파일에 포함되었다는 의미는 아닙니다."
                    if scope == "excluded" else "공급자 명세에 기록된 SHA-256과 일치하는 Rust 소스 배포본에서 원문을 확인했습니다.")
        else:
            _check((name, version) == ("openssl", "4.0.3"))
            url = "https://github.com/openssl/openssl/releases/download/openssl-4.0.3/openssl-4.0.3.tar.gz"
            _check(entry["externalReferences"][0]["url"] == url)
            notices.append(_AUTHORS)
            members = [prefix + "LICENSE.txt", prefix + "AUTHORS.md"]
            note = "OpenSSL 4.0.3의 저작자 목록은 Nginx용 OpenSSL 4.1.0의 파일과 내용이 같아 한 사본을 공유합니다."
        for member in members:
            sources.append(dict(name=f"{name} {version} · 소스 배포본", url=url,
                                sha256=digest["content"], member=member))
    return dict(scope=proof, note=note, sources=sources, ecosystem="cargo" if cargo else "generic",
                supplier_scope=scope, declared=declared)


def attach(archive, index, rows):
    """Only update rows after every supplier item and reviewed document matches."""
    try:
        native = sorted((r for r in rows if r["group"] == "native"), key=lambda r: (r["name"], r["version"]))
        _check(_pin(native) == _ROWS)
        items = _inventory(_read(archive, index, WHEEL, 16 << 20))
        by_key = {(c["name"], c["version"]): c for c in items}
        _check(len(native) == len(items) == len(by_key) == 41)
        _check(Counter(c.get("scope", "unspecified") for c in items) ==
               {"required": 33, "excluded": 7, "unspecified": 1})
        names = {"notices/" + link for row in native for link in row["notices"]}
        texts = {path: sha256(_read(archive, index, path, 1 << 20)).hexdigest() for path in names}
        _check(_pin(texts) == _TEXTS)
        authors = _read(archive, index, "notices/" + _AUTHORS, 1022)
        _check(len(authors) == 1022 and sha256(authors).hexdigest() == _AUTHORS_PIN)
        updates = []
        for row in native:
            _check(row["source"] == WHEEL)
            notices = list(row["notices"])
            evidence = _evidence(by_key.pop((row["name"], row["version"])), notices)
            updates.append((row, notices, evidence))
        _check(not by_key)
    except (BadZipFile, KeyError, IndexError, AttributeError, TypeError, UnicodeError) as exc:
        raise ValueError("암호화 패키지 고지 자료를 읽을 수 없습니다.") from exc
    for row, notices, evidence in updates:
        row.update(notices=notices, evidence=evidence)
