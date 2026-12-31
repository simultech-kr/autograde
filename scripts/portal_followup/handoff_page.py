"""Offline, printable handoff. Only present aggregate status and case metadata."""
from html import escape

from scripts.portal_followup.responses import LABELS


STYLE = """
*{box-sizing:border-box}body{margin:0;color:#162b42;background:#fff;font:16px/1.6 system-ui,"Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:1080px;margin:auto;padding:28px clamp(16px,4vw,44px)}p,h1,h2,h3,dl,dd{margin:0}
h1,h2,h3{line-height:1.35;letter-spacing:-.025em}h1{font-size:clamp(26px,4vw,36px);margin:6px 0}h2{font-size:22px;margin:32px 0 10px}h3{font-size:18px}
header,nav,dl{display:flex;gap:12px;align-items:center;flex-wrap:wrap}header{justify-content:space-between}
nav a{display:inline-flex;align-items:center;min-height:44px;padding:6px 13px;border:1px solid #92a4be;border-radius:4px;color:#144f99;text-decoration:none}
nav a:first-child{background:#1455a6;color:white;border-color:#1455a6}a:hover{text-decoration:underline}a:focus-visible{outline:3px solid #b35000;outline-offset:3px}
dl{margin:20px 0;background:#edf3fa;padding:16px 20px}dl div{flex:1 1 126px}dt,small,footer{color:#435971;font-size:14px}dd{font-size:24px;font-weight:700;line-height:1.25}
article{display:grid;grid-template-columns:32% minmax(0,1fr);gap:22px;padding:16px 0;border-top:1px solid #c7d4e1;break-inside:avoid}
article b{color:#104e91}article small{display:block;margin-top:5px}code{font-size:.9em}strong{color:#803b0c}
aside{background:#f3f6fa;padding:16px 20px}aside h2{margin-top:0;font-size:18px}aside p+p{margin-top:6px}
footer{margin:24px 0;border-top:2px solid #415d79;padding-top:16px}footer p+p{margin-top:6px}
@media(max-width:700px){article{grid-template-columns:1fr;gap:10px}nav{gap:8px}nav a{padding-inline:9px}}
@media print{main{padding:0}body,small,footer,dt{font-size:10pt}nav{display:none}dl,aside{padding:8px 0;border-block:1px solid #678}
h2{break-after:avoid;margin-top:14px;font-size:14pt}h3{font-size:12pt}article{padding:9px 0;grid-template-columns:32% minmax(0,1fr)}}
"""

OS = {"macos-arm64": "Mac ARM64", "ubuntu-amd64": "Ubuntu x86-64", "ubuntu-arm64": "Ubuntu ARM64"}
EDITION = {"standard": "표준판", "google": "Google 연동판"}
FIELDS = {"basis": "대조 기준", "sha256": "대상 지문", "first_party": "자체 빌드", "remaining": "확인할 질문",
          "summary": "기술 요약", "sources": "참조 원문", "checks": "대조 결과", "evidence": "기술 자료",
          "targets": "설치 범위", "update": "갱신 범위", "delivery_notices": "설치본별 고지 파일 대조 정보"}


def _profile(key):
    if key == "all":
        return "설치본 전체와 갱신본"
    if key == "update":
        return "갱신본"
    edition, platform = key.split("/")
    return EDITION[edition] + " · " + OS[platform]


def _targets(row):
    targets = [key.split("/") for key in row["targets"]]
    groups = {", ".join(OS[p] for e, p in targets if e == key) for key in EDITION}
    if len(groups) == 1:
        text = "표준·Google 연동판 · " + groups.pop()
    else:
        text = " / ".join(_profile(k) for k in row["targets"])
    return text + (" / 갱신본" if row["update"] else "")


def _change(report, row):
    key = row["id"]
    if key in report["cases"]["added"]:
        return "이번 검토 범위에 추가"
    fields = report["cases"]["changed"].get(key, []) + report["technical"]["changed"].get(key, [])
    if row["evidence_changes"] and "evidence" in fields:
        fields = [k for k in fields if k != "evidence"] + row["evidence_changes"]
    return "변경 · " + ", ".join(FIELDS.get(k, k) for k in fields) if fields else "검토 항목과 기술 기록 동일"


