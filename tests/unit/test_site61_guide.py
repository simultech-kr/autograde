"""Regression checks for the offline, Korean, numbered-seat worksheet."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
import shutil
import subprocess

import pytest

from scripts.site55.catalog import GUIDANCE, LABELS
from scripts.site61 import guide, receipt

PIN = sha256(b"synthetic CLI").hexdigest()


class Page(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.ids, self.links, self.references = {}, [], set()
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        assert tag not in {"iframe", "link", "object", "embed", "base", "img"}
        assert not any(k.startswith("on") or k in {"style", "src", "srcset", "action"} for k in attrs)
        if "id" in attrs:
            assert attrs["id"] not in self.ids
            self.ids[attrs["id"]] = attrs
        for key in ("for", "aria-labelledby", "aria-describedby"):
            self.references.update(attrs.get(key, "").split())
        if "href" in attrs:
            assert tag == "a"
            self.links.append(attrs["href"])


@pytest.mark.parametrize("pin", [None, 123, "a"*63, "0"*65, "F"*64, PIN+"\n", "</script>"])
def test_refuse_unpinned_worksheet(pin):
    with pytest.raises(ValueError):
        guide.render(pin)


def test_offline_policy_and_wire_format():
    page = guide.render(PIN).decode()
    assert page == guide.render(PIN).decode()
    policy = "default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'"
    for tag in ("style", "script"):
        content, = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.S)
        signature = b64encode(sha256(content.encode()).digest()).decode()
        policy += f"; {tag}-src 'sha256-{signature}'"
    assert f'http-equiv="Content-Security-Policy" content="{policy}"' in page
    assert policy not in guide.render("b"*64).decode()
    for token in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "fetch(",
                  "XMLHttpRequest", "WebSocket", "innerHTML", "eval(", "sendBeacon", "unsafe-inline"):
        assert token not in page
    cfg = json.loads(re.search(r"^const cfg=(.+);$", page, re.M)[1])
    assert cfg == dict(tool="Autograde-Seats-R10.49.61.pyz", digest=PIN, release=receipt.VERSION,
                       schema=receipt.SCHEMA, labels=LABELS, guidance=GUIDANCE)
    assert list(cfg["labels"]) == list(LABELS)


def test_operator_navigation_and_privacy():
    page = guide.render(PIN).decode()
    sheet = Page(page)
    assert [link for link in sheet.links if not link.startswith("#")] == ["PAIR.html"]
    assert sheet.references | {link[1:] for link in sheet.links if link.startswith("#")} <= sheet.ids.keys()
    menu = re.search(r"<nav\b[^>]*>(.+?)</nav>", page, re.S)[1]
    assert re.findall(r'href="#(\w+)"', menu) == ["prepare", "seats", "compare"]
    size = sheet.ids["room-size"]
    assert (size["min"], size["value"], size["max"]) == (str(receipt.MIN_SIZE), "40", str(receipt.MAX_SIZE))
    assert sheet.ids["settings"]["autocomplete"] == "off"
    assert sheet.ids["files"]["type"] == "file" and "multiple" in sheet.ids["files"]
    assert sheet.ids["file-status"]["role"] == "status"
    assert sheet.ids["detail"]["aria-labelledby"] == "detail-title"
    assert "prefers-color-scheme:dark" in page
    for text in ("결과 전체를 교체", "학번은 필요하지 않습니다", "운영 승인은 별도", "오프라인"):
        assert text in page


def test_javascript_compares_real_cli_records_and_clears_stale_seats():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed for worksheet script tests")
    source, = re.findall(r"<script>(.*?)</script>", guide.render(PIN).decode(), re.S)
    visit, now = "0123"*8, 1800000000
    ok = dict.fromkeys(LABELS, "ok")
    portal, api = "https://lab.test:20010", "https://lab.test:20000"
    records = [
        receipt.create(visit, 3, 1, portal, api, ok, now, run="a"*32),
        receipt.create(visit, 3, 2, portal, api, dict(ok, public_api="tls_expired"), now, run="b"*32),
    ]
    fixtures = json.dumps([receipt.encode(row).decode("ascii") for row in records])
    # Keep the rendered program intact. Stand in only for browser elements and the system clock.
    browser = """
