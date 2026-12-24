"""Standalone tests for a local START.html opened from a fully extracted ZIP."""

from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    from portal_handoff_page import render
finally:
    sys.path.pop(0)


def report():
    return dict(
        release="R10.33", production_approved=False, license_review_complete=False, source_count=1001,
        kit_sha256="a" * 64, runner_sha256="b" * 64, grader_sha256="c" * 64, inspector_sha256="d" * 64,
        components=[
            dict(group="학생 실습실", name="runtime", version="3.12.7", path="web/lab",
                 status="본문 확인", license="Python", notices=["notices/python/runtime.txt"]),
            dict(group="포털", name="@example/app", version="1", path="node_modules/@example/app",
                 status="하위 경로", license="MIT", notices=[], nested=["notices/npm/1/1.txt"],
                 supplements=["notices/npm/1/2.txt"]),
            dict(group="포털", name="util", version="2", path="node_modules/util",
                 status="확인 필요", license="", notices=[], nested=[], supplements=[]),
        ],
    )


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_links_hashes_and_scope():
    data = report()
    page = render(data).decode()
    assert render(report()).decode() == page
    tags = Page(page).tags
    ids = [a["id"] for _, a in tags if "id" in a]
    assert len(ids) == len(set(ids))
    links = {attrs["href"] for tag, attrs in tags if tag == "a"}
    assert all(href[1:] in ids for href in links if href.startswith("#"))
    assert {href for href in links if not href.startswith("#")} == {
        "Autograde-Institution-Python.tar.gz", "check-python-institution.pyz",
        "Autograde-Python-Grader-linux-arm64.pyz", "Autograde-Inspect.pyz",
        "INSTALL.md", "GRADER.md", "installed/index.html", "installed/components.cdx.json",
        "differences/index.html", "review.json", "SHA256SUMS", "notices/python/runtime.txt",
        "notices/npm/1/1.txt", "notices/npm/1/2.txt",
    }
    for name in ("kit", "runner", "grader", "inspector"):
        assert page.count(data[name + "_sha256"]) == 1
    for phrase in ("Apple Silicon", "R10.33", "운영 미승인", "라이선스 검토 중", "기관 미러",
                   "별도 경로", "공개 시연용 ZIP", "3.12.7", "3.12.14", "START-HERE.md"):
        assert phrase in page
    grader = "python3.12 -ISB Autograde-Python-Grader-linux-arm64.pyz "
    inspection = ("python3.12 -ISB Autograde-Inspect.pyz --kit Autograde-Institution-Python.tar.gz "
                  "--root /absolute/root --output /absolute/new-review")
    commands = ("shasum -a 256 -c SHA256SUMS", grader + "--verify-only", grader + "--install",
                grader + "--check", "institution-macos.example.json", "macos.sh plan --profile",
                "macos.sh install --profile", inspection)
    positions = [page.index(command) for command in commands]
    assert positions == sorted(positions)


def test_filters_do_not_treat_nested_or_supplemental_material_as_direct_notice():
    page = render(report()).decode()
    tags = Page(page).tags
    assert "직접 고지 1건" in page and "직접 고지 없음 2건" in page
    assert "하위 경로 고지가 있는 1건" in page
    assert [attrs["data-tags"] for tag, attrs in tags if "data-component" in attrs] == [
        "direct", "nested supplements missing", "missing",
    ]
    assert {a["value"] for tag, a in tags if tag == "option"} >= {
        "direct", "nested", "missing", "supplements", "all", "포털", "학생 실습실",
    }
    assert {"query", "group", "filter", "reset", "count", "empty", "results"} <= {
        a.get("id") for _, a in tags
    }


def test_untrusted_labels_escape_and_offline_scripts_are_sealed():
    data = report()
    payload = '"><img src=x onerror="bad()"></script><script>bad()</script>'
    data["components"][0].update(dict.fromkeys(("group", "name", "path", "version", "license", "status"), payload))
    data["limits"] = ["의존성 검토 필요", payload]
    page = render(data).decode()
    assert "의존성 검토 필요" in page and "&lt;img" in page and payload not in page
    _assert_offline_policy(page)


def _assert_offline_policy(page):
    tags = Page(page).tags
    assert not any(tag == "img" or "src" in attrs or "onerror" in attrs for tag, attrs in tags)
    csp, = [a["content"] for tag, a in tags if a.get("http-equiv") == "Content-Security-Policy"]
    assert "default-src 'none'" in csp and "connect-src 'none'" in csp and "unsafe-inline" not in csp
    for kind in ("style", "script"):
        code, = re.findall(f"<{kind}>(.*?)</{kind}>", page, flags=re.S)
        digest = b64encode(sha256(code.encode()).digest()).decode()
        assert f"{kind}-src 'sha256-{digest}'" in csp
        assert all(word not in code for word in ("fetch(", "XMLHttpRequest", "innerHTML", "url("))


