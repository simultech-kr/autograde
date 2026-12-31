"""Build the offline teacher handout using reviewed synthetic captures only."""
import argparse
from base64 import b64encode
import hashlib
import json
from pathlib import Path
from io import BytesIO


def workbook():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    book = Workbook()
    page = book.active
    page.title = "모의 수업"
    page.append(["학번", "중간고사", "출석", "교수자 메모"])
    page.append(["990001", 87, 8, "private-A"])
    page.append(["990002", 0, 10, "private-B"])
    for col, width in zip("ABCD", [16, 15, 12, 26]):
        page.column_dimensions[col].width = width
    for cell in page[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="194A8D" if cell.column < 4 else "8B4B10")
    page.freeze_panes = "B2"
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def guide(evidence, example):
    expected = json.loads((evidence / "check.json").read_text())["screenshots_sha256"]

    def image(name):
        data = (evidence / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected[name]:
            raise ValueError("Unverified capture")
        return "data:image/png;base64," + b64encode(data).decode()

    file = "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64," + b64encode(example).decode()
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Python 실습에서 성적 공개까지 · Autograde</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#172d4a;background:#f2f6fb;font:16px/1.65 -apple-system,BlinkMacSystemFont,'Malgun Gothic',sans-serif;word-break:keep-all;overflow-wrap:anywhere}}
header,main,footer{{max-width:1080px;margin:auto;padding:24px 32px}}header{{display:flex;justify-content:space-between;align-items:center;gap:16px;border-bottom:1px solid #cbd7e5}}
strong,b{{color:#133d7f}}header strong{{font-size:20px;letter-spacing:-.5px}}header span,footer{{color:#465f7b;font-size:14px}}h1{{font-size:clamp(27px,4vw,42px);letter-spacing:-.045em;margin:0;line-height:1.3}}p{{margin:10px 0}}h2{{font-size:20px;line-height:1.5;margin:0 0 8px}}section{{background:white;border:1px solid #d2deed;border-radius:12px;padding:22px;margin-top:20px}}.columns{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}.result{{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:24px}}.result article{{min-width:0}}.result article:last-child img{{max-width:290px}}img{{width:100%;display:block;margin:18px auto 0}}a{{display:inline-block;color:white;background:#184ea3;padding:10px 18px;border-radius:7px;text-decoration:none;font-weight:600;margin:10px 0}}a:hover{{background:#133567}}a:focus-visible,summary:focus-visible{{outline:3px solid #ac4e00;outline-offset:3px}}summary{{cursor:pointer;font-weight:600;color:#184ea3;padding:12px 0}}details{{margin-top:12px}}small{{display:block;color:#734300}}.intro{{margin-top:12px;color:#365576}}footer{{padding-top:0}}@media(max-width:740px){{.columns,.result{{display:block}}header,main,footer{{padding:18px 16px}}section{{padding:16px}}.result article+article{{margin-top:28px}}}}@media print{{body{{background:white}}.result{{break-inside:avoid}}details, a{{display:none}}}}
</style>
<header><strong>Autograde</strong><span>Python 수업 &nbsp; / &nbsp; 교수자 시연 &nbsp; 1.7</span></header>
<main><h1>실습 60점이 100점으로 바뀌면<br>성적표에는 언제 반영될까요?</h1>
<p class="intro">학생은 채점이 끝나면 제출 결과를 봅니다. 학기 성적표는 교수자가 항목을 검토하고 공개한 시점에 바뀝니다.</p>
<div class="columns">
<section><h2><b>01</b>　시험·출석 점수 준비</h2><p>Mac 앱에서 수업을 시작하고 교수자 창에서 <b>성적표 관리</b>를 엽니다. 아래 엑셀을 올리고 중간고사와 출석 두 항목만 선택해 미리본 뒤 공개합니다.</p>
<a href="{file}" download="Autograde-Python-990001-990002.xlsx">모의 학생 성적표 받기 (.xlsx)</a>
<small>시연 분반 전용입니다. 교수자 메모는 선택하지 마세요.</small></section>
<section><h2><b>02</b>　한 줄 수정 후 재제출</h2><p>자전거 대여료 예제를 검증하고 웹 제출을 허용해 공개합니다. 전환 창의 60점 예시를 학생 A 편집기에 복사해 실행하고 제출합니다. 31분 요금은 왜 0원일까요?</p><p>남은 1분도 한 단위로 계산해 다시 제출합니다. <b>최신 100점 · 이전 최고 60점</b>을 확인하고 학생 B는 미제출로 남겨 둡니다.</p>
<details><summary>교수자용 한 줄 수정 예시</summary><p><code>extra_minutes // 10</code>을<br><code>(extra_minutes + 9) // 10</code>으로 바꿉니다. 공개 예제 3개를 통과하면 다시 제출합니다.</p></details></section></div>
<section><h2><b>03</b>　기존 성적표에 실습 점수 추가</h2>
<p><b>학생별 결과·학기 정산 → 분반 전체 정산</b>에서 공개 최고점으로 조회합니다. 과제별 점수와 합계를 선택하고 <b>성적표에 반영</b>을 누릅니다. 아직 학생 성적표는 바뀌지 않습니다.</p>
<details><summary>교수자 화면에서 확인할 항목</summary><img alt="공개 최고점을 기준으로 두 항목 추가, 합계 빈칸 한 명" src="{image('teacher.png')}"></details>
<p>선택 항목으로 학생 화면을 미리 보고, 기존 점수와 공개 항목을 비교합니다. <b>선택 항목 학생 공개</b>를 눌러 새 버전을 공개합니다.</p>
<details><summary>검토 도중 재제출이 들어오면</summary><p>기존 공개본을 유지합니다. 최신 정산에서 다시 반영하고 이전 공개값과 비교하세요. 아래는 별도 모의 분반에서 실습 점수가 6점에서 9점으로 변경된 사례입니다.</p><img alt="실습과 실습 합계 모두 이전 6점에서 현재 9점으로 변경" src="{image('review-1366.png')}"></details></section>
<section><h2><b>04</b>　학생 창에서 내 점수 → 시험·출석 성적</h2><div class="result">
<article><p><b>학생 A · 재제출 완료</b><br>중간고사 87점과 출석 8점이 남고 실습 100점이 추가됩니다.</p><img alt="학생 A의 두 번째 공개본" src="{image('student-a.png')}"></article>
<article><p><b>학생 B · 미제출</b><br>시험 0점과 실습 미입력이 구분됩니다.</p><img alt="학생 B의 모바일 성적표" src="{image('student-b.png')}"></article>
</div></section></main><footer>합성 학생 두 명으로 촬영한 실제 화면입니다. 이 문서는 오프라인 안내용입니다. 시연 앱을 종료하면 임시 수업은 정리되며 내려받은 엑셀은 남습니다.</footer></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    folder = Path(__file__).resolve().parents[1] / "docs/operations/evidence/python-semester-publication"
    page = guide(folder, workbook())
    with output.open("x", encoding="utf-8") as target:
        target.write(page)


if __name__ == "__main__":
    main()
