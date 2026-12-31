"""Observe the actual Ubuntu ARM64 installation twice during one offline classroom trial."""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import observe_packages as probe
from check_field_trial import _private_module
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require, _cli_path

ERROR = "Ubuntu 설치 직후와 수업 종료 후 패키지 점검 결과를 확인하세요."
SIGNED = HERE.parents[2] / "docs/testing/assets/grade199/signed.json"
DIGEST = "9d396bdae6bc3af52d32b2a62834ef717951ebd510ad973c1bdf57dad34983dd"


def validate_observation(obs, edition, target, installer):
    raw = _read(SIGNED, 32 << 10)
    _require(sha256(raw).hexdigest() == DIGEST and type(obs) is dict, ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)["profiles"][edition + "-" + target]
    _require(set(obs) == set("edition target release checker_sha256 checked_at summary_sha256 cdx_sha256 "
                             "input_bom_sha256 installer_sha256 python_dependencies npm_present fallback_present "
                             "pip entries_unchanged missing_direct_notice production_approved".split()), ERROR)
    _require((obs["edition"], obs["target"], obs["release"]) == (edition, target, probe.VERSION)
             and obs["checker_sha256"] == probe.PIN and obs["production_approved"] is False
             and obs["input_bom_sha256"] == row["downloads"]["bom"] and obs["installer_sha256"] == installer
             and all(re.fullmatch("[0-9a-f]{64}", obs[k]) for k in ("summary_sha256", "cdx_sha256"))
             and type(obs["entries_unchanged"]) is int and obs["entries_unchanged"] > 1000, ERROR)
    dt = datetime.strptime(obs["checked_at"], "%Y-%m-%dT%H:%M:%SZ")
    fallback = obs["fallback_present"]
    pip = obs["pip"]
    _require(obs["python_dependencies"] == {"standard": 12, "google": 20}[edition]
             and fallback == sorted(set(fallback) & probe.FALLBACKS) and obs["npm_present"] == 66 + len(fallback)
             and len(obs["missing_direct_notice"]) == 5 and "client-only" in obs["missing_direct_notice"]
             and pip["name"] == "pip" and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", pip["version"])
             and pip["purl"] == "pkg:pypi/pip@" + pip["version"], ERROR)
    return dt


def instrument(data):
    """Only modify this disposable guest's script. Keep the previous lesson and all its checks."""
    source = data.decode()
    for anchor, addition in (
        ('    empty = WORK / "empty"', '    observe = runpy.run_path(str(HOME / "observe_packages.py"))["observe"]\n'),
        ('            self.log["offline"]', '            self.first = observe(self.root, HOME / "Installed-Pack.pyz", edition, "ubuntu-arm64")\n'
                                          '            print("AG-INVENTORY installed", flush=True)\n'),
        ('        assert all(digest(p) == pin for p, pin in expected.items())',
         '        last = observe(app.root, HOME / "Installed-Pack.pyz", edition, "ubuntu-arm64")\n'
         '        assert app.first["cdx_sha256"] == last["cdx_sha256"]\n'
         '        log["package_checks"] = {"installed": app.first, "stopped": last}\n'
         '        print("AG-INVENTORY stopped", flush=True)\n'),
    ):
        _require(source.count(anchor) == 1, ERROR)
        source = source.replace(anchor, addition + anchor)
    compile(source, "portal_kit_guest.py", "exec")
    return source.encode()


def arm64(media=None):
    previous = _private_module("check_portal_kit_ubuntu")
    payload, pins, validate = previous.payload, previous.pins, previous.validate
    helper = _read(HERE / "observe_packages.py", 16 << 10)
    compile(helper, "observe_packages.py", "exec")
    if media is not None:
        tool = _read(media / ("Autograde-Installed-Pack-" + probe.VERSION) / probe.TOOL, 256 << 10)
        _require(sha256(tool).hexdigest() == probe.PIN, ERROR)

    def package_payload(edition):
        parts = payload(edition)
        parts["portal_kit_guest.py"] = instrument(parts["portal_kit_guest.py"])
        parts["observe_packages.py"] = helper
        if media is not None:
            parts[probe.TOOL] = tool
        return parts

    def check(data, edition, retry=False):
        original = dict(data)
        pair = original.pop("package_checks", None)
        validate(original, edition, retry)
        _require(type(pair) is dict and set(pair) == {"installed", "stopped"}, ERROR)
        first, last = pair["installed"], pair["stopped"]
        args = edition, previous.TARGET, previous.profile(edition)["installer_sha256"]
        _require(validate_observation(first, *args) <= validate_observation(last, *args), ERROR)
        _require(all(first[k] == last[k] for k in first.keys() - {"checked_at", "summary_sha256", "entries_unchanged"}), ERROR)

    previous.payload = package_payload
    previous.pins = lambda edition: {**pins(edition), probe.TOOL: probe.PIN}
    previous.validate = check
    host = previous.arm64(saved=media is None)
    summary = host.summary
    host.summary = lambda results, base_size: dict(summary(results, base_size), method="offline-installed-packages")
    return host


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--output", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    if args.media is None and not args.verify:
        parser.error("A new rehearsal requires --media.")
    host = arm64(args.media)
    if args.verify:
        # The private pair also retains the empty preparation directory and input receipt.
        result = host.verify(args.media, args.output, private=os.path.lexists(args.output / "blank.json"))
    else:
        result = host.run(args.media, args.output, node=args.node, resume=args.resume)
    print(json.dumps(dict(result, media_checked=args.media is not None), sort_keys=True))


if __name__ == "__main__":
    main()
