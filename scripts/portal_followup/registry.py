"""Validate the 96 physical package payloads against pinned registry evidence.

Only fetch() contacts registries. No package is installed, unpacked to disk or
imported. Offline verification uses the release team's installed Sigstore roots
and pinned publisher identities, never a root or identity supplied by a kit.
"""
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote
from zipfile import ZipFile

from scripts.build_compact_portal import encode
from scripts.institution_packages import digest, require
from scripts.portal_intake import catalog
from scripts.portal_followup.releases import for_number
from scripts.portal_intake.notices import _checked

# Locked to 96 package digests, shared only while both payload sets match exactly.
LOCK = Path(__file__).with_name("registry53.lock.json")
LOCK_PIN = "629398bd2c7abc9a197d13b46618dcab91d8a9459cb8445a83e2e8b463028fba"
KEYS_URL = "https://registry.npmjs.org/-/npm/v1/keys"
KEYS_SHA = "faf23d8753d5bb79df250f10391ac89b63ecf7743e48487a544a99c847f9c8df"
SLSA = "https://slsa.dev/provenance/v1"
OIDC = "https://token.actions.githubusercontent.com"
# The registry still supplies these historical signatures. A signature that
# matches an expired key is not presented as a currently trusted signature.
CURRENT_KEY = "SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U"
HISTORICAL_KEY = "SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA"


def packages(media, *, number=53):
    """Return deduplicated, byte-checked packages and their exact installation scopes."""
    version = for_number(number).version
    rows = {}
    for name, pin in sorted(catalog.expected(number).items()):
        if name == catalog.update(number):
            continue  # program-only ZIP does not deliver a dependency archive
        src = catalog.source(media, name, number)
        inner = name.replace(f"Server-{version}-", "Compact-")
        with ZipFile(BytesIO(_checked(src, pin, 160 << 20))) as outer:
            with ZipFile(BytesIO(outer.read(inner))) as kit:
                manifest = json.loads(kit.read("manifest.json"))
                data = kit.read("packages.zip")
        key = manifest["edition"] + "/" + manifest["target"]
        require(name == catalog.install(*key.split("/"), number)
                and manifest["release"] == version
                and manifest["files"]["packages.zip"] == {"sha256": digest(data), "size": len(data)},
                "패키지 원본이 다릅니다.")
        with ZipFile(BytesIO(data)) as z:
            entries = manifest["packages"]
            require(len(z.namelist()) == len(set(z.namelist())) == len(entries)
                    and set(z.namelist()) == {r["member"] for r in entries}, "패키지 목록을 확인하세요.")
            for item in entries:
                raw = z.read(item["member"])
                h = digest(raw)
                require(h == item["sha256"] and len(raw) == item["size"]
                        and (item["kind"] == "wheel" or
                             item["kind"] == "npm" and sha512(raw).hexdigest() == item["sha512"]),
                        "압축 파일에 기록된 패키지 지문을 확인하세요.")
                row = rows.setdefault(h, {**item, "targets": []})
                require(all(row[k] == v for k, v in item.items()) and key not in row["targets"],
                        "패키지와 대상이 일치하지 않습니다.")
                row["targets"].append(key)
    require(len(rows) == 96 and sum(r["kind"] == "npm" for r in rows.values()) == 72,
            f"{version} 패키지 구성을 확인하세요.")
    return rows


def endpoints(row):
    """Never follow an arbitrary link embedded in registry or package metadata."""
    name, v = row["name"], row["version"]
    if row["kind"] == "npm":
        name = name.replace("/", "%2f")
        return (f"https://registry.npmjs.org/{name}/{v}",
                f"https://registry.npmjs.org/-/npm/v1/attestations/{name}@{v}")
    file = Path(row["member"]).name
    return f"https://pypi.org/pypi/{name}/{v}/json", f"https://pypi.org/integrity/{name}/{v}/{file}/provenance"


