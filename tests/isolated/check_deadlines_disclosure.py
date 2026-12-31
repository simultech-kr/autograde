"""Exercise the six actual deadline disclosure HTML files in offline Chrome. All uploaded BOMs are synthetic."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

from scripts.deadlines_school import distribution
from scripts.qa_files import _cli_path, _read

review = distribution.disclosure
PIP_SAMPLE = "b225506418f25d5b8b943d7f85829eb26c2bda39d28949fe4fb477dd7a025306"


def check(media):
    from check_disclosure_page import check as browser
    from disclosure_installed import replay

    # Only the sample pip component is reused. There is no claim of an actual installation here.
    raw = _read(ROOT / "docs/testing/assets/grade199/fixtures.json", 32 << 10)
    assert sha256(raw).hexdigest() == PIP_SAMPLE
    pip = json.loads(raw)["pip"]
    data = review.inputs(media)
    pages, cases, libs = {}, {}, {}
    for key in data["inv"]["profiles"]:
        edition, target = key.split("-", 1)
        selected = review.files(media, data, edition, target)
        reference = review.installed_reference.reference(media, data["inv"], key)
        pages[key] = review.render(selected, reference)
        cases[key] = dict(downloads=selected, installed=replay(reference, pip[edition]))
        doc = json.loads(selected["details"])
        info = doc["vips"]
        assert doc["release"] == review.VERSION == distribution.VERSION
        assert info["sha256"] in {r["pin"] for r in doc["missing_direct_notice"]}
        assert not doc["document_signed"] and all(not doc[k] for k in review.history.base.FLAGS)
        assert libs.setdefault(target, info) == info
    assert len(libs) == 3 and len({p["native_sha256"] for p in libs.values()}) == 3
    assert len(pages) == len(set(pages.values())) == 6
    assert distribution.review_pages(media) == {k: distribution.receipt.item(v) for k, v in pages.items()}
    result = browser(pages, cases)
    assert result["passed"] and result["temporary_removed"] and result["client_storage_empty"]
    assert result["profiles"] == 6 and result["downloads"] == 18 and result["external_requests"] == 0
    assert result["layouts"] == 912 and result["rejections"] == result["recoveries"] == 96
    assert result["stale_reads"] == 12
    return dict(result, release=review.VERSION, synthetic_installed_reports=6, installations=0, signed=False,
                orders_created=0, redistribution_approved=False)


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        sys.exit("Use Python 3.12 -IB.")
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    os.umask(0o077)
    print(json.dumps(check(parser.parse_args().media), sort_keys=True, indent=2))
