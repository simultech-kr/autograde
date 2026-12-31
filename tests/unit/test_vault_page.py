"""The offline dashboard consumes the CLI's exact UTF-8 output, never a data backup."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

if os.name != "posix":
    pytest.skip("The portal vault requires POSIX", allow_module_level=True)

from scripts import build_ubuntu_vault as kit
from scripts.portal_installer import vault, vault_journal as journal


def test_no_network_or_retention():
    page = kit.render().decode()
    assert "default-src 'none'; base-uri 'none'; form-action 'none'" in page and "@@" not in page
    for tag in ("style", "script"):
        assert page.count(f"<{tag}>") == 1
        source = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        pin = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    assert re.findall('href="([^"]+)"', page) == ["GUIDE.html", "#results", "RECOVERY.html"]
    assert not re.search(r'<[a-zA-Z]+[^>]*\s(?:src|action)=', page)
    for name in ("localStorage", "sessionStorage", "indexedDB", "sendBeacon", "XMLHttpRequest", "fetch(",
                 "document.cookie", "innerHTML", "eval(", "clipboard.", "location.search"):
        assert name not in page


def node(script, *args):
    js = kit.render().decode().split("<script>")[1].split('for(const kind of ["status","verify"]){')[0]
    command = shutil.which("node")
    if not command:
        pytest.skip("Node.js is needed for the offline browser contract")
    prefix = 'const assert=require("node:assert/strict");const release=' + json.dumps(kit.BOARD) + ";\n"
    prefix += "const args=" + json.dumps(args, ensure_ascii=False) + ";\n"
    result = subprocess.run([command, "--input-type=commonjs", "-"], input=js+prefix+script, capture_output=True,
                            text=True, timeout=12)
    assert result.returncode == 0, result.stderr[-1000:]


def test_entire_kst_day():
    node("""
for(let i=0;i<1440;i++){
  const time=new Date(i*60000).toISOString().slice(11,16);
  const utc=new Date((i-540)*60000).toISOString().slice(11,16);
  assert.deepEqual(convert(time),{text:utc,day:i<540?"전날":"같은 날"});
}
for(const bad of ["24:00","00:60","1:00","01:00:01","03:00 ","","x"]){
 assert.equal(convert(bad),null);
}
""")


def cli(monkeypatch, capsys, data):
    monkeypatch.setattr(vault, "run", lambda argv: data.copy())
    previous = os.umask(0o077)
    try:
        assert vault.main(["status"]) == int(not data["ok"])
    finally:
        os.umask(previous)
    return capsys.readouterr().out


def receipt(edition="standard", cpu="arm64"):
    record = dict(edition=edition, cpu=cpu, snapshot_id="20261229T235801Z-123456789abc",
                  created_at="2026-12-30T00:01:02.153092+00:00", archive_sha256="0"*64, source_sha256="1"*64,
                  closure_sha256="2"*64)
    return journal.receipt(record, "3"*64, "4"*32)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
@pytest.mark.parametrize("scenario", ["current", "old", "expired", "changed", "unknown", "failed"])
def test_exact_status_and_verify_formats(monkeypatch, capsys, tmp_path, edition, cpu, scenario):
    row = receipt(edition, cpu)
    info = dict(snapshot_id=row["snapshot_id"], age_seconds=129600 if scenario == "expired" else 15,
                coverage="expired" if scenario == "expired" else "current", delta=dict(status="same", receipts=0,
                results=0, published=0))
    if scenario == "changed":
        info.update(delta=dict(status="changed", receipts=3, results=5, published=4))
    if scenario == "unknown":
        info.update(delta=dict(status="unknown"))
    cfg = vault.SimpleNamespace(home=tmp_path, root=tmp_path, at="10:11")
    monkeypatch.setattr(vault, "scheduled", lambda *a: None)
    monkeypatch.setattr(vault, "healthy", lambda *a: None)
    monkeypatch.setattr(journal, "inspect", lambda cfg, latest: row)
    monkeypatch.setattr(journal, "latest", lambda cfg: row)
    attempt = dict(ok=scenario != "failed", snapshot_id=row["snapshot_id"])
    monkeypatch.setattr(vault.e, "private_file", lambda *a: json.dumps(attempt))
    monkeypatch.setattr(vault.e, "command", lambda *a: info)
    if scenario == "old":
        (tmp_path / "pending").mkdir()
    status = vault.status(cfg, "portal")
    current = cli(monkeypatch, capsys, status)
    verify = cli(monkeypatch, capsys, dict(row, ok=True, copy_verified=True))
    node(r"""