def snapshot(row, meta, proof):
    """Keep package facts and signature material, omit unrelated author or registry fields."""
    name, v, h = row["name"], row["version"], row["sha256"]
    if row["kind"] == "npm":
        require((meta["name"], meta["version"]) == (name, v), "npm 이름·버전이 다릅니다.")
        dist = meta["dist"]
        bundle = None
        if proof is not None:
            require(dist["attestations"]["url"] == endpoints(row)[1], "npm 출처 경로가 다릅니다.")
            entry, = [a for a in proof["attestations"] if a["predicateType"] == SLSA]
            bundle = entry["bundle"]
        require(bool(bundle) == bool(dist.get("attestations")), "npm 출처 증명 누락")
        return dict(integrity=dist["integrity"], signatures=dist["signatures"], bundle=bundle)
    file = Path(row["member"]).name
    entry, = [item for item in meta["urls"] if item["filename"] == file]
    require(entry["digests"]["sha256"] == h and entry["size"] == row["size"]
            and entry["packagetype"] == "bdist_wheel" and not entry["yanked"]
            and meta["info"]["version"] == v
            and re.sub("[-_.]+", "-", meta["info"]["name"]).lower() == name,
            "PyPI 파일·버전·배포 상태를 확인하세요.")
    return dict(file=file, digest=h, size=entry["size"], published=entry["upload_time_iso_8601"], bundle=proof)


def _download(url, optional=False):
    response = subprocess.run(["curl", "-q", "-sS", "--retry", "2", "--connect-timeout", "8",
                               "--max-time", "30", "--proto", "=https", "--max-filesize", "4194304",
                               "--write-out", "%{response_code}", url], capture_output=True, timeout=110)
    status = response.stdout[-3:]
    if not response.returncode and status == b"404" and optional:
        return None
    require(not response.returncode and status == b"200", f"공개 패키지 자료를 받을 수 없습니다. {url}")
    return response.stdout[:-3]


def fetch(media, target, *, number=53):
    """Deliberately separate explicit refresh from reproducible offline verification."""
    rows = packages(media, number=number)
    policy = json.loads(_checked(LOCK.resolve(), LOCK_PIN, 96 << 10))
    require(rows.keys() == policy.keys(), "목록과 설치 대상이 다릅니다.")
    keys = _download(KEYS_URL)
    require(digest(keys) == KEYS_SHA, "레지스트리 공개키 목록이 변경됐습니다. 별도 대조가 필요합니다.")

    def one(row):
        url, attestation = endpoints(row)
        meta = json.loads(_download(url))
        raw = None
        if row["kind"] == "wheel" or meta["dist"].get("attestations"):
            raw = _download(attestation, optional=row["kind"] == "wheel")
        doc = encode(snapshot(row, meta, json.loads(raw) if raw else None))
        require(digest(doc) == policy[row["sha256"]]["snapshot"], row["name"] + " 배포처 기록이 달라졌습니다.")
        return row["sha256"], doc

    with ThreadPoolExecutor(5) as workers:
        files = dict(workers.map(one, rows.values()))
    target.mkdir(mode=0o700)
    (target / "keys.json").write_bytes(keys)
    for h, data in files.items():
        (target / (h + ".json")).write_bytes(data)


