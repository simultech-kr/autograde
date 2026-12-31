"""New classroom ZIP instructions, deployment settings and student-only exports."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
from urllib.parse import urlsplit

import pytest

from scripts.build_classroom61 import image_for
from scripts.classroom62 import pages
from scripts.deploy.deployment_config import validate_profile

WEB = Path(__file__).resolve().parents[2] / "web"
VERSION = "R10.49.62"
SEATS = "Autograde-Seats-R10.49.61.pyz"
FINAL = "Autograde-Continuity-R10.49.62.zip"


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.ids = set()
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            assert values["id"] not in self.ids
            self.ids.add(values["id"])
        if "href" in values:
            self.links.append(values["href"])


def test_portable_lesson_matches_the_distributed_file_and_only_links_to_roles():
    body = pages.standalone_lesson()
    assert body == (WEB.parent / "docs/guide/first-class-62.html").read_bytes()
    html = body.decode()
    assert set(Links(html).links) == {"#teacher", "#operator", "#student"}
    assert "querySelector('.back-to-kit')" not in html
    assert "접수번호만 조회" in html and VERSION in html


@pytest.mark.parametrize("target", ["macos-arm64", "ubuntu-amd64", "ubuntu-arm64"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_fresh_install_has_only_packaged_destinations_and_current_commands(target, edition):
    image = image_for(target)
    rendered = pages.render(target, edition, image)
    assert rendered == pages.render(target, edition, image)
    files = {k: raw.decode() for k, raw in rendered.items()}
    assert set(files) == {"START.html", "classroom/START.html", "server/START.html",
                          "server/README.md", "server/OPERATE.md", "server/OPERATE.html"}
    html = {k: Links(v) for k, v in files.items() if k.endswith(".html")}
    destinations = set(files) | {"seats/START.html", "seats/PAIR.html", "server/SHA256SUMS"}
    for key, text in files.items():
        assert VERSION in text
        assert not re.search(r"R10\.49\.(?!62)\d+", text.replace(SEATS, ""))
        if edition == "standard":
            assert "Google" not in text and "check-google" not in text
        if key in html:
            assert "unsafe-inline" not in text and "unsafe-eval" not in text
            for tag in ("script", "style"):
                body, = re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.S)
                digest = b64encode(sha256(body.encode()).digest()).decode()
                assert f"{tag}-src 'sha256-{digest}'" in text
        links = html[key].links if key in html else re.findall(r"\]\(([^)]+)\)", text)
        for link in links:
            url = urlsplit(link)
            assert not (url.scheme or url.netloc or url.query)
            path = posixpath.normpath(posixpath.join(posixpath.dirname(key), url.path)) if url.path else key
            assert path in destinations
            if url.fragment:
                assert url.fragment in html[path].ids

    for key in ("START.html", "classroom/START.html"):
        for text in (SEATS, "미서명", "접수번호를 한 번 자동으로 조회합니다", "접수번호만 조회", "웹 답안 요청"):
            assert text in files[key]
    for key in ("START.html", "server/README.md"):
        assert "--existing-proxy" in files[key]
        assert ("check-google" in files[key]) == (edition == "google")
    assert "이전 판을 먼저 설치할 필요가 없습니다" in files["START.html"]
    assert "관리자 생성 전에" in files["server/README.md"]
    for key in ("START.html", "classroom/START.html", "server/OPERATE.html", "server/OPERATE.md"):
        assert FINAL in files[key] and "통합 설치 ZIP에 들어 있지 않습니다" in files[key]
        assert "독립 대장" in files[key] and "이전 기록을 사용하지 마세요" in files[key]
    operator = files["server/OPERATE.html"]
    for text in ("교수자 로그인 준비", "--compare-data-root", "--confirm SNAPSHOT_ID",
                 "doc.release !== 'R10.49.62'", "release:'R10.49.62'"):
        assert text in operator
    assert "--compare-data-root" in files["server/OPERATE.md"]
    setup = files["server/START.html"]
    for field, value in (("target", target), ("edition", edition)):
        assert re.search(rf'<select disabled id="{field}"[^>]*><option value="{value}" selected>', setup)
    assert 'readonly id="runner_image"' in setup
    assert image in setup and image in files["START.html"]


@pytest.mark.parametrize("target, edition, image", [
    ("ubuntu-arm64", "standard", image_for("ubuntu-amd64")),
    ("macos-arm64", "standard", image_for("macos-arm64") + "f"),
    ("windows", "standard", image_for("ubuntu-amd64")),
    ("ubuntu-amd64", "unknown", image_for("ubuntu-amd64")),
])
def test_invalid_setup_is_not_offered(target, edition, image):
    with pytest.raises(ValueError):
        pages.render(target, edition, image)


EXPORTS = r"""
const {JSDOM} = require('jsdom'), assert = require('node:assert/strict');
const {setup, lesson, edition, target} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
async function download(source, path, values) {
    const dom = new JSDOM(source, {url:'file:///kit/' + path, runScripts:'outside-only'});
    const w = dom.window, doc = w.document, byId = id => doc.getElementById(id);
    const saved = [];
    try {
        Object.assign(w, {TextEncoder, Blob, scrollTo:()=>{}});
        w.URL.createObjectURL = file => {saved.push({file}); return 'blob:mock'};
        w.URL.revokeObjectURL = () => {};
        w.HTMLAnchorElement.prototype.click = function() {saved.at(-1).name = this.download};
        w.eval(doc.querySelector('script').textContent);
        for (const [key, value] of Object.entries(values)) {
            byId(key).value = value;
            byId(key).dispatchEvent(new w.Event('input', {bubbles:true}));
        }
        if (source === lesson) byId('apply').click();
        else assert.equal(byId('archive').textContent, 'Autograde-Compact-' + edition + '-' + target + '.zip');
        byId('save').click();
        assert.equal(saved.length, 1);
        return {name:saved[0].name, body:await saved[0].file.text()};
    } finally { w.close(); }
}
(async () => {
    const origin = 'https://portal.campus.test', portal = origin + '/app/student?course_key=come2201-26_01';
    const profile = await download(setup, 'server/START.html', {
        installation_id:'classroom-a', install_dir:'/opt/classroom-a', web_url:origin, api_url:origin+':20000',
        tls_certificate:'/opt/tls/cert.pem', tls_key:'/opt/tls/key.pem', allowed_cidrs:'10.3.0.0/16'
    });
    assert.equal(profile.name, 'classroom.json');
    const method = edition === 'google' ? 'google' : 'portal';
    const student = await download(lesson, 'classroom/START.html#student', {portal, method});
    assert.equal(student.name, 'Autograde-student-' + method + '-R10.49.62.html');
    const doc = new JSDOM(student.body).window.document;
    assert(!doc.querySelector('script,button,form,nav,input,#teacher,#operator'));
    assert.equal(doc.querySelectorAll('a').length, 1);
    assert.equal(doc.querySelector('a').href, portal);
    for (const text of ['접수번호를 한 번 자동으로 조회합니다', '답안을 다시 보내지 않습니다',
                        '접수번호만 조회', '마감 시각은 바뀌지 않습니다', '이전 최고점'])
        assert(doc.body.textContent.includes(text), text);
    assert(!/Autograde-Seats|Continuity|ZIP|웹 답안 요청/.test(student.body));
    process.stdout.write(profile.body);
})().catch(e => {console.error(e); process.exitCode = 1});
"""


@pytest.mark.parametrize("target, edition", [("macos-arm64", "google"), ("ubuntu-amd64", "standard")])
def test_setup_and_student_only_downloads(target, edition):
    if not shutil.which("node") or not (WEB / "node_modules/jsdom").is_dir():
        pytest.skip("Requires Node and web/jsdom")
    image = image_for(target)
    raw = pages.render(target, edition, image)
    data = dict(setup=raw["server/START.html"].decode(), lesson=raw["classroom/START.html"].decode(),
                target=target, edition=edition)
    proc = subprocess.run(["node", "-e", EXPORTS], input=json.dumps(data), text=True,
                          cwd=WEB, capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    profile = validate_profile(json.loads(proc.stdout))
    assert profile["runner_image"] == image
    assert profile["platform"] == target.split("-")[0]
    assert profile["google_client_enabled"] is (edition == "google")
