"""Build the offline nine-step walkthrough from the three synthetic desktop captures."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent


def render(screenshots, version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or screenshots.is_symlink():
        raise ValueError("시연판 버전과 합성 수업 화면 폴더를 확인하세요.")
    template = (HERE / "class-preview.html").read_text(encoding="utf-8")

    def page(name, role, title, lead, second, note, image, alt):
        target = screenshots / f"example-{image}.png"
        if target.is_symlink() or not target.is_file() or target.stat().st_size > 6 << 20:
            raise ValueError(f"시연 화면 원본을 확인하세요. {target.name}")
        data = target.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("시연 화면은 PNG 파일이어야 합니다.")
        blob = base64.b64encode(data).decode("ascii")
        return f"""<article hidden data-name="{name}"><section><div class="role">학생 · {role}</div><h1>{title}</h1>
<p>{lead}</p><p>{second}</p><div class="note">{note}</div></section>
<figure><button class="shot ide"><img alt="{alt}" src="data:image/png;base64,{blob}"></button><figcaption>Mac IDE {version} · {alt}</figcaption></figure></article>
"""

    first = page('예제 실행', '공개 예제 3', '31분을 빌렸는데<br> 요금이 0원입니다',
        '학생이 과제를 받고 <b>학습 홈 → 이 컴퓨터에서 연습 실행</b>을 엽니다. 교수자가 지정한 세 가지 예제 중 하나를 고릅니다.',
        '입력은 31, 예상 출력은 500입니다. 실행하면 학생이 작성한 코드의 출력은 0입니다. IDE에서 처음 다른 위치를 짚어 줍니다.',
        '연습은 학생 컴퓨터에서 실행합니다. 입력을 직접 바꾸면 자유롭게 다른 값도 시험할 수 있습니다.', 'mismatch', '첫 답안의 예상 출력 500과 실제 출력 0')
    second = page('수정 확인', '수정 후 로컬 실행', '예제는 맞았는데<br> 아직 60점인 이유',
        '첫 공식 제출에서 다섯 항목 중 세 개를 통과해 <b>60점</b>을 받았습니다. 학생은 코드를 고친 뒤 31분을 다시 실행했습니다.',
        '왼쪽에 <b>예제 일치</b>가 표시됩니다. 오른쪽에는 직전 공식 제출의 채점 결과가 그대로 보입니다.',
        '연습으로는 점수가 바뀌지 않습니다. 수정한 답안을 저장하고 학습 홈에서 공식 제출을 누릅니다.', 'match', '수정된 로컬 출력 500과 첫 공식 제출 60점')
    third = page('공식 제출', '서버 채점 결과', '두 번째 제출에서<br> 다섯 항목을 통과했습니다',
        '채점 서버가 접수번호를 발급하고 제출한 코드를 검사합니다. 이번에는 공개 예제 세 개와 비공개 테스트 두 개를 모두 통과했습니다.',
        '<b>이번 제출 100점</b>과 <b>이전 최고 60점</b>이 나란히 표시됩니다. 두 점수가 어떤 제출에 해당하는지 확인할 수 있습니다.',
        '비공개 테스트의 입력과 정답은 학생에게 전달하지 않습니다.', 'grades', '재제출 100점과 이전 최고점 60점')
    practice = '<article hidden data-name="코드 실습">'
    template = template.replace(practice, first + practice, 1)
    template = template.replace('<article hidden data-name="재제출">',
                                second + third + '<article hidden data-name="학생 포털">', 1)
    template = template.replace("Python 입문 수업 · 합성 분반 시연",
                                f"Python 입문 수업 · {version} · 합성 분반 시연")
    template = template.replace("두 학생 중 한 명은",
                                "이 화면은 시연을 시작하기 전 분반의 기록입니다. 제출한 두 학생 중 한 명은")
    template = template.replace("실제 시연 화면 · 이미지를 누르면 확대됩니다.",
                                "← → 키로 이동 · 이미지를 누르면 확대됩니다.")
    template = template.replace("</style>", '''.shot.ide{height:auto;line-height:0;background:#181818}nav{display:flex;flex-wrap:wrap;justify-content:flex-start}nav button{flex:0 0 auto;white-space:nowrap}nav span{margin-right:.3em}dialog::backdrop{background:#101e30bb}
@media(max-width:1200px){nav button{padding:8px;font-size:14px}nav{gap:3px}nav span{display:none}}
@media(max-width:580px){nav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}nav button{min-height:44px;padding:3px}}
@media print{article[hidden],article{display:block;break-before:page}header,nav,footer,dialog{display:none}.shot{height:auto;max-height:none}}
</style>''')
    if template.count('<article ') != 9 or 'default-src \'none\'' not in template:
        raise ValueError("수업 시연 HTML 구성을 다시 확인하세요.")
    return template.encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path, required=True, help="Synthetic test_python_mac_desktop captures only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    version = json.loads((HERE.parents[1] / "extensions/vscode/package.json").read_bytes())["version"]
    try:
        data = render(args.screenshots, version)
        with args.output.open("xb") as file:
            file.write(data)
        print(hashlib.sha256(data).hexdigest(), args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