def verify_registry(row, raw, keys):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    integrity = "sha512-" + b64encode(bytes.fromhex(row["sha512"])).decode()
    require(raw["integrity"] == integrity and raw["signatures"], "npm 파일 또는 서명 누락")
    message = f"{row['name']}@{row['version']}:{integrity}".encode()
    signing_keys = set()
    for sig in raw["signatures"]:
        key = keys.get(sig["keyid"])
        require(key is not None and key["keyid"] == sig["keyid"]
                and key["keyid"] in (CURRENT_KEY, HISTORICAL_KEY), "미확인 npm 키")
        require((key["keyid"] == CURRENT_KEY) == (key["expires"] is None), "npm 키 유효 기간 확인 필요")
        public = serialization.load_der_public_key(b64decode(key["key"], validate=True))
        require(isinstance(public, ec.EllipticCurvePublicKey) and isinstance(public.curve, ec.SECP256R1),
                "npm 키 형식을 확인하세요.")
        try:
            public.verify(b64decode(sig["sig"], validate=True), message, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            raise ValueError("npm 서명 불일치") from None
        signing_keys.add(sig["keyid"])
    require(len(signing_keys) == 1, "배포 당시의 npm 키가 다릅니다.")
    return "historical-key" if HISTORICAL_KEY in signing_keys else "registry-key"


def verify_slsa(verifier, bundle, row, expected):
    from sigstore.models import Bundle
    from sigstore.verify import policy
    identity = expected["signer"]
    mime, payload = verifier.verify_dsse(Bundle.from_json(json.dumps(bundle)),
                                        policy.Identity(identity=identity, issuer=OIDC))
    require(mime == "application/vnd.in-toto+json", "SLSA 본문 형식 오류")
    data = json.loads(payload)
    subject, = data["subject"]
    require(data["_type"] == "https://in-toto.io/Statement/v1" and data["predicateType"] == SLSA and
            subject["name"] == f"pkg:npm/{quote(row['name'])}@{row['version']}" and
            subject["digest"]["sha512"] == row["sha512"], "SLSA 대상 패키지 불일치")
    definition = data["predicate"]["buildDefinition"]
    wf = definition["externalParameters"]["workflow"]
    source, = definition["resolvedDependencies"]
    commit = source["digest"]["gitCommit"]
    require(wf == expected["workflow"] and source["uri"] == f"git+{wf['repository']}@{wf['ref']}"
            and commit == expected["commit"] and re.fullmatch("[0-9a-f]{40}", commit)
            and identity.startswith(wf["repository"] + "/.github/workflows/"),
            "SLSA 빌드 입력 불일치")
    return {"kind": "slsa", "source": wf["repository"], "workflow": wf["path"], "ref": wf["ref"],
            "commit": commit, "identity": identity}


def verify_publish(proof, row, expected):
    import pypi_attestations as pa
    record = pa.Provenance.model_validate_json(json.dumps(proof))
    group, = record.attestation_bundles
    require(group.publisher.model_dump(mode="json") == expected, "PyPI 게시 주체 불일치")
    entry, = group.attestations
    dist = pa.Distribution(name=Path(row["member"]).name, digest=row["sha256"])
    predicate, _ = entry.verify(group.publisher, dist, offline=True)
    require(predicate == "https://docs.pypi.org/attestations/publish/v1", "PyPI 증명 형식 오류")
    return {"kind": "pypi-publish", "identity": expected.get("repository") or expected.get("email"),
            "workflow": expected.get("workflow")}


def verify_one(row, raw, identity, verifier, keys):
    bundle = raw["bundle"]
    require(bundle is None or isinstance(bundle, dict) and bool(bundle), "배포처 증명 형식 오류")
    require((bundle is not None) == (identity is not None), "배포처 증명 유무 불일치")
    if row["kind"] == "npm":
        source = verify_registry(row, raw, keys)
        att = verify_slsa(verifier, bundle, row, identity) if bundle else None
        count = len(raw["signatures"])
    else:
        require((raw["file"], raw["digest"], raw["size"]) ==
                (Path(row["member"]).name, row["sha256"], row["size"]), "PyPI 기록 불일치")
        att = verify_publish(bundle, row, identity) if bundle else None
        source, count = "file-index", 0
    return {**row, "basis": source, "signatures": count, "attestation": att, "source_urls": endpoints(row)}


def audit(media, evidence, *, number=53):
    return audit_records(media, lambda name, pin, limit: _checked(evidence / name, pin, limit), number=number)


def audit_records(media, read_record, *, number=53):
    """Check pinned records from either the private cache or a validated kit."""
    from sigstore.verify import Verifier
    verifier = Verifier.production(offline=True)
    key_bytes = read_record("keys.json", KEYS_SHA, 4096)
    keys = {r["keyid"]: r for r in json.loads(key_bytes)["keys"]}
    rows = packages(media, number=number)
    policy = json.loads(_checked(LOCK.resolve(), LOCK_PIN, 96 << 10))
    require(policy.keys() == rows.keys(), "공급자 정책과 실제 패키지 구성이 다릅니다.")
    result, files = [], {"registry/keys.json": key_bytes}
    for h in sorted(rows):
        rule = policy[h]
        data = read_record(h + ".json", rule["snapshot"], 1 << 20)
        path = f"registry/{h}.json"
        result.append({**verify_one(rows[h], json.loads(data), rule["publisher"], verifier, keys),
                       "proof": path, "proof_sha256": digest(data)})
        files[path] = data
    return sorted(result, key=lambda r: r["member"]), files
