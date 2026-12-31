"""Offline field report. Both checked-in receipts use synthetic courses."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path

import pytest

from scripts.classroom_trial import IMAGES
from scripts.classroom_trial_summary import render


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
INJECTED = '</style><script>alert("private-student-token")</script>'


def sample(edition="standard", cpu="arm64"):
    data = json.loads((ASSETS / f"portal54/ubuntu-new/{edition}.json").read_bytes())
    if cpu == "amd64":  # Shape only. This is not evidence of a real AMD64 test.
        pin = IMAGES[cpu]
        name = f"Autograde-Compact-{edition}-ubuntu-amd64.zip"
        hashes = (ASSETS / "compact54/SHA256SUMS").read_text(encoding="utf-8")
        data.update(target="ubuntu-amd64", kit_sha256=next(row.split()[0] for row in hashes.splitlines()
                                                           if row.endswith(name)),
                    grader=f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}")
    return data


class Report(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.tags = []
        self.copy = []
        self.feed(raw.decode("utf-8"))
        self.close()

    def handle_starttag(self, name, attrs):
        self.tags.append((name, dict(attrs)))

    def handle_data(self, value):
        if not value.strip():
            return
        if self.tags[-1][0] == "style":
            self.style = value
        else:
            self.copy.append(value)

    def attributes(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]


@pytest.mark.parametrize("edition, label", [("standard", "표준판"), ("google", "Google 연동판")])
@pytest.mark.parametrize("cpu, arch", [("arm64", "ARM64"), ("amd64", "x86-64")])
def test_rehearsal_scope_and_follow_up_are_distinct(edition, label, cpu, arch):
    data = sample(edition, cpu)
    raw = render(data)
    assert type(raw) is bytes and raw == render(data)
    page = Report(raw)
    body = " ".join(page.copy)
    verified, pending = body.split("수업 전 현장에서 별도로 확인할 항목")
    assert f"R10.49.54 · {label} · Ubuntu 24.04 · {arch}" in verified
    assert "가상 학생" in verified and "자동 점검 통과" in verified
    assert "최신 점수 60점" in verified and "이전 최고점 100점" in verified and "복원한 수업 1개" in verified
    assert "60점 → 100점 → 60점" in verified
    assert all(item in verified for item in ("MFA", "메뉴", "HTTPS", "백업", "IDE 세션", "CSV", "ZIP"))
    assert ("x86-64 채점기" in verified) == (cpu == "amd64")
    assert ("실제 계정으로 로그인하지 않았습니다" in verified) == (edition == "google")
    assert ("연동 대상에서 제외" in pending) == (edition == "standard")
    assert all(item in pending for item in ("교내망", "Google 실계정", "브라우저", "실기기", "운영·판매 승인 전"))
    assert all(v not in body for k, v in data.items() if v and (k.endswith("_sha256") or k == "grader"))
    assert page.attributes("html") == [{"lang": "ko"}]
    assert len(page.attributes("h1")) == 1 and len(page.attributes("li")) == 4
    assert len(page.attributes("th")) == len(page.attributes("td")) == (7 if edition == "google" else 6)
    assert all(h["scope"] == "row" for h in page.attributes("th"))


def test_no_active_content_external_assets_raw_input_or_print_dependencies():
    data = sample("google", "amd64")
    clean = render(data)
    data.update(student_key=INJECTED, token=INJECTED, grader=INJECTED, kit_sha256=INJECTED)
    data["navigation"]["log"] = INJECTED
    assert render(data) == clean
    page = Report(clean)
    assert all(t not in {"script", "link", "img", "iframe", "form", "object", "a"} for t, _ in page.tags)
    assert all(not k.startswith("on") and k not in {"src", "href", "style"} for _, attrs in page.tags for k in attrs)
    csp, = (m["content"] for m in page.attributes("meta") if m.get("http-equiv") == "Content-Security-Policy")
    pin = b64encode(sha256(page.style.encode("utf-8")).digest()).decode("ascii")
    assert f"style-src 'sha256-{pin}'" in csp and "unsafe-inline" not in csp
    assert all(d in csp for d in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"))
    assert all(d in page.style for d in ("@media print", "size:A4", "max-width:", "prefers-color-scheme"))
    assert "@import" not in page.style and "url(" not in page.style


@pytest.mark.parametrize("change", [
    {"tcg": True}, {"synthetic": False}, {"production_approved": True}, {"ok": False},
    {"edition": INJECTED}, {"target": INJECTED}, {"release": INJECTED}, {"google_local_check": True},
    {"portal_and_api_history": [60, 100]}, {"previous_best": 60}, {"restored_course_count": 0},
    {"external_google_account_tested": True}, {"target": "ubuntu-arm64"},
])
def test_out_of_scope_receipts_never_generate_a_success_page(change):
    with pytest.raises(ValueError) as exc:
        render({**sample(cpu="amd64"), **change})
    assert "private-student-token" not in str(exc.value)


def test_amd64_receipt_requires_grader():
    data = sample(cpu="amd64")
    del data["grader"]
    with pytest.raises(ValueError):
        render(data)
