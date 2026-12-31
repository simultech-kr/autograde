"""Render the static review notes. Only local, explicitly assembled files may be opened."""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import quote

from .institution_inventory import LABELS, _cell
from . import institution_evidence_pins as pins
from .institution_packages import digest, require


def _link(files, path, label):
    require(path in files and re.fullmatch(r"[A-Za-z0-9@_./+-]+", path)
            and not path.startswith("/") and ".." not in path.split("/"), "확인하지 않은 근거 링크입니다.")
    return f'<a target="_blank" rel="noopener noreferrer" href="{quote(path, safe="/@+-")}">{escape(label)} ↗</a>'


def _proof(row, files):
    name = row["name"]
    space = row["namespace"]
    prefix = f"evidence/{space}/"
    links = [_link(files, it["file"], it["origin"].rsplit("/", 1)[-1]) for it in row["notices"]]
    links += [_link(files, prefix + item, item) for item in row.get("receipts", []) + row.get("files", [])]
    if "crates" in row:
        links.append('<a href="rust.html">Rust 패키지별 고지</a>')
    if "libraries" in row:
        links.append('<a href="#vips">라이브러리별 표기</a>')
    if "source_review" in row:
        links.append('<a href="#crypto">공급자 명세와 고지</a>')
        links.append(_link(files, "evidence/crypto/native-sources.json", "소스 대조 기록"))
    if row.get("role") == "historical-only":
        links += [_link(files, prefix + row[k], label) for k, label in
                  (("declaration", "현재 README"), ("reference", "과거 버전 참고용"), ("history", "삭제 이력"))]
    if name == "@next/font":
        links += [_link(files, k, "참고 · " + k.split("/")[-1]) for k in sorted(files)
                  if k.startswith(prefix) and k.endswith(".txt")]
    if name == "babel-packages":
        links.append(_link(files, "babel/babel-inputs.json", "입력별 기록"))
    if row["group"] == "browser":
        links.append(_link(files, "browser/source-review.json", "실행 환경 소스 대조"))
    if "comparison" in row:
        comparison = row["comparison"]
        links.append(_link(files, "evidence/node/http-comparisons.json",
                           "대조 대상 · " + comparison["package"] + " " + comparison["version"]))
    if space == "wheel":
        links.append(_link(files, "evidence/wheel/" + row["evidence"] + ".json", "바이너리 분석 기록"))
    env = " · ".join(row["targets"])
    if "platform" in row:
        env = "Mac arm64" if row["platform"] == "macos-arm64" else "Ubuntu x86-64"
    elif len(row["targets"]) == 4:
        env = "네 가지 설치 환경 공통"
    key = row["evidence"]
    require(re.fullmatch("[0-9a-f]{64}", key), "검토 근거 식별자를 확인하세요.")
    return f'''<details data-task="{escape(row['task'])}" data-targets="{escape('|'.join(row['targets']))}"
 data-pending="{int(row['pending'])}" id="proof-{key}">
<summary><b>{escape(name)} <small>{escape(LABELS[row['group']])} · {escape(row['version'] or '독립 버전 미확인')}</small></b>
<small>{escape(env)}</small><em>{escape(row['task'])}</em></summary>
<div class="body"><h3>확인한 근거</h3><p>{escape(row['summary'])}</p>
<div class="todo"><h3>{'남은 작업' if row['pending'] else '검토 기록'}</h3><p>{escape(row['remaining'])}</p></div>
<div class="links">{''.join(links)}</div><code>SHA-256　{key}</code></div></details>'''


def _crypto(files):
    receipt = json.loads(files["evidence/crypto/native-sources.json"])
    labels = {"required": "필수", "excluded": "제외", "unspecified": "미표기"}
    rows = []
    for entry in receipt["components"]:
        docs = []
        for path in entry["notices"]:
            pin = receipt["documents"][path]
            key = f"evidence/crypto/{pin}.txt"
            require(digest(files[key]) == pin, "공급자 고지 원문이 다릅니다.")
            docs.append(_link(files, key, path.split("/")[-1]))
        rows.append((escape(entry["name"]) + " " + escape(entry["version"]),
                     labels[entry["scope"]] + " · " + escape(entry["declared"] or "표기 없음"), "".join(docs)))
    require(len(rows) == 41, "공급자 명세 항목이 다릅니다.")
    return _table(["공급자 구성요소", "범위 및 표기", "원문"], rows)