def _entry(report, row):
    return f"""<article><div><h3>{escape(row['title'])}</h3>
    <p>{escape(row['team'])} · <strong>{LABELS[row['state']]}</strong></p>
    <small><code>{escape(row['id'])}</code></small></div>
    <div><b>{escape(_change(report, row))}</b><p>{escape(row['question'])}</p>
    <small>적용 범위　{_targets(row)}</small></div></article>"""


def render(report):
    """The inclusion of a reply in a signed batch is never an approval decision."""
    rows = report["items"]
    pending = set(report["pending"])
    queue = ("먼저 확인할 변경 항목", "나머지 검토 대상", "현재 판에서 검토 기록이 있는 항목")
    groups = [[] for _ in queue]
    for row in rows:
        group = 2 if row["id"] not in pending else (0 if row["changed"] else 1)
        groups[group].append(row)
    content = []
    for title, group in zip(queue, groups):
        if group:
            group.sort(key=lambda r: (r["id"] not in report["cases"]["changed"],
                                      r["state"] != "needs-info", r["team"], r["title"], r["id"]))
            content.append(f"<h2>{title} · {len(group)}건</h2>")
            content.extend(_entry(report, row) for row in group)
    inventory = report["inventory"]
    stats = (("검토 필요", len(pending)), ("검토 대상", len(rows)), ("항목 정보 변경", len(report["cases"]["changed"])),
             ("기술 기록 변경", len(report["technical"]["changed"])), ("검증한 회신 묶음", report["verified_batches"]))
    numbers = "".join(f"<div><dt>{title}</dt><dd>{count}</dd></div>" for title, count in stats)
    totals = " · ".join(f"{title} {len(inventory[k]['changed'])} / {inventory[k]['after']}건"
                       for title, k in (("배포 파일", "deliveries"), ("패키지 기록", "packages"), ("첨부 자료", "attachments")))
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>배포 자료 검토 · {escape(report["release"])}</title><style>{STYLE}</style>
<main><header><div><small>Autograde　{escape(report["previous"])} → {escape(report["release"])}</small>
<h1>배포 자료 검토</h1><p>{_profile(report["profile"])}</p></div>
<nav aria-label="검토 파일"><a href="intake.csv" download>회신 접수표 받기</a><a href="comparison.json" download>상세 비교 JSON</a></nav></header>
<dl>{numbers}</dl><p>한 항목의 정보와 기술 기록이 함께 바뀔 수 있습니다. 두 수치를 합산하지 마세요.</p>
<p><strong>내부 검토용입니다.</strong> 이전 검토 기록은 승계하지 않습니다. 검토 완료 후에도 재배포와 판매에는 별도 승인이 필요합니다.</p>
<h2>회신을 기록하는 방법</h2><aside>
<p>접수표에서 항목 ID와 담당자를 확인하세요. 모든 행을 유지하고 <b>current_state</b>가 <code>missing</code>인 행의 마지막 두 칸만 입력하세요.</p>
<p>예를 들어 원문을 받았다면 <b>state</b>에 <code>received</code>, <b>document</b>에 <code>reply.pdf</code>를 입력합니다.
추가 확인은 <code>needs-info</code>, 자료 대조를 마친 경우에만 <code>reviewed</code>를 사용합니다.</p>
<p>나머지 행은 두 칸 모두 비워 두세요. UTF-8 CSV와 회신 원문을 분리해 담당자에게 전달하세요. 서명 검증 후 새 보고서에 반영됩니다.</p></aside>
{''.join(content)}
<footer><p>전체 배포 목록에서 같은 항목의 기록이 바뀐 건수　{totals}</p>
<p>위 상태는 이 보고서를 만들 때 지정한 현재 판의 회신 묶음만 반영합니다. 묶음이 없으면 모든 항목이 미접수로 표시됩니다.</p>
<p>현재 판의 검토 목록 SHA-256　<code>{escape(report["index_sha256"])}</code></p></footer></main></html>""".encode("utf-8")