@pytest.mark.parametrize("path", [
    "javascript:alert(1)", "//host/private.txt", "/notices/info.txt", "notices//private.txt",
    "notices/../private.txt", "notices/%2e%2e/private.txt", "notices/..\\private.txt",
    "notices/file.html", "notices/file.html?.txt", "notices/info #.txt", "notices/file\n.txt",
])
@pytest.mark.parametrize("category", ["notices", "nested", "supplements"])
def test_reject_unsafe_paths(path, category):
    data = report()
    data["components"][0][category] = [path]
    with pytest.raises(ValueError, match="notice path"):
        render(data)


@pytest.mark.parametrize("key,value", [
    ("production_approved", True), ("license_review_complete", True), ("kit_sha256", "unverified"),
    ("source_count", -1), ("release", "R10.33<br>"),
])
def test_only_render_valid_trial_metadata(key, value):
    with pytest.raises(ValueError):
        render({**report(), key: value})


def test_unaugmented_page_remains_byte_identical():
    page = render(report())
    assert sha256(page).hexdigest() == "31623c54440772203fe35e3d091c1a77447be45502b110c5fa5067a69b712d22"
    assert b"upstream" not in page


@pytest.mark.parametrize("release,digest", [
    ("R10.34", "1f9500e95f406e1c6ab3550c884c0484f1e692b82d50ae6a4467fa7ad2d4e289"),
    ("R10.35", "91d0845fa25e3683215ced7b9d76275793038fecae0026c702fd9c4cf8938ca8"),
    ("R10.36", "755c0f71b5c2dc403aac23aa73e81b715831e1c626e67597a1228e9000f33b77"),
    ("R10.37", "39eca7772292a9b6750c6459d320a93fb10ea83b9a204a566d094a64094def7c"),
    ("R10.38", "b110ea051a36713378ca4d8dd281e1b726e115f9edc11acfdeb544be3bab88c7"),
    ("R10.39", "252abe4a76d42232cdbf500828840d8be909e2c1ccb84757ebbb4a2445209376"),
    ("R10.40", "c0b6f9cbfdcb8632ed932bc1abaedd2a6274ad9a198e7aa40f03e0814576f2a1"),
    ("R10.41", "23027a0cf76faf5b341e6c6636d587b17f6db585a947a2a2c5a1ce6bd17b332d"),
])
def test_cafe_guidance_preserves_existing_handoffs(release, digest):
    page = render(dict(report(), release=release))
    assert sha256(page).hexdigest() == digest
    assert b'cafe-review' not in page


def test_cafe_handoff_teaches_the_instructor_flow_and_limits_upgrade_scope():
    page = render(dict(report(), release="R10.42")).decode()
    _assert_offline_policy(page)
    tags = Page(page).tags
    ids = [a["id"] for _, a in tags if "id" in a]
    assert len(ids) == len(set(ids))
    for _, attrs in tags:
        if "aria-labelledby" in attrs:
            assert attrs["aria-labelledby"] in ids
        if attrs.get("href", "").startswith("#"):
            assert attrs["href"][1:] in ids
    assert page.index('href="#cafe-review"') < page.index('id="upgrade"')
    upgrade = page.split('id="upgrade"', 1)[1].split('</section>', 1)[0]
    for phrase in ("기존 R10.41 서버", "개인용 Mac 시연 앱", "파일럿 서버", "먼저 R10.41로 갱신",
                   "cafe-review-r10.41-r10.42", "portal_shutdown", "clean", "rollback-plan",
                   "R10.41로 복귀", "기존 초안", "main.py"):
        assert phrase in upgrade
    assert "resume-practice-r10.40-r10.41" not in page
    cafe = page.split('id="cafe-review"', 1)[1].split('</section>', 1)[0]
    for phrase in ("파일 업로드 없이", "캠퍼스 카페 실습 3회", "02 초안 만들기", "현재 저장 버전 검증 시작",
                   "검증용 오답 60점", "학생 미리보기", "공개 예제 2개", "연습 ZIP 배포", "웹 공식 제출",
                   "이번 점수 100점", "이전 최고 60점", "직전 제출과 코드 비교", "새로 통과 2개",
                   'href="#receipt-recovery"', 'href="#semester-check"'):
        assert phrase in cafe
    assert {"receipt-recovery", "resume-practice", "semester-check", "faculty-studio"} <= set(ids)


