"""Internal follow-up sheets for the selected immutable board, never correspondence or approval."""
from scripts.institution_packages import require


TARGET = {"ubuntu-arm64": "Ubuntu ARM64", "ubuntu-amd64": "Ubuntu x86-64", "macos-arm64": "Mac ARM64"}
DEPT = {"자체 서버": "제품 책임자", "웹 패키지": "웹 패키지 담당", "웹 내장 코드": "웹 내장 코드 담당",
        "Python": "Python 배포 담당", "브라우저 실습": "브라우저 실습 담당"}
EVIDENCE = {
    "package-archive": "패키지 압축 원본", "server-wheel": "자체 서버 wheel",
    "notice-text": "고지문", "package.json": "패키지 명세", "license-file": "라이선스 파일",
}
ORIGINS = {"unknown": "버전 미확인", "prior-reference": "이전 자료의 참고값"}


def title(key):
    if key == "update":
        return "프로그램 갱신"
    edition, cpu = key.split("/")
    return {"standard": "표준판", "google": "Google 연동판"}[edition] + " · " + TARGET[cpu]


def brief(row, profiles, board, packages):
    """Use only the question and identifiers from this board. No prior answers or personal data."""
    profile_keys = set(row["targets"]) | ({"update"} if row["update"] else set())
    affected = [p for p in profiles if p["key"] in profile_keys]
    ident = row["id"]
    require(affected and all((ident in p["cases"]) == (p["key"] in profile_keys) for p in profiles)
            and len(affected) == len(profile_keys), "요청서 적용 범위를 확인하세요.")
    subject = row["basis"]
    require(row["sha256"] == subject["sha256"], "검토 대상 지문이 다릅니다.")
    question = (row["additional"] or row)["remaining"]
    team = DEPT[row["group"]]
    origin = subject["version_source"]
    version = row["version"] or "미확인"
    note = [
        f"Autograde {board.version}  |  {ident}",
        "내부 검토 요청서  ·  미발송  ·  승인 효력 없음",
        "",
        f"검토 대상    {row['title']}",
        f"권장 담당    {team}",
        f"분류         {row['group']}",
        f"버전         {version} ({ORIGINS.get(origin, origin)})",
        "",
        "1. 확인할 내용", question, "",
        "2. 대조할 원본",
        f"지문 대상    {EVIDENCE.get(subject['kind'], subject['kind'])}",
        f"자료 경로    {subject['path']}",
        f"SHA-256      {row['sha256']}",
    ]
    if row["archive_scope"] == "container":
        parent = packages[row["archive_sha256"]]
        note.extend([f"상위 패키지  {parent['name']} {parent['version']}",
                     f"상위 SHA-256 {parent['sha256']}",
                     "상위 패키지의 증명과 내장 코드의 근거를 구분하세요."])
    if subject["kind"] == "server-wheel":
        note.append("버전명이 같은 두 파일은 first-party/changes.json에서 서로 다른 지문과 변경 파일을 확인하세요.")
    note.extend(["", "3. 해당 배포본"])
    for p in affected:
        note.extend([title(p["key"]), p["file"], "SHA-256  " + p["sha256"]])
    note.extend(["", "4. 회신에 남길 내용",
                 "확인한 원본의 이름과 지문, 출처 URL 또는 문서, 적용 범위와 미확인 사항을 명시해 주세요.",
                 "회신 파일에는 학생 정보, 비밀번호, 인증 키나 고객 자료를 포함하지 마세요.",
                 "회신 원본은 별도로 보관하고 같은 판의 검토 목록 지문과 위 항목 ID로 기록하세요.",
                 "", "검토 자료 ZIP SHA-256  " + board.review_sha256, ""])
    return team, "\n".join(note).encode("utf-8")
