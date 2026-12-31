"""Exact local-only .55 classroom contract shared by field QA and the receipt reader."""
from base64 import b64encode
from hashlib import sha256
import json

from scripts import check_portal_classroom as station
from scripts.classroom_trial_summary import _STYLE, _CPUS, _EDITIONS
from scripts.delivery_signature.verify import _require
from scripts.portal_update import account_release as release

base = station.fit.base
DEPLOY = "4f616245aae07e7772bc79092f5ae5cb22b739549f3d73006d3790d40c790225"


def expected(edition, target):
    _require(edition in _EDITIONS and target in _CPUS and release.VERSION == "R10.49.55", "설치판과 CPU를 확인하세요.")
    kits = base._compact(release)
    result = base._fresh(edition, False, kits, {}, release)
    if target == "ubuntu-amd64":
        result.update(grader=station.image_for("amd64"))
    routes = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    access = dict(release=release.VERSION, deploy_sha256=DEPLOY, wheel_sha256=release.WHEEL,
                  installed_sources_matched=True, cookie=dict(
                      path="/instructor/login", split=True, strict=True, secure=True, http_only=True))
    result.update(ok=True, synthetic=True, platform="linux", target=target, edition=edition,
                  kit_sha256=kits[f"Autograde-Compact-{edition}-{target}.zip"],
                  checked_files={"standard": 13813, "google": 14181}[edition],
                  loopback=True, docker=True, admin_readiness_checked=True, external_google_account_tested=False,
                  production_approved=False, previous_best=100, elapsed_seconds=base._elapsed, clean_stops=2,
                  routes=[dict(https=routes, internal=routes)] * 2,
                  navigation=station.fit._navigation(False, False), account_checks=dict(
                      starts=[access, access], faculty_history_denied=403,
                      admin=dict(grant_from_backup=True, local_time_verified=True)))
    return result


def validate(data, edition, target):
    base._exact(data, expected(edition, target), "rehearsal")


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"


def result_pins():
    """A schema hash, not a test pass. Exclude only the measured runtime."""
    return {(ed, target[7:]): sha256(encode(dict(expected(ed, target), elapsed_seconds=0))).hexdigest()
            for ed in _EDITIONS for target in _CPUS}


def render(data):
    edition, target = data["edition"], data["target"]
    validate(data, edition, target)
    policy = b64encode(sha256(_STYLE.encode()).digest()).decode()
    extra = ("Google 연동은 로컬 설정만 확인했습니다. 실계정 로그인과 Classroom 권한은 학교에서 확인하세요."
             if edition == "google" else "표준판은 학교 포털 계정으로 시험했습니다.")
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{policy}'">
<title>모의 수업 결과 | Autograde R10.49.55</title>
<style>{_STYLE}</style></head><body>
<header><span class="brand">Autograde</span><span>R10.49.55 · {_EDITIONS[edition]} · Ubuntu 24.04 {_CPUS[target]}</span></header>
<main>
<div class="title"><h1>모의 수업 결과</h1><strong>복원·재제출 통과</strong></div>
<p>시험용 분반과 계정으로 제출부터 서버 재설치와 복원까지 확인했습니다. {extra}</p>
<dl><div><dt>최근 점수</dt><dd>60점</dd></div><div><dt>이전 최고점</dt><dd>100점</dd></div>
<div><dt>공식 제출</dt><dd>3회</dd></div></dl>
<h2>확인한 내용</h2>
<table><tbody>
<tr><th scope="row">로그인</th><td>교수자 다중 인증과 로그인 양식 전용 쿠키를 확인했습니다.</td></tr>
<tr><th scope="row">수업·채점</th><td>과제를 배포하고 60점, 100점 순으로 제출했습니다. 성적표와 제출 코드를 대조했습니다.</td></tr>
<tr><th scope="row">복원·권한</th><td>새 설치에서 담당 분반과 이력을 복원했습니다. 담당 교수의 관리자 이력 접근과 이전 IDE 세션을 차단했습니다.</td></tr>
<tr><th scope="row">재제출</th><td>세 번째 제출 후 포털과 API에서 점수 이력을 대조했습니다. 시험 서비스를 두 차례 정상 종료했습니다.</td></tr>
</tbody></table>
<h2>수업을 열기 전에 직접 확인하세요</h2>
<ul><li><strong>교내망 접속</strong>실습실에서 학교 포털 주소와 인증서, 로그인을 확인하세요.</li>
<li><strong>분반 권한</strong>임시 담당 권한을 회수하고 기존 탭의 접근이 차단되는지 확인하세요.</li>
<li><strong>좌석 교대</strong>로그아웃 후 다음 학생에게 이전 답안이 보이지 않는지 확인하세요.</li>
<li><strong>복구 시간</strong>별도 장비에서 백업을 복원하고 수업 재개 시간을 기록하세요.</li></ul>
</main><footer>현장 합성 시험용 · 이 결과만으로 실제 학생 접수나 제품 배포를 승인할 수 없습니다.</footer>
</body></html>
""".encode()
