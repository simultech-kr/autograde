"""Check the self-contained two-seat guide before opening it in isolated Chrome."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
import re

import pytest

from scripts.site55 import guide
from scripts.site55.catalog import APPLICATION, GUIDANCE, LABELS, SCHEMA, VERSION

PIN = sha256(b"test tool").hexdigest()


class Worksheet(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.ids, self.links, self.labels = [], [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        assert not any(name.startswith("on") or name in {"style", "src", "action", "srcset"} for name in attrs)
        assert tag not in {"iframe", "link", "object", "embed", "base", "img"}
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if "href" in attrs:
            assert tag == "a" and attrs["href"].startswith("#")
            self.links.append(attrs["href"][1:])
        for key in ["aria-labelledby", "aria-describedby", "for"]:
            if key in attrs:
                self.labels.extend(attrs[key].split())


@pytest.mark.parametrize("value", [None, [], 3, True, "", "A"*64, "0"*63, "0"*65,
                                   PIN+"\n", PIN+"'", "</script>", "한"*64])
def test_invalid_cli_digest(value):
    with pytest.raises(ValueError):
        guide.render(value)


def test_offline_policy_and_pin_are_bound_to_exact_script():
    page = guide.render(PIN).decode("utf-8")
    assert page == guide.render(PIN).decode()
    assert "default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'" in page
    for tag in ("script", "style"):
        fragment, = re.findall(rf"<{tag}>(.+?)</{tag}>", page, re.S)
        digest = b64encode(sha256(fragment.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page
    alternate = guide.render("b"*64).decode()
    policy = r"script-src 'sha256-([^']+)'"
    assert PIN not in alternate and re.findall(policy, page) != re.findall(policy, alternate)
    for forbidden in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "fetch(",
                      "XMLHttpRequest", "WebSocket", "innerHTML", "eval(", "sendBeacon", "unsafe-inline"):
        assert forbidden not in page
    data = json.loads(re.search(r"^const cfg=(.+);$", page, re.M)[1])
    assert data == dict(tool=APPLICATION, digest=PIN, release=VERSION, schema=SCHEMA, labels=LABELS, guidance=GUIDANCE)
    assert list(data["labels"]) == list(LABELS)


def test_all_actions_are_local_and_labelled():
    page = guide.render(PIN).decode()
    sheet = Worksheet(page)
    assert len(sheet.ids) == len(set(sheet.ids))
    assert sheet.links[:4] == ["prepare", "seats", "compare", "field"]
    assert set(sheet.links + sheet.labels) <= set(sheet.ids)
    for text in ("점검 준비", "좌석 점검", "결과 비교", "현장 확인", "Google 로그인", "Google Classroom",
                 "다중 인증", "담당 권한 회수", "60 → 100 → 60", "좌석 교대", "백업 복원", "상용 배포", "전자서명"):
        assert text in page
    for token in ("Get-FileHash", "sha256sum -c -", "shasum -a 256 -c -", "py -3.12 -ISB", "python3.12 -ISB",
                  "--portal-url", "--api-url", "--seat", "--visit", "--report"):
        assert token in page


def test_template_drift_fails_closed(monkeypatch):
    original = guide._asset
    monkeypatch.setattr(guide, "_asset", lambda name: original(name) + ("__CONFIG__" if name.endswith(".js") else ""))
    with pytest.raises(ValueError):
        guide.render(PIN)


def test_new_and_resumed_rounds_require_separate_addresses():
    page = guide.render(PIN).decode()
    assert "포털과 다른 호스트 또는 포트를 입력하세요" in page
    assert "서로 다른 호스트 이름" in page and "두 칸에 같은 주소" not in page
    assert "20010" in page and "20000" in page and "기본 443" in page
    assert "예시 도메인" in page and "18080~18082" in page
    settings = re.search(r'<form id="settings"[^>]*>(.*?)</form>', page, re.S)[1]
    assert set(re.findall(r'<button[^>]*type="submit"[^>]*id="([^"]+)"', settings)) == {"start", "continue"}
    assert set(re.findall(r'placeholder="([^"]+)"', settings)) == {
        "https://portal.example.edu", "https://api.example.edu",
    }
    assert re.search(r'<button id="pair"[^>]* hidden>', settings)
    assert "기존 회차 이어서 확인" in settings
