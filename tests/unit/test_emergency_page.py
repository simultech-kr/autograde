"""Keep the offline emergency checklist in sync with actual recovery reports, without a browser."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu recovery tool needs POSIX", allow_module_level=True)

from scripts.portal_installer import emergency


TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/portal_installer/ubuntu_emergency.html"


@pytest.fixture(scope="module")
def template():
    return TEMPLATE.read_text(encoding="utf-8")


def test_local_only_checklist(template):
    assert sorted(re.findall(r"@@(\w+)@@", template)) == ["RELEASE", "SCRIPT", "STYLE"]
    assert "default-src 'none'; base-uri 'none'; form-action 'none'" in template
    for tag in ("style", "script"):
        assert template.count(f"<{tag}>") == 1
        assert f"{tag}-src 'sha256-@@{tag.upper()}@@'" in template
    for target in re.findall('href="([^"]+)"', template):
        assert target.startswith("#") and template.count(f'id="{target[1:]}"') == 1
    assert not re.search(r'<[a-zA-Z]+[^>]*\s(?:src|action)=', template)
    for name in ("localStorage", "sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest", "fetch(",
                 "document.cookie", "innerHTML", "eval(", "clipboard.", "location.search"):
        assert name not in template


def records(edition, cpu, stamp="2026-12-30T00:01:02.153092+00:00"):
    snapshot = dict(snapshot_id="20261229T235801Z-123456789abc", created_at=stamp)
    origin = "a" * 64
    source = dict(transfer=dict(installation=dict(edition=edition, cpu=cpu), archive="0" * 64, origin=origin,
                               counts=dict(receipts=27, results=26, published=22)))
    previous = "c" * 64
    values = []
    for phase, name in emergency.FILES.items():
        machine = origin if phase == "reserve" else "b" * 64
        doc = emergency.record(phase, source, snapshot, "c"*64, "d"*64, machine, previous)
        raw = emergency.reports.encode(doc)
        previous = sha256(raw).hexdigest()
        values.append(dict(doc=doc, raw=raw.decode(), pin=previous, name=name))
    return values


def run_js(template, trial, script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is needed for the offline JavaScript contract")
    body = template.split("<script>")[1].split("phases.forEach(makeRecord);")[0]
    code = body + "\nconst assert=require('node:assert/strict');\n"
    code += "const trial=" + json.dumps(trial) + ";\n"
    code += "const release=" + json.dumps(emergency.RELEASE) + ";\n"
    result = subprocess.run([node, "--input-type=commonjs", "-"], input=code + script,
                            text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr[-1024:]


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
def test_distinct_hosts_and_hash_chain(template, edition, cpu):
    run_js(template, records(edition, cpu), """
const document={getElementById:id=>{assert.equal(id,'release'); return {textContent:release}}};
for(const [i,entry] of trial.entries()){
  const {doc,pin,raw,name}=entry;
  assert.equal(filenames[i],name);
  assert.equal(JSON.stringify(sorted(doc))+'\\n',raw);
  function deny(change){
    const copy=structuredClone(doc);
    change(copy);
    assert.throws(()=>validate(copy,i));
  }
  for(const key of shape)deny(d=>delete d[key]);
  for(const key of digests)deny(d=>d[key]='A'.repeat(64));
  deny(d=>d.schema='autograde.emergency.v0');
  deny(d=>d.phase=phases[(i+1)%3]);
  deny(d=>d.release='000000000000');
  deny(d=>d.cpu='x64');
  deny(d=>d.edition='personal');
  deny(d=>d.previous_sha256='9'.repeat(64));
  deny(d=>d.access_review_confirmed=!d.access_review_confirmed);
  deny(d=>d.production_approved=0);
  deny(d=>d.production_approved=true);
  deny(d=>d.extra='private');
  deny(d=>d.counts.other=0);
  for(const value of [false,null,1.5,-1,'0',Number.MAX_SAFE_INTEGER+1])deny(d=>d.counts.receipts=value);
  deny(d=>d.created_at='2026-12-29T23:58:00.999999Z');
  deny(d=>d.created_at='2026-12-30T00:01:02+09:00');
  deny(d=>d.created_at='2027-02-29T12:00:00Z');
  deny(d=>d.snapshot_id='20261131T000000Z-123456789abc');
  deny(d=>d.snapshot_id='20261229T240000Z-123456789abc');
  deny(d=>d.origin='f'.repeat(64));
  if(i) {
    for(const key of ['source_sha256','archive_sha256','closure_sha256'])deny(d=>d[key]='6'.repeat(64));
    deny(d=>d.snapshot_id='20261229T235801Z-123456789aaa');
    deny(d=>d.created_at='2026-12-30T00:01:03Z');
    deny(d=>d.edition=d.edition==='standard'?'google':'standard');
    deny(d=>d.cpu=d.cpu==='amd64'?'arm64':'amd64');
    deny(d=>d.machine=d.origin);
    for(const key of keys)deny(d=>d.counts[key]++);
  }
  if(i===2)deny(d=>d.machine='f'.repeat(64));
  validate(doc,i);
  records.push({doc,pin});
}
""")


def test_no_read_of_other_files_no_stale_success_or_private_errors(template):
    run_js(template, records("standard", "amd64", "2026-12-29T23:58:01Z"), """
const {webcrypto}=require('node:crypto');
const window={crypto:webcrypto};
const inputs={release:{textContent:release},alert:{},'step-reserve':{append(){}}};
for(const phase of phases)for(const part of ['pin','file'])inputs[part+'-'+phase]={};
const document={getElementById:id=>inputs[id]};
redraw=()=>{};
makeList=()=>{};
function load(overrides={},pin=trial[0].pin){
  node('pin',0).value=pin;
  node('file',0).files=[{name:trial[0].name,size:trial[0].raw.length,
                        arrayBuffer:async()=>Buffer.from(trial[0].raw),...overrides}];
  return openReport(0);
}
(async()=>{
  let reads=0;
  for(const bad of [{name:'closure.json'},{name:'backup.tar.gz'},{name:'source.json'},{size:4097}]){
    await load({...bad,arrayBuffer(){reads++}});
    assert(inputs.alert.textContent);
    assert.equal(reads,0);
    assert.equal(records.length,0);
  }
  const failed=load({arrayBuffer(){throw Error('private-note')}});
  await failed;
  assert(inputs.alert.textContent&&!inputs.alert.textContent.includes('private-note'));
  let resume;
  const delayed=load({arrayBuffer:()=>new Promise(resolve=>{resume=resolve})});
  resetFrom(0);
  resume(Buffer.from(trial[0].raw));
  await delayed;
  assert.equal(records.length,0);
  assert.equal(inputs.alert.textContent,'');
  const noncanonical=Buffer.from(JSON.stringify(trial[0].doc)+'\\n');
  const pin=require('node:crypto').createHash('sha256').update(noncanonical).digest('hex');
  await load({arrayBuffer:async()=>noncanonical},pin);
  assert.equal(records.length,0);
  await load();
  assert.equal(records.length,1);
  assert.equal(inputs.alert.textContent,'');
  assert.equal(node('pin',0).value,'');
})().catch(err=>{console.error(err);process.exitCode=1});
""")
