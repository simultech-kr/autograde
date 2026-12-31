'use strict';
const id = key => document.getElementById(key);
const field = document.querySelector('fieldset');
const statusLine = document.querySelector('.status');
let serial = 0;
function update(){
  const google = field.querySelector(':checked')?.value === 'google';
  const label = google ? 'Google 연동판' : '표준판';
  serial++;
  id('edition').textContent = label;
  id('command').textContent = 'bash prepare.sh ' + (google ? 'google' : 'standard');
  id('auth').textContent = google ?
    '연동을 시험하려면 설치 안내서 2단계에서 google_client_enabled를 true로 설정하고 3단계에서 기관 인증 파일을 점검하세요.' :
    '표준판에서는 Google 인증 설정을 추가하지 마세요.';
  id('copy').textContent = label+' 명령 복사';
  statusLine.textContent = '';
  window.getSelection()?.removeAllRanges();
}
id('copy').onclick = async () => {
  const value = id('command').textContent, request = ++serial;
  try {
    await navigator.clipboard.writeText(value);
    statusLine.textContent = request === serial ? '복사했습니다. 실행 전에 선택한 판을 확인하세요.' :
      '선택한 판이 변경됐습니다. 명령을 다시 복사하세요.';
  } catch {
    if (request !== serial) return;
    const range = document.createRange();
    range.selectNodeContents(id('command'));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    statusLine.textContent = '명령을 선택했습니다. Ctrl+C 또는 ⌘+C로 복사하세요.';
  }
};
field.addEventListener('change', update);
field.disabled = false;
id('copy').hidden = false;
window.addEventListener('pageshow', update);
update();
