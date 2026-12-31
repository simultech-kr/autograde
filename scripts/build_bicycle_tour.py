"""Build an offline walkthrough from the reviewed, synthetic portal screenshots."""
import argparse
import base64
import hashlib
import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'docs/operations/evidence/python-practice-draft'
SHARED = SOURCE.parent / 'python-bicycle-portal'

pages=[
 ('과제 선택','교수자','31분을 빌리면 얼마일까요?', '처음 30분은 무료입니다. 이후 10분마다 500원이며, 1분만 넘겨도 한 구간입니다. 교수자는 오른쪽의 자전거 예제에서 시작합니다.', 'author'),
 ('공개 범위','교수자','연습과 공식 제출을 따로 결정합니다.', '학생이 브라우저에서 예제를 실행하도록 허용하고, 웹에서 제출한 코드도 성적에 반영하도록 선택했습니다. 두 항목을 모두 켠 상태입니다.', 'browser-ready'),
 ('첫 실행','학생','경계에서 한 가지 예제가 실패합니다.', '학생은 브라우저에서 직접 코드를 실행합니다. 50분 요금은 맞지만 31분을 넣으면 500원 대신 0원이 나옵니다. 이 단계는 성적에 반영되지 않습니다.', 'practice-2'),
 ('임시 저장','학생','다음 시간에 다른 자리에 앉는다면?', '제출 전에도 서버 임시본으로 내 코드를 저장할 수 있습니다. 저장 시각을 확인한 후 로그아웃하세요. 교수자 화면에는 여전히 미제출로 표시됩니다.', 'saved'),
 ('이어 쓰기','학생','내가 저장한 코드로 돌아갑니다.', '다시 로그인해 같은 과제를 열고 임시본 불러오기를 선택합니다. 편집 중인 코드가 먼저 사라지지 않도록 학생에게 교체 여부를 묻습니다. 다른 학생의 계정에는 이 임시본이 보이지 않습니다.', 'restore'),
 ('첫 제출','학생','60점 아래에 첫 수정 힌트가 보입니다.', '서버에서 채점한 5개 항목 중 2개가 실패했습니다. 1분이 남았을 때 정수 나눗셈의 몫이 어떻게 되는지부터 살펴봅니다.', 'first-hint'),
 ('수업 설명','교수자','수업에서 무엇을 먼저 설명할까요?', '교수자는 많이 틀린 항목에서 학생별 결과를 살펴보거나 설명용 탭을 열 수 있습니다. 수업 화면에는 학생 이름과 학번이 없는 설명용 탭만 공유합니다.', 'teaching-summary'),
 ('재제출','학생','한 줄을 고쳐 100점이 됐습니다.', '초과 시간에 9를 더한 뒤 10으로 나눕니다. 31분은 한 구간, 41분은 두 구간으로 계산됩니다. 이번 점수와 이전 최고점, 직전과의 차이를 함께 확인합니다.', 'student-100'),
 ('점수 확인','교수자','최신 100점과 이전 최고 60점을 구분합니다.', '학생의 누적 제출 횟수는 2회입니다. 목록을 읽고 있을 때는 갱신 알림을 확인하고, 실시간으로 관찰하려면 새 제출 자동 반영을 켭니다.', 'teacher-100'),
 ('코드 비교','교수자','코드 한 줄과 새로 통과한 항목을 연결합니다.', '왼쪽에서 테스트 3과 4가 각각 20점씩 올랐습니다. 오른쪽에는 이전 풀이에서 바뀐 한 줄이 표시됩니다. 학생에게 40분과 41분의 요금이 다른 이유를 설명해 보도록 합니다.', 'code-diff')]

