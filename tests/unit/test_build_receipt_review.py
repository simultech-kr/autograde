"""Receipt evidence must be scoped and must never imply an approved installation."""
from collections import Counter
import csv
from io import StringIO
import os
import re
from zipfile import ZipFile

import pytest

from scripts import build_receipt_review as review, receipt_scope as scope
from scripts import build_classroom_receiving as receiving
from scripts.institution_inventory import encode


def test_receiving_and_review_agree_on_the_unchanged_server_and_editions():
    spec = review.SPEC
    audience, _, size, pin = receiving.PACKAGES[spec.archive]
    assert audience == "institution"
    assert spec.pins == {spec.archive: (size, pin)}
    assert receiving.VERSIONS[audience] == spec.version == "R10.49.28"
    assert spec.kits == review.opening.semver.STANDALONE_KITS[spec.version]
    assert spec.kits.keys() == {"standard", "google"}
    report = dict(schema="autograde.opening-inventory.v1", release=spec.version, opening_sha256=pin)
    assert not review.handoff.matches_review_kit(dict(report, opening_sha256="0" * 64))
    assert review.handoff.matches_review_kit(report)


def test_replaced_component_must_verify_all_three_references():
    base = scope.semver.EMBEDDED + "/"
    row = dict(group="npm-nested", name="semver", version="7.3.2", origin=base + "package.json")
    web = {base + f: ["next", 0, v] for f, v in scope.semver.rebuild.UPDATED.items()}
    assert scope.classify(row, {}, web, {}) == "replaced"
    for path in web:
        with pytest.raises(ValueError, match="semver"):
            scope.classify(row, {}, {**web, path: ["next", 0, "old"]}, {})
    with pytest.raises(ValueError, match="semver"):
        scope.classify(dict(row, version="7.8.6"), {}, web, {})


@pytest.mark.parametrize("name", sorted(scope.TEST_ONLY))
def test_test_only_never_means_installed(name):
    row = dict(group="python", name=name, note="Python 3.12 · 설치 시험 전용", origin="")
    assert scope.classify(row, Counter(), {}, {}) == "test"
    with pytest.raises(ValueError):
        scope.classify(row, Counter({name: 1}), {}, {})
    with pytest.raises(ValueError):
        scope.classify(dict(row, note=""), Counter(), {}, {})


@pytest.mark.parametrize("owner", (*scope.inspection.OPTIONAL, "next"))
def test_optional_owners_still_require_an_entry(owner):
    item = dict(group="npm", name=owner, origin="node_modules/" + owner)
    assert scope.classify(item, {}, {}, {owner: 1}) == ("reference" if owner == "next" else "optional")
    with pytest.raises(ValueError):
        scope.classify(item, {}, {}, {})


def test_wrong_source_or_scope_does_not_become_a_reference():
    with pytest.raises(ValueError):
        scope.classify(dict(group="browser", name="x", origin="", evidence="a", notices=[]), {}, {}, {})
    with pytest.raises(ValueError):
        scope.classify(dict(group="npm-nested", name="x", origin="entry", evidence="a"),
                       {}, {"entry": ["next", 0, "b"]}, {})
    with pytest.raises(ValueError):
        scope.crosswalk(dict(transfers={}, components=[]), b"not a tool", {})


def test_scope_is_not_an_approval_workflow():
    rows = [dict(group="browser", name=str(i), version="", origin="origin", issues=["open"],
                 evidence=str(i), targets=["standard/macos-arm64"]) for i in range(36)]
    report = dict(release=scope.RELEASE, components=rows)
    index = dict(release=scope.RELEASE, kits=scope.SERVERS, signed=False, production_approved=False,
                 license_review_complete=False,
                 components=[dict(row, status="pending", review_required=True) for row in reversed(rows)])
    scope.review_index(report, index)
    for key in ("signed", "production_approved", "license_review_complete"):
        with pytest.raises(ValueError):
            scope.review_index(report, {**index, key: True})
    index["components"][1]["status"] = "approved"
    with pytest.raises(ValueError):
        scope.review_index(report, index)


def test_csv_preserves_source_identity_and_html_escapes_input():
    item = dict(group="npm-nested", name="@example", version="7.3.2", evidence="0" * 64, issues=[],
                targets=["google/macos-arm64"], note="</script><script>alert()</script>")
    report = dict(components=[item, dict(item, name="second")], release=scope.RELEASE, opening_sha256="1" * 64)
    before = encode(report)
    scopes = dict(usage={"component-0001": "replaced", "component-0002": "optional"},
                  replacement=dict(version="7.8.6"))
    rows = list(csv.reader(StringIO(scope.scope_csv(report, scopes).decode("utf-8-sig"))))
    assert rows[1][2:6] == ["'@example", "7.3.2", "7.8.6", "교체 적용"]
    assert rows[2][4:6] == ["", "선택 제외"]
    page = review.render(report, scopes).decode()
    assert "<script>alert()" not in page and "@COMMON@" not in page
    assert len(re.findall(r"sha256-[A-Za-z0-9+/]{43}=", page)) == 2
    assert "review.html" in page and 'id="use"' in page
    assert encode(report) == before


@pytest.mark.skipif(os.name != "posix", reason="Offline release desk uses POSIX file checks")
def test_untrusted_archives_rejected_before_reading_contents(tmp_path):
    file = tmp_path.resolve() / review.SPEC.archive
    file.write_bytes(b"bogus")
    with pytest.raises(ValueError, match="운영 ZIP"):
        review.read_kit(file)
    for party in review.PARTS:
        with pytest.raises(ValueError, match="부록 ZIP"):
            review.supplement(file, party, {})


@pytest.mark.skipif(os.name != "posix", reason="Offline release desk uses POSIX file checks")
def test_publish_never_overwrites_or_accepts_changed_archive(tmp_path):
    folder = tmp_path.resolve() / "review"
    files = {"START.html": b"offline", "web/item.txt": b"notice"}
    result = review.publish(folder, files)
    assert result["signed"] is result["production_approved"] is result["license_review_complete"] is False
    assert result == review.publish(folder, files, check=True)
    path = folder.with_suffix(".zip")
    with ZipFile(path) as package:
        assert {n: package.read(n) for n in package.namelist()} == files
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="검토 ZIP"):
        review.publish(folder, files, check=True)
    with pytest.raises(review.offline.Stop):
        review.publish(folder, files)
    assert path.read_bytes() == b"changed"
