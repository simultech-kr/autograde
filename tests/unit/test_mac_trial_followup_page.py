"""The 10.41.14 supplement has its own downloads, counts and proof routing."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_followup_page as page, mac_trial_notices as notices
finally:
    sys.path.pop(0)


def test_supplement_preserves_payload_and_hashes_the_final_reader():
    report = {"release": "10.41.14", "components": [], "supplement": {"receipt_sha256": "a" * 64}}
    texts = {"a": "</script><img src=x> & @@style@@"}
    bom = notices.inventory.create(report, notices.encode(report))
    original = notices.render(report, texts, bom)
    html = notices.render(report, texts, bom, template=page.template(17, 51, 56)).decode()
    assert notices.render(report, texts, bom) == original
    assert "구성 명세 보완본" in html and "구성 명세 보완본".encode() not in original
    assert html.count("</script>") == 2 and "<img" not in html and "unsafe-inline" not in html
    data = json.loads(html.split('id="data">')[1].split("</script>")[0])
    assert data == dict(index=report, texts=texts, sbom=bom, labels=notices.LABELS)
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    assert "default-src 'none'" in html and "innerHTML" not in html
    for filename in (page.CATALOG, page.SBOM, page.REVIEW):
        assert f"'{filename}'" in html and filename.encode() not in original
    assert "17건" in html and "51건" in html and "56건" in html
    for key in ("rebuilt", "unknown", "notice"):
        assert f'id="jump-{key}" value="{key}" aria-controls="list detail"' in html
    assert len(re.findall(r'\bid="runtimeWarning"', html)) == 1


@pytest.mark.parametrize("installed", [False, True])
def test_new_results_do_not_include_previously_reproduced_modules(installed):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed to exercise the offline review filters")
    html = page.template(2, 1, 3, installed=installed)
    filters = html[html.index("const basisLabels="):html.index("for(const [key,label] of Object.entries(basisOptions))")]
    detail = html[html.index("function showVersion("):html.index("function showEvidence(")]
    setup = """
const assert=require('node:assert/strict'), elements={}, $=id=>elements[id]??={};
const document={querySelectorAll:()=>[]};
const proof=(name,token)=>({notices:['license'],version_proof:{kind:'reproduced',directory:name,
  input_name:name,input_version:'2.1.1',runtime:'2.1.0',receipt_sha256:token}});
const old=proof('unistore','old'), fresh=proof('punycode','new'), copy=proof('@vercel/og/satori','new');
old.evidence={scope:'declaration'};
const rows=[old,fresh,copy,{notices:[]}];
const moduleRecord={spec:'source',files:{'LICENSE':'pin'}};
const index={
  web_evidence:{references:[],reproduction:{plugin:{url:'earlier-plugin'},modules:{unistore:moduleRecord}}},
  supplement:{receipt_sha256:'new',reproduction:{plugin:{url:'new-plugin'},
    modules:{punycode:moduleRecord,'@vercel/og/satori':moduleRecord}}}
};
"""
    if installed:
        setup += "index.web_evidence.graph=index.supplement; delete index.supplement;\n"
    checks = """
assert.deepEqual(rows.filter(r=>hasBasis(r,'rebuilt')),[fresh,copy]);
assert.deepEqual(rows.filter(r=>hasBasis(r,'notice')),[old,rows[3]]);
assert.equal(hasBasis({version_proof:{kind:'reference',receipt_sha256:'new'}},'rebuilt'),false);
showVersion(fresh);
assert.match($('traceText').textContent,/new-plugin/);
assert.equal($('runtimeWarning').hidden,false);
assert.match($('runtimeWarning').textContent,/2[.]1[.]1.*2[.]1[.]0/);
showVersion(old);
assert.match($('traceText').textContent,/earlier-plugin/);
assert.equal($('runtimeWarning').hidden,true);
showVersion(copy);
assert.doesNotMatch($('traceText').textContent,/plugin/);
assert.match($('traceText').textContent,/LICENSE/);
"""
    subprocess.run([node, "-e", setup + filters + detail + checks], check=True, timeout=10)


@pytest.mark.parametrize("counts", [(-1, 0, 0), (1, False, 1), (1, 2, "<script>")])
def test_summary_accepts_only_counts(counts):
    with pytest.raises(ValueError):
        page.template(*counts)


def test_incompatible_reader_stops_instead_of_producing_a_partial_supplement(monkeypatch):
    changed = Mock()
    changed.read_text.return_value = notices.TEMPLATE.read_text().replace("function hasBasis", "function moved")
    monkeypatch.setattr(notices, "TEMPLATE", changed)
    with pytest.raises(ValueError, match="고지 화면 양식"):
        page.template(1, 67, 72)
