"""Offline browser fixtures. Only the Mac documents are actual installation observations."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from scripts.installation_review.report import encode
from scripts.installed_pack import sources
from scripts.qa_files import _read

MAC_RECORD = "502d3056fd065b1fa68293203d8db63ec24d9d132a34eef6edcf4d9df59d2a2c"
OPTIONAL = {("@emnapi", "runtime"), ("@img", "sharp-wasm32")}


def _mac(media, root):
    import check_installed_pack_mac as trial

    record = _read(ROOT / "docs/testing/assets/grade194/mac.json", 8192)
    assert sha256(record).hexdigest() == MAC_RECORD
    evidence = json.loads(record)
    command = trial.kit.COMMAND
    body = _read(media / trial.kit.FOLDER / command, 1 << 20)
    assert sha256(body).hexdigest() == evidence["cli_sha256"]
    trial.put(root / command, body)

    env = trial.environment(root)
    payload = trial.live.sources(media)
    del payload["web/README.md"]
    manifests = {}
    for edition in trial.EDITIONS:
        room = root / edition
        room.mkdir(mode=0o700)
        manifests[edition] = trial.source(media, room, edition, payload)
    # Both archives have identical web inputs. Move the verified tree between
    # editions instead of building twice or reading an existing installation.
    trial.live.prepare(root, payload, env)
    origin = root / "web"
    results = {}
    for edition, manifest in manifests.items():
        observed = evidence["editions"][edition]
        room = root / edition
        bundle = trial.offline(media, root, edition)
        assert bundle == observed["offline_sha256"]
        trial.install_python(room, env)
        for name in ("node_modules", ".next"):
            (origin / name).rename(room / "source/web" / name)
        origin = room / "source/web"
        trial.metadata(room, manifest)
        _, raw = trial.run(root / command, room, env, cdx=True)
        digest = sha256(raw).hexdigest()
        assert digest == observed["cdx_sha256"] == evidence["cyclonedx"]["document_sha256"][edition + ".cdx.json"], (
            edition, digest)
        results[edition + "-" + trial.TARGET] = raw
    return results


def _synthetic(document, mac_bytes):
    # Source pins omit the installer tool. Model the same pip as on the Mac,
    # retaining its reserved component number and the two absent npm paths.
    observed = json.loads(mac_bytes)["components"]
    pip, = (item for item in observed if item.get("purl", "").startswith("pkg:pypi/pip@"))
    result = replay(document, pip)
    assert len(json.loads(result)["components"]) == len(observed)
    return result


def replay(document, pip):
    parts = [item for item in document["components"] if (item.get("group"), item["name"]) not in OPTIONAL]
    assert len(parts) + 2 == len(document["components"])
    parts.append(pip)
    parts.sort(key=lambda item: int(item["bom-ref"].removeprefix("component-")))
    assert len(parts) == len({item["bom-ref"] for item in parts})
    return encode(dict(document, components=parts))


def obtain(media: Path) -> dict[str, bytes]:
    """Use Python 3.12 -IB on Apple Silicon. Return two real and four synthetic fixtures."""
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        raise RuntimeError("Use a regular Apple Silicon user and Python 3.12 -IB.")
    from scripts.portal_components.installed_reference import reference

    inventory = sources.inventory(media)
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-disclosure-") as tmp:
        root = Path(tmp).resolve(strict=True)
        results = _mac(media, root)
    assert not root.exists()
    for edition in ("standard", "google"):
        for arch in ("arm64", "amd64"):
            key = f"{edition}-ubuntu-{arch}"
            results[key] = _synthetic(reference(media, inventory, key), results[edition + "-macos-arm64"])
    assert results.keys() == inventory["profiles"].keys()
    return results