const assert=require('node:assert/strict');
const location={hash:''}, nodes={};
function element(){
  return {dataset:{},children:[],textContent:'',querySelectorAll(){return []},
          addEventListener(){},setAttribute(){},reset(){},close(){},
          replaceChildren(...kids){this.children=kids;this.textContent=''},
          append(...kids){this.children.push(...kids)}};
}
const document={...element(),getElementById:id=>nodes[id]??=element(),
               createElement:element,createDocumentFragment:element};
const window={...element(),setInterval(){}};
"""
    checks = r"""
(async()=>{
 const [good,bad]=fixtures, first=JSON.parse(good);
 let now=first.checked_at;
 Date.now=()=>now*1000;
 plan={visit:first.visit,count:first.room_size,target:first.target,
       portal:canonical('HTTPS://LAB.TEST:20010/'),api:canonical('https://lab.test:20000')};
 for(const input of ['http://bad.test','https://lab.test:18082','https://lab.test/abc',
                     'https://lab.test:20010;$HOME','https://lab.test:65536','https://a.example.edu']){
   assert.equal(canonical(input),null);
 }
 for(const [os,hash,python] of [['windows','Get-FileHash','py -3.12 -ISB'],
                                ['linux','sha256sum -c -','python3.12 -ISB'],
                                ['mac','shasum -a 256 -c -','python3.12 -ISB']]){
   $('os').value=os;
   renderCommand();
   const cmd=$('command').textContent;
   for(const part of [cfg.digest,hash,python,cfg.tool,'--portal-url https://lab.test:20010 --api-url https://lab.test:20000 --visit '+first.visit+' --room-size 3 --ask-seat']){
     assert(cmd.includes(part));
   }
 }
 const file=s=>({name:'seat.json',size:Buffer.byteLength(s),arrayBuffer:async()=>Buffer.from(s)});
 const compareRaw=(...raw)=>compare(raw.map(file));
 const change=patch=>JSON.stringify({...first,...patch})+'\n';
 await compareRaw(bad,good);
 assert.equal(records.size,2);
 assert.equal(records.get(2).passed,false);
 assert.match($('summary').textContent,/정상 1대 · 확인 필요 1대 · 미수집 1대/);
 for(const invalid of [bad,change({run:'b'.repeat(32)}),good.trim(),'\uFEFF'+good,' '.repeat(4097),
                       change({seat:4}),change({room_size:2}),change({production_approved:true}),
                       change({visit:'0'.repeat(32)}),change({target:'c'.repeat(64)}),
                       change({passed:false}),change({checked_at:now-7201}),change({checked_at:now+121}),
                       change({checks:{...first.checks,public_api:'constructor'}})]){
   await compareRaw(bad,invalid);
   assert.equal(records.size,0);
   assert.equal($('file-status').dataset.state,'error');
   assert.equal($('print').disabled,true);
 }
 await compareRaw(change({checked_at:now-7200}),JSON.stringify({...JSON.parse(bad),checked_at:now+1})+'\n');
 assert.equal(records.size,0);
 let unblock;
 const previous=compare([{...file(bad),arrayBuffer:()=>new Promise(resolve=>{unblock=resolve})}]);
 await compareRaw(good);
 unblock(Buffer.from(bad));
 await previous;
 assert.deepEqual([...records.keys()],[1]);
 now+=7200;
 recheck();
 assert.equal(records.size,1);
 now++;
 recheck();
 assert.equal(records.size,0);
 assert.equal($('print').disabled,true);
 discardPlan();
 assert.equal($('command').textContent,'');
 assert.equal($('summary').textContent,'');
})().catch(err=>{console.error(err);process.exitCode=1});
"""
    program = browser + "\nconst fixtures=" + fixtures + ";\n" + source + checks
    subprocess.run([node, "-"], input=program, text=True, encoding="utf-8", check=True, timeout=15)
