"""Make a single offline instructor handout from selected synthetic evidence."""
from base64 import b64encode
import json
from math import ceil
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1] / 'docs/operations/evidence/python-first-tariff'
PICTURES = {'change-1366.png'} | {f'{name}-{width}.png' for name in
    ('joined', 'teacher', 'queue', 'correction', 'improvement') for width in (375, 1366)}


def classroom_results():
    """Read only aggregate counters from the reviewed synthetic run, never an uploaded class."""
    check = json.loads((ROOT.parent / 'python-graded-copies/check.json').read_text(encoding='utf-8'))
    run = check['classroom']
    if (check['candidate'] != 'R10.49.36' or not run['synthetic'] or not run['cleanup']
            or (run['students'], run['workers'], run['submitted'], run['replays']) != (40, 4, 80, 16)
            or (run['improved'], run['regressed'], run['recovery']['verified_latest']) != (20, 20, 40)
            or run['entries_before_teardown'] != 0 or run['admin_check']['folders'] != 0
            or (run['after_restore']['history_checked'], run['after_restore']['verified_latest'],
                run['after_restore']['receipts']) != (40, 40, 80)
            or run['exports'] != ['latest', 'best']):
        raise ValueError('Classroom evidence does not match the presentation')

    def upper_bound(metric):
        # Round the slower p95 up to the next tenth, not down to an optimistic claim.
        return ceil(max(run[wave][metric]['p95'] for wave in ('first', 'resubmit')) * 10) / 10

    return f'''<section id="delivery-check">
<p class="eyebrow">06 &nbsp;·&nbsp; 수업 운영 &nbsp; / &nbsp; 기관 평가본 R10.49.36</p>
<h2>40명이 함께 제출하면 얼마나 기다릴까요?</h2>
<p class="lead">모의 학생 40명이 동시에 제출하고, 채점이 끝난 뒤 모두 다시 제출했습니다.
각 제출에서 40명 중 38명 이상이 아래 시간 안에 응답을 받았습니다.</p>
<div class="work">
<div class="controls"><h3>학생에게 안내할 내용</h3>
<p>접수번호가 보이면 채점이 끝날 때까지 기다립니다. 응답이 끊기면 탭을 열어 두고 대기 시간이 끝난 뒤
<strong>접수번호만 조회</strong>를 누르세요. 답안을 다시 보내지 않고 접수를 확인합니다.</p></div>
<div class="out"><div class="money"><div>접수번호 수신<strong>{upper_bound('receipt_seconds'):.1f}초</strong></div>
<div>점수 확인<strong>{upper_bound('visibility_seconds'):.1f}초</strong></div></div>
<small>두 시간 모두 제출 요청부터 측정했습니다. 점수 확인 시간에 접수 시간이 포함됩니다.</small></div></div>
<p class="note">Mac 한 대에서 HTTPS 클라이언트 40개와 채점 작업자 4개로 진행한 Python 과제 시험입니다.
교내 네트워크와 실제 학생 기기에서는 달라질 수 있습니다.</p>
<ol><li><strong>중복 확인</strong> &nbsp; 답안 80건을 접수했습니다. 같은 요청 16건을 다시 보내도 제출 횟수가 늘지 않았습니다.</li>
<li><strong>점수 비교</strong> &nbsp; 20명은 60점에서 100점으로, 나머지 20명은 100점에서 60점으로 바뀌었습니다.
최신 제출과 공개 최고점 기준으로 각각 내려받은 점수표와 제출 코드를 대조했습니다.</li>
<li><strong>성적 공개 전 확인</strong> &nbsp; 최신 제출 기준 CSV에 학생에게 아직 공개하지 않은 점수가 포함될 수 있습니다.
학기 정산의 <strong>공개 전 점수</strong>에서 해당 학생을 확인하세요.</li></ol>
<details class="restore"><summary>채점 작업 폴더를 정리해도 학생의 코드는 남나요?</summary>
<p>네. 채점에 사용한 작업 사본을 정리해도 서버에 접수한 제출 원본과 점수는 유지됩니다.
이번 시험에서는 작업 폴더가 비어 있는 것을 확인하고 서버를 중지했습니다. 백업으로 서버를 복원한 뒤
모의 학생 40명이 다시 로그인했습니다. 각자 두 번의 제출 기록과 점수를 확인하고 최신 답안을 모두 불러왔습니다.</p>
<p>브라우저에서 작성만 하고 저장하거나 제출하지 않은 코드는 복원 대상에 포함되지 않습니다.</p></details>
</section>'''


def render():
    template = (ROOT / 'index.html').read_text(encoding='utf-8')
    links = re.findall(r'\b(?:src|srcset)="([^"]+)"', template)
    if len(links) != len(PICTURES) or set(links) != PICTURES:
        raise ValueError('Use only the reviewed synthetic captures')
    for name in links:
        path = ROOT / name
        if path.is_symlink() or not 0 < path.stat().st_size < 500_000:
            raise ValueError('Unexpected input file')
        data = path.read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Expected PNG')
        template = template.replace(f'"{name}"', '"data:image/png;base64,' + b64encode(data).decode('ascii') + '"')
    if template.count('</nav>') != 1 or template.count('</main>') != 1:
        raise ValueError('Unexpected presentation layout')
    return (template.replace('</nav>', '<a href="#delivery-check"><span>06</span> 동시 제출</a></nav>')
            .replace('</main>', classroom_results() + '\n</main>')
            .replace('</style>', '.restore{margin-top:24px;border-block:1px solid var(--line)}'
                     '.restore summary{padding:16px 8px;cursor:pointer;font-weight:700;color:var(--teal)}'
                     '.restore summary:focus-visible{outline-offset:-3px}.restore[open] summary{margin-bottom:12px}'
                     '.restore p{margin-bottom:16px;max-width:48em}'
                     '@media(max-width:760px){nav{grid-template-columns:repeat(3,1fr)}}\n</style>')
            .replace('<footer>Autograde · 기관 평가본', '<footer>Autograde · 화면 캡처는 기관 평가본'))


if __name__ == '__main__':
    if len(sys.argv) != 2 or Path(sys.argv[1]).suffix != '.html':
        raise SystemExit('Pass a new .html path')
    html = render()
    with Path(sys.argv[1]).open('x', encoding='utf-8') as dest:
        dest.write(html)