def _table(headings, rows):
    column = "".join(f'<th scope="col">{h}</th>' for h in headings)
    body = "".join(f'<tr><th scope="row">{a}</th><td>{b}</td><td>{c}</td></tr>' for a, b, c in rows)
    return f"<table><thead><tr>{column}</tr></thead><tbody>{body}</tbody></table>"


def _vips(decisions):
    first, second = [r["libraries"] for r in decisions if "libraries" in r]
    require(first == second and len(first) == 29, "두 환경의 libvips 버전 목록이 다릅니다.")
    return _table(["라이브러리", "버전 또는 참조", "README 표기"],
                  [(escape(r["name"]), escape(r["version"] or "미표기"),
                    escape(re.sub(r"\[([^]]+)\]\(https:[^)]+\)", r"\1", r["declaration"]))) for r in first])


def page(decisions, files, *, release=pins.DEFAULT):
    require(release in pins.RELEASES, "검토 대상 버전을 확인하세요.")
    template = Path(__file__).with_name("institution_evidence.html").read_text("utf-8")
    tasks = Counter(r["task"] for r in decisions)
    task_order = ["원문·계약 확인", "네이티브 구성 확인", "제작 이력 확인", "보충 원문 검토", "버전 확인 완료"]
    require(set(task_order) == set(tasks) and len(decisions) == 36, "변경 전후 검토 유형을 확인하세요.")
    rows = sorted(decisions, key=lambda r: (task_order.index(r["task"]), r["name"], r["group"]))
    options = "".join(f'<option value="{k}">{k} · {tasks[k]}</option>' for k in task_order)
    targets = sorted({t for row in rows for t in row["targets"]})
    script = template.split("<script>")[1].split("</script>")[0]
    data = dict(RELEASE=release, CSP=b64encode(sha256(script.encode()).digest()).decode(), OPTIONS=options,
                TARGETS="".join(f"<option>{escape(t)}</option>" for t in targets),
                VIPS=_vips(decisions), CRYPTO=_crypto(files), ROWS="".join(_proof(r, files) for r in rows))
    return re.sub(r"@([A-Z]+)@", lambda match: data[match[1]], template).encode()


def sheet(decisions):
    import csv
    from io import StringIO
    out = StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(("구성요소", "버전", "대상", "검토 구분", "대조한 내용", "남은 작업 및 참고사항", "근거 SHA-256"))
    for row in decisions:
        writer.writerow(map(_cell, (row["name"], row["version"], " / ".join(row["targets"]),
                                    row["task"], row["summary"], row["remaining"], row["evidence"])))
    return out.getvalue().encode("utf-8-sig")



def inventory_template(template):
    """Add revision-specific links without changing historical, pinned inventories."""
    def once(old, new):
        nonlocal template
        require(template.count(old) == 1, "기관 검토 화면의 연결 위치를 확인하세요.")
        template = template.replace(old, new)

    once('<div class="tools">', '''<div class="tools">
<a href="evidence.html">근거와 남은 작업</a>
<a href="rust.html">SWC 패키지 대조</a>''')
    once("Python 수업 배포 검토</h1>", "Python 수업 배포 검토 · 2판</h1>")
    once('if(scopes.check(row)){', '''if(row.proof && /^[0-9a-f]{64}$/.test(row.evidence)){
    const link=el("a","파일별 대조 기록과 남은 작업 ↗");
    link.href="evidence.html#proof-"+row.evidence;
    link.target="_blank";
    link.rel="noopener noreferrer";
    detail.append(link);
  }
  if(scopes.check(row)){''')
    once('schema:"autograde.review-marks.v1"', 'schema:"autograde.review-marks.v2",evidence:data.revision.decisions_sha256')
    once('data.release+".json"', 'data.release+"-evidence-v2.json"')
    once('이 검토 자료에서 저장한 JSON 원본을 선택하세요.', '기관 검토 자료 2판에서 저장한 JSON 원본을 선택하세요.')
    # Apply only to the trusted, static script (never to data supplied in the report).
    script = template.split("<script>")[1].split("</script>")[0]
    hashed = b64encode(sha256(script.encode()).digest()).decode()
    return re.sub(r"script-src 'sha256-[\w+/=]+'", f"script-src 'sha256-{hashed}'", template)

