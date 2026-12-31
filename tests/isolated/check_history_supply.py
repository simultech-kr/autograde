"""Compare recorded offline supply results and optionally re-read both current installers."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from tarfile import TarError
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_history_release as handoff
from scripts import history_match as app
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _require

PINS = {
    "supplier": "919c15a0031b7c073bc7d2addcf9b69a8ea39199d1b0726c11e6971ef5606cc2",
    "components": "9ed3b182dba2bc44fd7f79599a6d1ff632193bb9c04f3b46d0d1001c56d12b49",
    "notices": app.REVIEW,
    "match": "1c2ba8dca6c8dab0d6b5507f4759cbe23c846dfb14314ccbce8043fd6ad23cb2",
    "schema": "40f808d0a6e8da066971b64616b298f55253fedb173bf8aca640c6076e61533b",
    "browser": "dd284c5f00d7ef2aa361157fc7233625d770753225cc3e3ce3d5cc0361047e07",
}
ERROR = "전달 목록과 구성 명세, 고지, Chrome 및 형식 검사 기록을 확인하세요."


def _records():
    return {key: json.loads(handoff._pinned(app.EVIDENCE / (key + ".json"), pin), object_pairs_hook=_unique)
            for key, pin in PINS.items()}


def check(media=None, *, current=False):
    data = _records()
    base = handoff.check(media, current=current)
    catalog, components, notices = data["supplier"], data["components"], data["notices"]
    match, schema, browser = data["match"], data["schema"], data["browser"]
    same = handoff._same
    same(base, passed=True, release=app.VERSION, production_approved=False)
    same(catalog, release=app.VERSION, index_sha256=app.INDEX, desk_zip_sha256=base["desk_sha256"],
         orders_created=0, seat_binaries_checked=False, media_verified=True, production_approved=False)
    same(browser["supplier"], desk_zip_sha256=base["desk_sha256"], review_pages_opened=3)
    for edition in app.match.EDITION:
        _require(catalog["packages"][app.match.intake.server(edition)] ==
                 app.supplier.release.INSTALLERS[edition, 2], ERROR)
    for result in (components, notices, match):
        same(result, release=app.VERSION, verified=True, **app.match.FLAGS)
    same(notices, sha256=app.NOTICE, reviewed_inputs_sha256=components["sums_sha256"])
    same(match, notice_receipt_sha256=app.REVIEW, inventory_sha256=app.INVENTORY,
         delivery_signature_checked=False)
    keys = {ed + "-" + target for ed in app.match.EDITION for target in app.match.TARGETS}
    _require(components["profiles"].keys() == notices["profiles"].keys() == match["records"].keys() == keys, ERROR)
    documents = {}
    for key, row in components["profiles"].items():
        same(notices["profiles"][key], bom_sha256=row["bom_sha256"])
        documents[key + ".cdx.json"] = row["bom_sha256"]
    _require(len(set(documents.values())) == len(set(match["records"].values())) == len(keys) == 6, ERROR)
    same(schema, ok=True, specVersion="1.6", document_count=6, document_sha256=documents)
    same(browser, release=app.VERSION, offline=True, external_requests=0, production_approved=False,
         passed=True, temporary_removed=True, profiles=6, request_sent=False, layouts=228)
    same(browser["match"], file_sha256=match["sha256"], profiles=match["records"], mismatches=18, passed=True)
    same(browser["notices"], sha256=app.NOTICE, original_texts=notices["unique_texts"], passed=True)
    same(browser["components"], notice_texts_verified=components["unique_texts"], passed=True)
    if media is not None:
        # prepare() replays the supplier, original archive and notice checks. No exports or new orders.
        actual = app.prepare(media)
        _require(app.match.encode(app.match.verify_page(media, actual)) == app.match.encode(match), ERROR)
    return dict(release=app.VERSION, passed=True, current_checked=current, media_checked=media is not None,
                profiles=sorted(keys), browser_replayed=False, recorded_layouts=browser["layouts"],
                recorded_mismatches=browser["match"]["mismatches"], without_supplement=notices["without_supplement"],
                live_installations=0, orders_created=0, request_sent=False, delivery_signature_checked=False,
                seat_binaries_checked=False, **app.match.FLAGS)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path)
    cli.add_argument("--current", action="store_true")
    args = cli.parse_args()
    try:
        print(json.dumps(check(args.media, current=args.current), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, IndexError, KeyError, RuntimeError, BadZipFile, TarError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
