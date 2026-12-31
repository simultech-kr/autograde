// A supplementary report never sets a review status or replaces the signed index.
const areas = {web:'웹·자체 서버', browser:'브라우저 실습', python:'Python 패키지', image:'이미지 처리'};
for (const [key, text] of Object.entries(areas)) {
 const count = index.cases.filter(r => technical[r.id].area === key).length;
 addFilter('tech-'+key, text+' 대조 '+count+'건', r => technical[r.id].area === key);
}
const left = columns.cases.find(pair => pair[0] === '남은 질문');
left[1] = r => technical[r.id].remaining;
columns.cases.push(['기술 대조 결과', r => technical[r.id].summary],
                   ['기술 검토 메모', r => technical[r.id].memo]);
function memoBytes(item) {
 return Uint8Array.from(atob(item.memoBytes), c => c.charCodeAt(0));
}
function saveText(parts, filename) {
 const url = URL.createObjectURL(new Blob(parts, {type:'text/plain;charset=utf-8'}));
 const saved = node('a');
 saved.href = url;
 saved.download = filename;
 document.body.append(saved);
 try { saved.click(); }
 finally { saved.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000); }
}
const saveMemos = node('button', '메모 모아 저장');
saveMemos.type = 'button';
saveMemos.id = 'save-memos';
saveMemos.setAttribute('aria-describedby','count');
saveList.before(saveMemos);
let savingMemos = false;
function offerMemos(rows) {
 saveMemos.hidden = mode !== 'cases';
 saveMemos.disabled = saveMemos.hidden || !rows.length || savingMemos;
 saveMemos.onclick = () => {
  if (savingMemos || mode !== 'cases' || !rows.length) return;
  const parts = ['\uFEFFAutograde '+index.release+' · 검토 메모 '+rows.length+'건\n'];
  for (const row of rows) parts.push('\n------------------------------\n', memoBytes(technical[row.id]));
  savingMemos = true;
  saveMemos.disabled = true;
  try { saveText(parts, 'Autograde-'+index.release+'-memos.txt'); }
  finally {
   setTimeout(() => {
    savingMemos = false;
    saveMemos.disabled = mode !== 'cases' || !data.cases.some(subset);
   }, 400);
  }
 };
}
function technicalSection(row) {
 const data = technical[row.id];
 const box = node('section');
 box.id = 'technical-section';
 const title = node('h3', '기술 대조 결과 · ' + areas[data.area]);
 const checks = node('ul', null, 'checks');
 checks.append(...data.checks.map(text => node('li', text)));
 const pending = node('p', data.remaining, 'pending');
 const buttons = node('div', null, 'actions');
 const download = link('검토 메모 저장', data.memo);
 download.download = row.id + '.txt';
 // Local file origins can navigate away instead of respecting download.
 // Use the same bytes as the standalone memo and preserve the filtered page.
 download.addEventListener('click', event => {
  event.preventDefault();
  saveText([memoBytes(data)], download.download);
 });
 buttons.append(download, link('항목별 근거', data.detail), link('분야별 원본', data.report));
 box.append(title, node('p', data.summary, 'finding'), checks,
            node('h3', '추가 확인할 내용'), pending, buttons);
 by('body').append(box);
}
function technicalIntro() {
 by('summary').textContent = review ? '남은 검토 '+review.pending.length+'건' : '기술 대조 43건';
 by('why').textContent = '항목을 열면 원본과 일치한 부분과 남은 질문을 볼 수 있습니다. 기술 대조 결과는 승인 상태를 바꾸지 않습니다.';
}