const [raw,other,scenario]=args;
const report=parse(raw,"status",release);
const check=parse(other,"verify",release);
assert.equal(report.ok,scenario==="current");
assert.equal(matches(report,check),true);
assert.equal(advice(report).length,2);
assert.throws(()=>parse(raw,"verify",release));
assert.throws(()=>parse(other,"status",release));
assert.throws(()=>parse('{"ok": true, '+raw.slice(1),"status",release));
assert.throws(()=>parse(raw.replace("archive_sha256","extra"),"status",release));
assert.deepEqual(parse(raw.replace(/\n$/,"\r\n"),"status",release),report);
for(const k of Object.keys(report)){
 const d=structuredClone(report);delete d[k];assert.throws(()=>validate(d,"status",release));
}
for(const k of identity)assert.equal(matches(report,{...check,[k]:"changed"}),false);
for(const n of [-1,false,true,1.2,"1",Number.MAX_SAFE_INTEGER+1]){
 assert.throws(()=>validate({...report,age_seconds:n},"status",release));
 assert.throws(()=>validate({...report,delta:{...report.delta,receipts:n}},"status",release));
}
assert.throws(()=>validate({...report,created_at:"2026-12-29T23:58:00Z"},"status",release));
assert.throws(()=>validate({...report,created_at:"2026-12-31T24:00:00Z"},"status",release));
assert.throws(()=>validate({...report,delta:{...report.delta,extra:0}},"status",release));
""", current, verify, scenario)


def test_failure_reasons_are_safe(monkeypatch, capsys):
    payloads = []
    for code in vault.HELP:
        error = vault.failure(vault.e.base.Stop(code))
        error["message"] = "PRIVATE"
        payloads.append(cli(monkeypatch, capsys, error))
    node("""
for (const text of args[0]){
 const report=parse(text,"status",release);
 const labels=advice(report);
 assert.equal(labels.length,2);
 assert(!labels.join("").includes("PRIVATE"));
}
""", payloads)


def test_only_selected_status_and_verify_may_be_read(monkeypatch, capsys):
    current = cli(monkeypatch, capsys, dict(receipt(), ok=True, copy_verified=True, changes_detected=False,
                  age_seconds=7, coverage="current", last_attempt_ok=True, delta=dict(receipts=0, results=0, published=0)))
    node(r"""
const inputs={};
const document={getElementById(id){
 if(!inputs[id])inputs[id]={dataset:{},replaceChildren(){},focus(){},textContent:""};
 return inputs[id];
}};
get("release").textContent=release;
const window={innerHeight:800};
get("headline").getBoundingClientRect=()=>({bottom:0});
function load(options={}){
 get("status").files=[{name:"status.json",size:args[0].length,arrayBuffer:async()=>Buffer.from(args[0]),...options}];
 return openFile("status");
}
(async()=>{
 let reads=0;
 for(const bad of [{name:"closure.json"},{name:"archive.tar.gz"},{name:"reserve.json"},{size:8193}]){
  await load({...bad,arrayBuffer(){reads++}});
  assert(get("alert").textContent);
  assert.equal(reads,0);
  assert.equal(current,null);
 }
 await load({arrayBuffer(){throw Error("private-note")}});
 assert(!get("alert").textContent.includes("private-note"));
 let resume;
 const delayed=load({arrayBuffer:()=>new Promise(resolve=>{resume=resolve})});
 reset();
 resume(Buffer.from(args[0]));
 await delayed;
 assert.equal(current,null);
 assert.equal(get("alert").textContent,"");
 await load();
 assert(current.ok);
 assert.equal(get("status").value,"");
 await load({name:"source.json"});
 assert.equal(current,null);
 assert.equal(get("snapshot").textContent,"—");
})().catch(err=>{console.error(err);process.exitCode=1});
""", current)
