"""Build the standalone R10.49.38 and .39 proxy review from the pinned .37 renderer.

Both server editions still ship the same Nginx templates. XLSX downloads use
the long-running location. Creating a private draft is an ordinary web POST.
"""
from pathlib import Path

from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked
from scripts.gradebook_proxy_review import PINS as PINS


BASE = "f32340a91ae893123a170fea5a5fa972163185d3324098aed27da0c0b3b2ed14"


def program(*, target=38):
    """Create one file with no runtime imports from the update builder."""
    if target not in (38, 39):
        raise ValueError("검토한 프록시 버전을 지정하세요.")
    text = checked(Path(__file__).with_name("gradebook_proxy_review.py"), BASE).decode("utf-8")
    text = replace_once(text, "R10.49.37 download route", f"R10.49.{target} gradebook routes")
    text = replace_once(text, "    report = dict(status=status, changes=changes,",
                        '''    # Only identify the default route for exact, reviewed configuration pairs.
    # Do not infer behavior from snippets in customized Nginx files.
    if status == "custom-config":
        route = "manual-review"
        message += " 성적표 반영 요청(POST /courses/{course}/instructor/semester-results/gradebook)이 웹 서버로 연결되는지 확인하세요."
    else:
        route = "web-default"
        message += " 성적표 반영은 기존 웹 기본 경로를 사용합니다. 모의 수업에서 비공개 초안 생성을 확인하세요."
    report = dict(status=status, changes=changes, semester_post_route=route,
                  profile_edition="google" if profile.get("google_client_enabled") else "standard",''')
    compile(text, "proxy-review.py", "exec")
    return text.encode("utf-8")
