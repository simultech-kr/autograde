"""Create or validate the offline maintenance receipt check. Never open an installed school."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_service_kit as kit
from scripts.build_web_maintenance import replace_once
from scripts.grading_check import snapshot
from scripts.institution_receiving.receive import _write
from scripts.operations_check import profile
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Service-Review-" + kit.update.LABEL + ".html"
ERROR = "전환 점검표, 설치판별 유지보수 묶음과 보관 기록을 확인하세요."


def page(media):
    options = {}
    for edition in kit.EDITIONS:
        output = media / (kit.name(edition) + ".zip")
        proof = kit.build(media, edition, output, verify=True)
        saved = ROOT / f"docs/testing/assets/grade226/service-{edition}.json"
        _require(_read(saved, 4096) == (json.dumps(proof, sort_keys=True) + "\n").encode(), ERROR)
        options[edition] = {name: proof[name] for name in ("filename", "sha256", "bytes")}
    config = dict(kits=options, pair=[kit.release.COMMITS[i][:12] for i in (1, 2)],
                  counts=snapshot._COUNTS, events=(*profile.BASE_PHASES, *profile.PHASES, "ambiguous", "unknown"))
    def text(ext):
        return _read(ROOT / ("scripts/service_review." + ext), 64 << 10).decode()
    data = text("html")
    js = replace_once(text("js"), "@SETTINGS@", json.dumps(config, sort_keys=True))
    for label, body in (("JS", js), ("CSS", text("css"))):
        pin = b64encode(sha256(body.encode()).digest()).decode()
        data = replace_once(data, "@" + label + "_HASH@", pin)
        data = replace_once(data, "@" + label + "@", body)
    return data.encode()


def build(media, *, check=False):
    path = media / NAME
    data = page(media)
    if not check:
        _require(not os.path.lexists(path), ERROR)
        _write(path, data)
    _require(_read(path, 128 << 10) == data, ERROR)
    return dict(verified=True, production_approved=False, sha256=sha256(data).hexdigest(), file=NAME)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.media, check=args.check), sort_keys=True))
    except (OSError, ValueError, RuntimeError):
        parser.error(ERROR)