INTRO = '''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>31분을 빌리면 얼마일까요? · Autograde Python 실습</title>
<style>
:root{color-scheme:light;--line:#d5dee8;--point:#1256ad;--ink:#162b45;--paper:#fff;--sub:#435b72;--green:#086859;--pale:#f0f6ff}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--line:#3e5569;--point:#9fcaff;--ink:#f7fbff;--paper:#101e2c;--sub:#c2d2df;--green:#70e5cd;--pale:#213347}}
*{box-sizing:border-box}body{margin:0 auto;width:min(1120px,91%);font:17px/1.6 system-ui,-apple-system,sans-serif;letter-spacing:-.02em;background:var(--paper);color:var(--ink);word-break:keep-all;overflow-wrap:anywhere}
header,footer,.links{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{border-bottom:1px solid var(--line);padding:19px 0}header b{font-size:22px;color:var(--point)}
h1,h2{line-height:1.27;letter-spacing:-.035em;text-wrap:balance}
h1{font-size:clamp(31px,4vw,46px);margin:36px 0 8px}h2{font-size:clamp(23px,3vw,32px);margin:10px 0}
p{color:var(--sub);margin:8px 0 18px;max-width:865px;text-wrap:pretty}small,.tag{font-weight:700;color:var(--green)}
nav{display:grid;grid-template-columns:repeat(5,1fr);gap:9px;padding:4px 0 26px}
a{display:inline-block;color:var(--point);font-size:16px;font-weight:700;padding:10px 14px;border:1px solid var(--line);border-radius:8px;text-decoration:none}
a:hover,a:focus-visible{background:var(--pale);outline:2px solid var(--point)}
article{border-top:1px solid var(--line);padding:24px 0 36px}
figure{margin:0;text-align:center;border:1px solid var(--line);overflow:auto;background:white;border-radius:9px}
img{display:block;max-height:65vh;object-fit:contain;max-width:100%;height:auto;margin:auto}
label{display:inline-flex;align-items:center;gap:8px;min-height:44px;color:var(--point);font-size:15px;cursor:pointer}
input{width:18px;height:18px;accent-color:var(--point)}
label small{display:none}
@media screen{label:has(:checked) small{display:inline}label:has(:checked)+figure img{max-height:none;max-width:none}}
.links{margin:14px 0 0}.tag{font-size:15px}.links a:last-child{background:var(--pale)}
footer{padding:22px 0;border-top:1px solid var(--line);font-size:15px;color:var(--sub)}
@media(max-width:850px){nav{grid-template-columns:1fr 1fr}a{padding:10px;font-size:15px}header{gap:0}img{max-height:none}}
@media print{body{width:100%;font-size:12pt}article{break-before:page;border:0}nav,.links,label{display:none}article:first-child{break-before:auto}figure{break-inside:avoid}img{max-height:58vh}}
</style>
<header id="top"><b>Autograde</b><small>Python 입문 수업 · 교수자용 화면 안내</small></header>
<h1>학생의 한 줄 수정이 점수로 이어지는 과정</h1>
<p>과제 공개부터 풀이 비교까지, 모의 수업에서 직접 촬영한 화면 10개입니다. 아래에서 단계를 선택하세요. 캡처 안의 버튼은 작동하지 않습니다.</p><nav aria-label="시연 순서">'''

def render():
    pins = json.loads((SOURCE / 'check.json').read_text(encoding='utf-8'))['files_sha256']
    common = json.loads((SHARED / 'check.json').read_text(encoding='utf-8'))['captures_sha256']
    out = [INTRO]
    for i, (step, *_) in enumerate(pages, 1):
        out.append(f'<a href="#step{i}">{i:02}　{step}</a>')
    out.append('</nav><main>')
    for i, (step, role, title, desc, key) in enumerate(pages, 1):
        # Reuse three identical captures from the original tour.
        shared = key in {'code-diff', 'author', 'teaching-summary'}
        image = (SHARED if shared else SOURCE) / (key + '.png')
        expected = common[image.name] if shared else pins[image.relative_to(ROOT).as_posix()]
        if image.is_symlink() or not image.is_file():
            raise ValueError('시연 화면 파일을 확인하세요. ' + image.name)
        raw = image.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError('검토한 시연 화면과 일치하지 않습니다. ' + image.name)
        pic = base64.b64encode(raw).decode('ascii')
        more = (f'<a href="#step{i+1}">다음 · {pages[i][0]} →</a>' if i < len(pages)
                else '<a href="#step1">다시 보기 ↑</a>')
        out.append(f'<article id="step{i}" tabindex="-1">'
                   f'<div class="tag">{role}　/　{step}　·　{i} / {len(pages)}</div>'
                   f'<h2>{escape(title)}</h2><p>{escape(desc)}</p>'
                   f'<label><input type="checkbox" aria-controls="pic{i}">원본 크기'
                   '<small>가로로 스크롤할 수 있습니다.</small></label>'
                   f'<figure id="pic{i}" tabindex="0"><img alt="{escape(role+" 화면 · "+title)}" '
                   f'src="data:image/png;base64,{pic}"></figure>'
                   f'<div class="links"><a href="#top">전체 순서</a>{more}</div></article>')
    out.append('</main><footer>Autograde · 모의 계정으로 진행한 로컬 수업입니다. 예시 풀이와 수정 내용을 포함합니다.</footer></html>')

    return '\n'.join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New .html file')
    args = parser.parse_args()
    if args.output.suffix.lower() != '.html':
        parser.error('HTML 파일 이름을 지정하세요.')
    data = render()
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(data)


if __name__ == '__main__':
    main()
