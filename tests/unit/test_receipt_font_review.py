"""Keep the reference comparison narrow, offline and distinct from approval."""

from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import receipt_font_review as review
finally:
    sys.path.pop(0)


def test_fixed_sources_have_exact_revisions():
    pins = review.pins()
    assert len(pins) == 15
    for name, (url, pin) in pins.items():
        assert re.fullmatch("[a-f0-9]{64}", pin)
        if name == "fontkit.tgz":
            assert url == "https://registry.npmjs.org/fontkit/-/fontkit-2.0.2.tgz"
        else:
            assert re.fullmatch(r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/[a-f0-9]{40}/.+", url)
    assert pins["arabic.license"][0] != pins["indic.license"][0]
    assert pins["arabic.license"][1] == pins["indic.license"][1]


def test_wrong_input_keeps_destination_absent(monkeypatch, tmp_path):
    target = tmp_path.resolve() / "inputs"
    monkeypatch.setattr(review.kit, "_fetch", lambda url: b"unexpected source")
    with pytest.raises(ValueError, match="고정한 원본"):
        review.fetch(target)
    assert not target.exists()


def test_existing_directory_skips_all_fetches(monkeypatch, tmp_path):
    monkeypatch.setattr(review.kit, "_fetch", lambda url: pytest.fail("not a new folder"))
    with pytest.raises(ValueError, match="새 원본"):
        review.fetch(tmp_path.resolve())


def test_changed_receipt_fails_before_inspecting_third_party_inputs(tmp_path):
    archive = tmp_path.resolve() / "replacement.zip"
    archive.write_bytes(b"other release")
    with pytest.raises(ValueError, match="검토 원본"):
        review.collect(archive, tmp_path / "absent", tmp_path / "missing")


def test_fallback_retains_its_known_difference():
    points = list(range(0xE50, 0xE61))
    def switches(points, fmt):
        return "".join("case " + fmt.format(x) + ":" for x in points)
    former = switches([0xE4D, *points], "0x{:04x}u")
    current = switches([0xE3D, *points], "0x{:04X}")
    shipped = switches([0xE3D, *points], "{}")
    report = review._fallback(former, current, shipped)
    assert (report["equal"], report["compared"]) == (17, 18)
    assert report["candidate"] != report["fontkit_and_bundle"]
    for bad in (current, switches([0xE45, *points], "0x{:04x}")):
        with pytest.raises(ValueError):
            review._fallback(bad, current, shipped)
    with pytest.raises(ValueError):
        review._fallback(former, current, switches([0xE4D, *points], "{}"))


def test_table_compares_actions_and_order():
    reference = "arabic_state_table[][" + "{NONE,FINA,1}" * 42 + "};"
    source = "const STATE_TABLE = [" + "[NONE,FINA,1]," * 42 + "];"
    bundle = 'const a=null;const b="fina";' + "[a,b,1]," * 42
    assert review._arabic(reference, source, bundle)["equal"] == 42
    with pytest.raises(ValueError):
        review._arabic(reference, source, bundle.replace("a,b", "b,a", 1))


def test_indic_order_must_match_both_files():
    tags = ["abc" + chr(ord("a") + i) for i in range(21)]
    reference = "indic_features[] =" + "".join("HB_TAG(" + ",".join(map(repr, tag)) + ")" for tag in tags) + "};"
    actual = repr(tags)
    assert review._indic(reference, actual, actual)["equal"] == len(tags)
    with pytest.raises(ValueError):
        review._indic(reference, actual, repr(list(reversed(tags))))


def test_decoder_ignores_formatting_but_not_changed_operation():
    source = "bytes[p++] = encoded1;bytes[p++]=encoded2;bytes[p++]=encoded3;"
    bundle = "let r=new Uint8Array(t);let a=0;for(let t=0,n=e.length;t<n;++t){f();r[a++]=n;r[a++]=s;r[a++]=i}"
    assert review._base64(source, source.replace("encoded1", "(encoded1)"), bundle)["equal"] == 3
    with pytest.raises(ValueError):
        review._base64(source, source, bundle.replace("=i}", "=o}"))
