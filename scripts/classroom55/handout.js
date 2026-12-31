const ide = one('#ide');
const instructions = one('#ide-instructions');
let ideAddress = '';

function resetAddresses() {
  address = ideAddress = '';
  articles.forEach((item, i) => {item.querySelector('.route').textContent=labels[i];});
  instructions.hidden=true;
  instructions.querySelector('code').textContent='';
  for(const item of [field, ide]) item.removeAttribute('aria-invalid');
  feedback(hint);
}
function feedback(text, error=false) {
  note.toggleAttribute('data-error',error);
  note.textContent=text;
}
function invalid(node, text) {
  node.setAttribute('aria-invalid','true');
  feedback(text,true);
  node.focus();
  return false;
}
function setOrigin() {
  resetAddresses();
  const portal=canonical(field.value.trim()), api=canonical(ide.value.trim());
  if(!portal) return invalid(field, '포털의 HTTPS 주소를 입력하세요. 예시 도메인, 내부 포트와 경로는 제외하세요.');
  if(ide.value.trim()&&!api) return invalid(ide, 'IDE용 API의 HTTPS 주소를 확인하세요. 브라우저 실습만 안내하면 이 칸은 비워 두세요.');
  if(portal===api) return invalid(ide, 'IDE용 API에는 포털과 다른 호스트 또는 다른 포트가 필요합니다.');
  field.value=address=portal;
  ide.value=ideAddress=api||'';
  for(const item of articles) {
    const route=item.querySelector('.route');
    const link=document.createElement('a');
    link.href=portal+route.dataset.path;
    link.textContent=link.href;
    link.rel='noopener noreferrer';
    link.target='_blank';
    route.replaceChildren(link);
  }
  instructions.hidden=!api;
  instructions.querySelector('code').textContent=ideAddress;
  feedback('주소를 적용했습니다. 아래 바로 가기를 확인하세요.');
  return true;
}
function ready() {
  if(address && address===field.value.trim() && ideAddress===ide.value.trim()) return true;
  if(setOrigin()) feedback('주소를 적용했습니다. 주소와 로그인 방식을 확인하고 다시 눌러 주세요.');
  return false;
}
for(const input of [field,ide]){
  input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing)setOrigin();});
  input.addEventListener('input',resetAddresses);
}
