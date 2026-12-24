"""Read the two supplier SBOMs in the pinned Mac wheel. Never import the wheel.

Optional source archives are fetched only on an explicit build-host request.
Only exact, SHA-256-verified archive members are read; nothing is extracted,
compiled, executed or appended to the distributed application.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import ssl
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener
from zipfile import ZipFile

WHEEL = "cryptography-50.0.2-cp311-abi3-macosx_11_0_arm64.whl"
PIN = "fa8f5efb344d6908a1ce62f4a24e2e5780f825d6f53f5f50ec5ffacac72936cb"
RUST = "cryptography-50.0.2.dist-info/sboms/cryptography-rust.cyclonedx.json"
SSL = "cryptography-50.0.2.dist-info/sboms/sbom.json"
MIB = 1024 * 1024


def components(wheel: bytes) -> list[dict]:
    if sha256(wheel).hexdigest() != PIN:
        raise ValueError("Mac 암호화 패키지가 변경되었습니다. 구성 명세서를 다시 검토하세요.")
    with ZipFile(io.BytesIO(wheel)) as archive:
        rust, native = [json.loads(archive.read(path)) for path in (RUST, SSL)]
    rows = []
    for component in [rust["metadata"]["component"], *rust["components"], *native["components"]]:
        name, version = component["name"], component["version"]
        declaration = next((lic["expression"] for lic in component.get("licenses", [])), "")
        ecosystem = "cargo" if component["purl"].startswith("pkg:cargo/") else "generic"
        row = dict(name=name, version=version, declared=declaration, ecosystem=ecosystem,
                   scope=component.get("scope", "unspecified"), sbom=RUST if ecosystem == "cargo" else SSL)
        if component.get("hashes"):
            digest, = component["hashes"]
            if digest["alg"] != "SHA-256" or not re.fullmatch(r"[a-f0-9]{64}", digest["content"]):
                raise ValueError("내장 소스의 SHA-256을 확인하세요.")
            filename = f"{name}-{version}"
            if ecosystem == "cargo":
                url = f"https://static.crates.io/crates/{name}/{filename}.crate"
            else:
                url = f"https://github.com/openssl/openssl/releases/download/{filename}/{filename}.tar.gz"
                if component["externalReferences"][0]["url"] != url:
                    raise ValueError("OpenSSL 배포 경로를 확인하세요.")
            row.update(source_url=url, source_sha256=digest["content"])
        rows.append(row)
    return rows


class _SourceRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if (urlsplit(req.full_url).hostname != "github.com" or dest.scheme != "https" or
                dest.netloc != "release-assets.githubusercontent.com"):
            raise ValueError("허용된 배포 파일 경로를 벗어났습니다.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _source(row, cache, fetch):
    filename = row["source_url"].rsplit("/", 1)[1]
    path = cache / filename
    maximum = (65 if row["ecosystem"] == "generic" else 8) * MIB
    if not os.path.lexists(path):
        if not fetch:
            raise ValueError("고지 자료 캐시에서 확인할 수 없습니다. " + filename)
        context = ssl.create_default_context()
        if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
            context.load_verify_locations(cafile="/etc/ssl/cert.pem")
        opener = build_opener(_SourceRedirect(), HTTPSHandler(context=context))
        with opener.open(row["source_url"], timeout=45) as response:
            data = response.read(maximum + 1)
        if len(data) > maximum or sha256(data).hexdigest() != row["source_sha256"]:
            raise ValueError("다운로드한 소스의 해시가 일치하지 않습니다. " + filename)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            staged = Path(temp) / "source"
            staged.write_bytes(data)
            staged.chmod(0o600)
            os.link(staged, path)
        return data
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= maximum:
        raise ValueError("소스 파일 경로를 확인하세요. " + filename)
    with path.open("rb") as f:
        data = f.read(maximum + 1)
    if sha256(data).hexdigest() != row["source_sha256"]:
        raise ValueError("저장한 소스의 해시가 다릅니다. " + filename)
    return data


def _notices(row, content):
    prefix = f'{row["name"]}-{row["version"]}'
    out = {}
    with tarfile.open(fileobj=io.BytesIO(content), mode="r|gz") as archive:
        for entry in archive:
            # Only root licensing documents and notices from the reviewed archives.
            if not entry.name.startswith(prefix + "/"):
                continue
            name = entry.name[len(prefix)+1:]
            if not re.fullmatch(r"(?:COPYRIGHT|LICEN[CS]E|COPYING|NOTICE)(?:[._-][A-Za-z0-9._-]+)?", name, re.I):
                continue
            path = "notices/native/" + prefix + "/" + name.removesuffix(".txt") + ".txt"
            if not entry.isfile() or not 0 < entry.size < MIB or path in out:
                raise ValueError("유효하지 않은 원문입니다. " + path)
            text = archive.extractfile(entry).read()
            if not text.decode("utf-8").strip() or b"\x00" in text:
                raise ValueError("원문을 읽을 수 없습니다. " + path)
            out[path] = text
    return out


def _workspace(wheel, rows, cache, fetch):
    """Prove which entries inherit the workspace declaration and top-level notices."""
    import tomllib

    lock = tomllib.loads((Path(__file__).resolve().parents[1] / "uv.lock").read_text(encoding="utf-8"))
    package, = [p for p in lock["package"] if p["name"] == "cryptography" and p["version"] == "50.0.2"]
    sdist = package["sdist"]
    if (sdist["hash"] != "sha256:7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5"
            or not re.fullmatch(r"https://files\.pythonhosted\.org/packages/[a-f0-9/]+/cryptography-50\.0\.2\.tar\.gz",
                                sdist["url"])):
        raise ValueError("암호화 패키지의 소스 배포본을 다시 확인하세요.")
    src = dict(ecosystem="pypi", source_url=sdist["url"], source_sha256=sdist["hash"][7:])
    content = _source(src, cache, fetch)
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as source, ZipFile(io.BytesIO(wheel)) as installed:
        def read(name):
            member = source.getmember("cryptography-50.0.2/" + name)
            if not member.isfile() or not 0 < member.size < MIB:
                raise ValueError("소스 배포본 안의 구성 파일을 확인하세요.")
            return source.extractfile(member).read()

        for name in ("LICENSE", "LICENSE.APACHE", "LICENSE.BSD"):
            if read(name) != installed.read("cryptography-50.0.2.dist-info/licenses/" + name):
                raise ValueError("소스와 패키지의 상위 원문이 일치하지 않습니다.")
        workspace = tomllib.loads(read("Cargo.toml").decode())["workspace"]
        pending = {row["name"]: row for row in rows if "source_url" not in row}
        for member in workspace["members"]:
            path = member.rstrip("/") + "/Cargo.toml"
            package = tomllib.loads(read(path).decode())["package"]
            row = pending.pop(package["name"])
            if any(package[prop] != {"workspace": True} or workspace["package"][prop] != row[key]
                   for prop, key in (("version", "version"), ("license", "declared"))):
                raise ValueError("Rust 작업 영역의 선언이 일치하지 않습니다.")
            row.update(workspace_path=path, workspace_source=src["source_url"], workspace_sha256=src["source_sha256"])
        if pending:
            raise ValueError("상위 패키지와 일치하지 않는 구성요소가 있습니다.")


def inspect_native(wheel: bytes, cache: Path | None, *, fetch=False):
    rows = components(wheel)
    files = {}
    if fetch and cache is None:
        raise ValueError("소스 저장 경로를 지정하세요.")
    if cache is not None:
        if fetch:
            cache.mkdir(parents=True, mode=0o700, exist_ok=True)
        if not cache.is_dir() or cache.resolve() != cache.absolute():
            raise ValueError("실제 소스 자료 폴더를 지정하세요.")
        _workspace(wheel, rows, cache, fetch)

    def notices(row):
        if cache is None or "source_url" not in row:
            return {}
        return _notices(row, _source(row, cache, fetch))

    with ThreadPoolExecutor(max_workers=4) as pool:
        for row, evidence in zip(rows, pool.map(notices, rows), strict=True):
            row["notices"] = sorted(evidence)
            if files.keys() & evidence.keys():
                raise ValueError("소스 원문 경로가 중복되었습니다.")
            files.update(evidence)
    return rows, files