def evidence(kind="attested", name="widget"):
    origin = f"notices/origins/{name}/LICENSE.txt"
    return dict(group="웹 포털", name=name, version="1.2.3", path=f"node_modules/{name}",
                license="MIT", status="직접 고지 미확인", notices=[], upstream=[origin],
                origins={origin: "원본 저장소의 고지 파일"},
                comparison=dict(kind=kind, summary="확인한 내용", remaining="추가 검토 사항",
                                commit="" if kind == "copy" else "ab" * 20))


def test_evidence_rows_filterable_by_origin_and_existing_classifications():
    data = report()
    rows = [evidence(kind, f"pkg-{n}") for n, kind in enumerate(
        ("attested", "attested", "attested", "revision", "copy"))]
    rows[0]["supplements"] = ["notices/npm/extra.txt"]
    rows[0]["origins"]["notices/npm/extra.txt"] = "기존 보충 파일"
    data["components"].extend(rows)
    page = render(data).decode()
    tags = Page(page).tags
    assert "직접 고지 1건" in page and "직접 고지 없음 7건" in page
    assert "빌드 출처 서명 확인 3건 · 소스 커밋 대조 1건 · 사본 일치 1건" in page
    assert "출처 대조 5건 보기" in page and "재배포 허용 여부" in page
    assert page.count("소스 커밋 <code>" + "ab" * 20) == 4
    assert page.count("원본 저장소의 고지 파일</a>") == 5
    assert page.count("확인한 내용") == page.count("추가 검토 사항") == 5
    assert sum(a.get("data-category") == "upstream" for _, a in tags) == 5
    assert any(a.get("id") == "show-upstream" and a.get("href") == "#components" for _, a in tags)
    assert {"attested", "revision", "copy", "upstream", "missing", "supplements"} <= {
        a["value"] for tag, a in tags if tag == "option"
    }
    assert [a["data-tags"] for _, a in tags if "data-component" in a][-5:] == [
        "supplements missing upstream attested", "missing upstream attested", "missing upstream attested",
        "missing upstream revision", "missing upstream copy",
    ]
    links = [a["href"] for tag, a in tags if tag == "a"]
    assert "notices/npm/extra.txt" in links
    assert all(links.count(row["upstream"][0]) == 1 for row in rows)
    ids = [a["id"] for _, a in tags if "id" in a]
    assert len(ids) == len(set(ids))


def test_evidence_is_escaped_and_sealed_by_the_page_policy():
    data, row = report(), evidence()
    payload = '"></a><img src=x onerror="bad()"></script><script>bad()</script>'
    row["origins"][row["upstream"][0]] = payload
    row["comparison"].update(summary=payload, remaining=payload)
    data["components"].append(row)
    page = render(data).decode()
    assert payload not in page and page.count("&lt;img") == 3
    _assert_offline_policy(page)


@pytest.mark.parametrize("change", [
    {"kind": "approved"}, {"kind": {}}, {"commit": None}, {"commit": "f" * 39},
    {"commit": ""}, {"kind": "revision", "commit": ""}, {"kind": "copy"},
    {"commit": "<img>"}, {"remaining": " "}, {"remaining": 0}, {"summary": None},
    {"summary": "\x00"}, {"extra": "irrelevant"},
])
def test_evidence_requires_known_methods_and_matching_commit_format(change):
    data, row = report(), evidence()
    row["comparison"].update(change)
    data["components"].append(row)
    with pytest.raises(ValueError):
        render(data)


@pytest.mark.parametrize("key,value", [
    ("origins", {}), ("origins", []), ("upstream", "notices/origins/one.txt"),
    ("upstream", []), ("upstream", [None]), ("comparison", None), ("comparison", {}),
])
def test_evidence_requires_files_and_labels(key, value):
    data, row = report(), evidence()
    row[key] = value
    data["components"].append(row)
    with pytest.raises(ValueError):
        render(data)


@pytest.mark.parametrize("path", [
    "https://host/origin.txt", "notices/npm/not-an-origin.txt", "notices/origins/../out.txt",
    "notices/origins/%2E%2E/out.txt", "notices/origins//out.txt", "notices/origins/unsafe.html",
    "notices/origins/other.txt?.txt", "notices/origins/file\\bad.txt", "notices/origins/widget/license.txt",
])
def test_evidence_rejects_nonlocal_ambiguous_or_nontext_paths(path):
    data, row = report(), evidence()
    row["upstream"].append(path)
    row["origins"][path] = "검토 기록"
    data["components"].append(row)
    with pytest.raises(ValueError):
        render(data)
