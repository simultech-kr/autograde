"""Reproduce the two Ubuntu Installed-Pack outputs without opening a guest or installing packages."""
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from scripts import history_components as history
from scripts.installation_review import report, web
from scripts.installed_pack import cli
from scripts.portal_components import installed_reference as expected
from scripts.qa_files import _read, _require

CHECKER = "18c6cb2684bdcb311b3834559c2c38cc5f3cea5c7314b524012b3486de14af74"
ERROR = "Ubuntu 설치 패키지 기록의 판, 기종, 원본과 관찰값을 확인하세요."


def _locked(media, profile):
    # The 98 lock paths, including packages for other CPUs, appear in the
    # summary. Only installed files appear in the CycloneDX document.
    edition = profile["edition"]
    portal = history.source.intake
    raw = _read(media / portal.PORTAL / portal.server(edition), 16 << 20)
    _require(sha256(raw).hexdigest() == profile["installer_sha256"] == history.release.INSTALLERS[edition, 2], ERROR)
    files = history.ref.verified_server(BytesIO(raw), edition, history.release.ARCHIVES[edition])
    lock = files[history.ref.LOCK]
    _require(sha256(lock).hexdigest() == profile["lock_sha256"], ERROR)
    return web._expected(lock, files["source/web/package.json"])


def _pip(component, number):
    # Keep only the installer metadata supported by the CLI. Neither the
    # supplier lock nor the previous Mac test determines Ubuntu's pip version.
    version = component["version"]
    props = {item["name"]: item["value"] for item in component["properties"]}
    license_name = props.get("autograde:declared-license", "")
    _require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version) and len(version) <= 64
             and license_name in ("", "MIT", "MIT-0", "PSFL", "BSD-2-Clause", "BSD-3-Clause",
                                  "Apache-2.0", "Apache-2.0 OR BSD-3-Clause"), ERROR)
    row = dict(name="pip", ecosystem="python", version=version, status="tool", first_party=False,
               path=f"lib/python3.12/site-packages/pip-{version}.dist-info", license=license_name,
               manifest_sha256=props["autograde:manifest-sha256"])
    _require(report._component(row, number) == component, ERROR)
    return row


def _summary(inv, profile, obs, npm):
    py = {inv["wheel"]["name"]: inv["wheel"]["version"]}
    spec = dict(edition=profile["edition"], target=profile["target"], python={}, npm={})
    absent = set(expected.FALLBACK) - set(obs["fallback_present"])
    for pin in profile["dependencies"]:
        package = inv["packages"][pin]
        name, version = package["name"], package["version"]
        source = (pin, any(n["kind"] == "direct" for n in package["notices"]))
        if package["ecosystem"] == "npm":
            path = package["path"]
            row = npm[path]
            _require((row["name"], row["version"]) == (name, version), ERROR)
            spec["npm"][path] = source
            if name not in absent:
                row["status"] = "present"
        else:
            py[name] = version
            spec["python"][name] = source

    # The installer reserves pip's Python position in both documents. An
    # absent optional dependency likewise retains its original lock position.
    names = sorted([*py, "pip"])
    pip = _pip(obs["pip"], names.index("pip") + 1)
    rows = [pip if name == "pip" else dict(ecosystem="python", name=name, version=py[name], status="present")
            for name in names]
    rows.extend(dict(item, ecosystem="npm") for item in npm.values())
    result = cli.summary(rows, spec, history.VERSION)
    result["checked_at"] = obs["checked_at"]
    gaps = sorted(r["name"] for r in result["components"] if r["direct_notice"] is False and r["status"] == "present")
    _require(result["code"] == "ok" and len(rows) == profile["python"] + 100
             and sum(item["status"] == "present" for item in npm.values()) == obs["npm_present"]
             and gaps == obs["missing_direct_notice"] and len(gaps) == 5, ERROR)
    return (json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _installed(reference, obs):
    absent = set(expected.FALLBACK) - set(obs["fallback_present"])
    components = [item for item in reference["components"]
                  if item.get("group", "") + "/" + item["name"] not in absent]
    components.append(obs["pip"])
    components.sort(key=lambda item: int(item["bom-ref"].removeprefix("component-")))
    _require(len(components) == len({row["bom-ref"] for row in components})
             == obs["python_dependencies"] + obs["npm_present"] + 1, ERROR)
    return report.encode(dict(reference, components=components))


def replay(media: Path, inv: dict, key: str, obs: dict) -> dict[str, bytes]:
    """Return exact CLI bytes only if both digests match the supplied guest observation."""
    _require(sha256(history.base.encode(inv)).hexdigest() == history.INVENTORY
             and key in inv["profiles"], ERROR)
    profile = inv["profiles"][key]
    fallback = obs["fallback_present"]
    _require(profile["target"] in ("ubuntu-arm64", "ubuntu-amd64")
             and obs["edition"] == profile["edition"] and obs["target"] == profile["target"]
             and obs["release"] == history.VERSION and obs["checker_sha256"] == CHECKER
             and obs["input_bom_sha256"] == profile["bom_sha256"]
             and obs["installer_sha256"] == profile["installer_sha256"]
             and obs["production_approved"] is False and type(obs["entries_unchanged"]) is int
             and obs["entries_unchanged"] > 1000 and obs["python_dependencies"] == profile["python"]
             and fallback == sorted(set(fallback)) and set(fallback) <= set(expected.FALLBACK)
             and obs["npm_present"] == 66 + len(fallback), ERROR)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    _require(datetime.strptime(obs["checked_at"], fmt).strftime(fmt) == obs["checked_at"], ERROR)
    summary = _summary(inv, profile, obs, _locked(media, profile))
    _require(sha256(summary).hexdigest() == obs["summary_sha256"], "Ubuntu 설치 점검 결과의 지문이 다릅니다.")
    installed = _installed(expected.reference(media, inv, key), obs)
    _require(sha256(installed).hexdigest() == obs["cdx_sha256"], "Ubuntu 설치 명세의 지문이 다릅니다.")
    return dict(summary=summary, installed=installed)
