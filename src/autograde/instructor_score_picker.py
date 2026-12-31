"""Choose a small Python problem set before the existing private draft review."""
from __future__ import annotations

from html import escape
import json

STYLE = """
section.term-transfer,.term-transfer [data-week-rows] section{background:var(--surface);color:var(--text);border-color:var(--border)}
.term-transfer [hidden], [data-zip-note][hidden]{display:none!important}
.term-transfer .score-source{display:flex;flex-wrap:wrap;gap:6px;padding:5px;background:var(--soft);
  margin-block:12px 20px;width:fit-content;max-width:100%;border:1px solid var(--border);border-radius:8px}
.term-transfer .score-source button{flex:auto;margin:0;padding:8px 16px;color:var(--muted);background:transparent}
.term-transfer .score-source button:hover{color:var(--link)}
.term-transfer .score-source button[aria-pressed=true]{color:var(--on-accent);background:var(--accent)}
.term-transfer .score-source button:focus-visible,.term-transfer .score-row summary:focus-visible{
  outline:3px solid var(--link);outline-offset:2px}
.term-transfer .score-heading{display:flex;align-items:baseline;justify-content:space-between;
  flex-wrap:wrap;gap:6px 14px;margin:0 0 6px}
.term-transfer .score-heading h4{font-size:1.05rem;margin:0}
.term-transfer .score-heading strong{font-size:.93rem;color:var(--link)}
.term-transfer .score-help{margin:0 0 14px;color:var(--muted);font-size:.94rem}
.term-transfer .score-row{padding:10px 0 6px;border-top:1px solid var(--border)}
.term-transfer .score-row:last-child{border-bottom:1px solid var(--border)}
.term-transfer .score-options{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:4px 12px}
.term-transfer .score-options label{display:flex;gap:10px;align-items:center;min-height:44px;margin:0;
  font-size:1rem;cursor:pointer}
.term-transfer .score-options label:last-child{font-weight:500;font-size:.9rem;color:var(--muted)}
.term-transfer .score-options select{width:auto;min-width:6rem;margin:0;font-variant-numeric:tabular-nums}
.term-transfer .score-options input{width:18px;height:18px;margin:0;flex-shrink:0;accent-color:var(--accent)}
.term-transfer .score-row p{margin:4px 0 10px;color:var(--text);font-size:.95rem}
.term-transfer .score-row details{padding:0;margin:0;background:none;border:0}
.term-transfer .score-row summary{min-height:44px;padding:10px 0;color:var(--link);font-weight:550;
  font-size:.9rem;cursor:pointer}
.term-transfer .score-example{background:var(--soft);padding:8px 12px;border-radius:4px}
.term-transfer .score-example strong{display:block;font-size:.95rem;margin-bottom:4px}
.term-transfer .score-example>div{display:grid;align-items:baseline;grid-template-columns:minmax(0,1fr) minmax(4rem,22%);
  padding:5px 0;gap:12px;border-top:1px solid var(--border)}
.term-transfer .score-example code{font-size:.9rem;white-space:pre-wrap;word-break:normal;overflow-wrap:anywhere}
.term-transfer .score-example span{font-size:.85rem;color:var(--muted)}
.term-transfer [data-catalog-panel]{container-type:inline-size}
.term-transfer [data-term-status],.term-transfer [data-catalog-panel]{scroll-margin-top:72px}
.term-transfer [data-edit-catalog]{margin:0}
@container (min-width:580px){
  .term-transfer .score-row{display:grid;grid-template-columns:minmax(0,1fr) 10rem;gap:0 16px;padding-block:12px}
  .term-transfer .score-row [data-score-info]{grid-column:2;grid-row:1}
  .term-transfer .score-options{align-self:start}
  .term-transfer .score-row summary{text-align:center}
  .term-transfer .score-row details[open] :is([data-task],.score-example){margin-left:calc(10rem - 100cqw)}
}
@container (max-width:430px){
  .term-transfer .score-options label:last-child{flex:1 0 100%;justify-content:space-between}
  .term-transfer .score-options select{min-width:48%}
}
"""

_ROWS = (
    ("count", "기준 점수 이상 횟수", "기준 점수", "점", 75),
    ("streak", "최장 연속 통과", "통과 기준", "점", 80),
    ("best", "상위 점수 평균", "반영 개수", "개", 4),
)


def _row(examples, included, kind, name, parameter, unit, default):
    options = []
    for key, item in examples.items():
        if not key.startswith(kind + "-"):
            continue
        value = int(key.split("-")[1])
        active = value == included.get(kind, default)
        # Keep the preview limited to student-facing fields, even if the catalog grows.
        preview = dict(title=item["title"], task=item["description"],
                       rows=[[r["input"].strip(), r["output"].strip()] for r in item["examples"]])
        encoded = escape(json.dumps(preview, ensure_ascii=False, separators=(",", ":")))
        options.append(f'<option value="{value}" data-sample="{encoded}"'
                       f'{" selected" if active else ""}>{value}{unit}</option>')
    checked = ' checked' if kind in included else ''
    return f"""
    <div class="score-row">
      <div class="score-options">
        <label><input type="checkbox" data-include="{kind}"{checked} autocomplete="off">{name}</label>
        <label>{parameter}<select data-value="{kind}" autocomplete="off" aria-label="{name} · {parameter}">
          {''.join(options)}
        </select></label>
      </div>
      <div data-score-info>
        <details data-examples="{kind}">
          <summary aria-label="{name} 문제와 공개 예제 3개">문제와 예제 3개</summary>
          <p data-task></p>
          <div class="score-example"><strong data-title></strong>
            <div><span>입력</span><span>기대 출력</span></div>
          </div>
        </details>
      </div>
    </div>"""


def picker(examples: dict, *, spec: str | None = None) -> str:
    """Restore a submitted choice without trusting or echoing a malformed form value."""
    if spec is None:
        included = {row[0]: row[-1] for row in _ROWS}
    else:
        values = spec.split(",") if isinstance(spec, str) and len(spec) <= 32 else []
        included = {key.split("-")[0]: int(key.split("-")[1]) for key in values if key in examples}
        if values != [f"{k}-{included[k]}" for k, *_ in _ROWS if k in included]:
            included = {}
    rows = ''.join(_row(examples, included, *row) for row in _ROWS)
    return f"""
    <div class="score-source" role="group" aria-label="과제 준비 방법" hidden>
      <button type="button" data-source-catalog aria-controls="score-picker" aria-pressed="false">예제에서 만들기</button>
      <button type="button" data-source-zip aria-pressed="true">ZIP 가져오기</button>
    </div>
    <div id="score-picker" data-catalog-panel{' data-restore-catalog' if spec is not None else ''} hidden>
      <input name="catalog" type="hidden" value="" disabled>
      <div class="score-heading"><h4>1. 문제와 조건 선택</h4><strong data-catalog-count role="status"></strong></div>
      <p class="score-help">가상 퀴즈 점수로 반복문과 조건문을 연습합니다. 조건을 바꾸면 예제와 채점 기준이 함께 바뀝니다.</p>
      {rows}
    </div>"""
