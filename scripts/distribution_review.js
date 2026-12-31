'use strict';
const el = id => document.getElementById(id);
const create = (tag, text) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};
const data = JSON.parse(el('data').textContent);
const groups = Object.fromEntries(Array.from(el('group').options, option => [option.value, option.textContent]));
const labels = {institution:'전산 담당자 · 서버 운영', grader:'전산 담당자 · Linux 채점기',
  instructor:'교수자 · 정답 포함', student:'학생 · 자전거 문제 연습'};
const states = new Map();
let environment, site, image, page = 0;
const current = role => role === 'grader' ? image : data.packages[role];
const roles = Object.keys(labels);
function count() {
  const ok = roles.filter(role => states.get(role).status === 'ok').length;
  el('count').textContent = '원본 일치 ' + ok + ' / ' + roles.length;
  el('save').disabled = roles.some(role => states.get(role).status === 'busy');
}
function fileRow(role) {
  const expected = current(role);
  const box = create('div');
  box.className = 'file';
  box.dataset.role = role;
  const info = create('div');
  info.append(create('strong', labels[role]), create('br'), create('small', expected.name));
  const details = create('details');
  details.append(create('summary', 'SHA-256 보기'), create('code', expected.sha256));
  info.append(details);
  const output = create('small', '확인 전');
  output.setAttribute('role', 'status');
  const input = create('input');
  input.type = 'file';
  input.hidden = true;
  input.accept = role === 'grader' ? '.pyz' : '.zip';
  const button = create('button','파일 선택');
  button.type = 'button';
  button.setAttribute('aria-label', labels[role] + ' 파일 선택');
  button.addEventListener('click', () => input.click());
  // Each selection invalidates the previous read, including CPU changes and reset.
  const state = {status:'unchecked', sequence:0};
  states.set(role, state);
  input.addEventListener('change', async () => {
    const file = input.files[0];
    input.value = '';
    if (!file) return;
    const sequence = ++state.sequence;
    function show(status, text) {
      if (states.get(role) !== state || sequence !== state.sequence) return;
      state.status = status;
      output.dataset.state = status;
      output.textContent = text;
      el('message').textContent = '';
      count();
    }
    if (file.name !== expected.name) {
      const known = [...Object.values(data.graders), ...Object.values(data.packages)].some(p => p.name === file.name);
      return show('bad', known ? '다른 대상용 파일입니다. 대상과 CPU를 확인하세요.' : '파일명이 다릅니다. 원본 파일을 다시 선택하세요.');
    }
    if (file.size !== expected.bytes) return show('bad','파일 크기가 다릅니다. 다운로드를 확인하세요.');
    if (!globalThis.crypto?.subtle) return show('bad','검사 기능을 사용할 수 없습니다. 데스크톱 Chrome으로 여세요.');
    show('busy','파일 확인 중…');
    try {
      const hash = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const hex = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2,'0')).join('');
      if (hex === expected.sha256) show('ok','원본과 일치');
      else show('bad','내용이 다릅니다. 사용을 중지하고 원본을 다시 받으세요.');
    } catch {
      show('bad','파일을 읽지 못했습니다. 로컬 사본을 다시 선택하세요.');
    }
  });
  box.append(info, output, button, input);
  return box;
}
function listPage() {
  const query = el('query').value.trim().toLowerCase();
  const group = el('group').value;
  const matches = data.entries.filter(row => row.targets.includes(site.arch)
    && (!group || row.group === group)
    && (row.name + ' ' + row.version).toLowerCase().includes(query));
  const pages = Math.max(1, Math.ceil(matches.length / 10));
  page = Math.min(pages - 1, Math.max(0, page));
  el('matches').textContent = matches.length ? matches.length + '개 항목' : '0개 · 검색어나 구분을 바꿔 보세요.';
  el('prev').disabled = page === 0;
  el('next').disabled = page === pages - 1;
  el('page').textContent = (page + 1) + ' / ' + pages;
  el('list').replaceChildren(...matches.slice(page * 10, page * 10 + 10).map(row => {
    const item = create('li'), name = create('div'), texts = create('div');
    name.append(create('strong',row.name), create('small',row.version));
    row.notices.forEach((path,i) => {
      const link = create('a', row.notices.length === 1 ? '고지 원문' : '원문 ' + (i+1));
      link.href = 'grader/' + path;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.setAttribute('aria-label',row.name + ' ' + link.textContent + ' 새 탭');
      texts.append(link);
    });
    if (row.group === 'grader-vendor') texts.append(create('small','pip 원본에서 별도로 확인'));
    item.append(create('span',groups[row.group]),name,texts);
    return item;
  }));
}
function update(clear = false) {
  environment = el('edition').value + '/' + el('platform').value;
  const old = image;
  site = data.environments[environment];
  image = data.graders[site.arch];
  el('summary').replaceChildren(create('b','서버 기준 ' + site.reference_count + '개'),
    create('span','서버 검토 필요 ' + site.review_count + '개'),
    create('span','채점기 ' + image.components + '개 · Linux ' + site.arch));
  el('archive').textContent = 'server/' + site.server;
  el('mode').textContent = el('edition').value === 'google'
    ? 'Google 연동을 선택한 학교는 별도 계정과 동의 설정을 점검하세요.' : 'Google 연동이 필요 없는 수업용입니다.';
  el('versions').textContent = 'Linux ' + site.arch + ' · Python ' + image.python + ' · pip ' + image.pip;
  el('ref').textContent = image.runner_image;
  el('check').textContent = 'python3.12 -ISB ' + image.name + ' --check';
  el('serverHash').textContent = site.kit_sha256;
  el('dependencyHash').textContent = site.transfer_sha256;
  el('intro').textContent = 'Linux ' + site.arch + '용 ' + image.components + '개 항목 중 ' + image.vendors
    + '개는 pip 소스에서 별도로 확인했습니다. 서버 구성은 아래 출처 검토에서 확인하세요.';
  el('commands').open = el('fingerprints').open = false;
  el('message').textContent = '';
  if (clear || !old) el('files').replaceChildren(...roles.map(fileRow));
  else if (old !== image) {
    el('files').querySelector('[data-role=grader]').replaceWith(fileRow('grader'));
    el('message').textContent = 'CPU가 바뀌어 채점기 확인을 초기화했습니다. 공통 파일의 결과는 유지합니다.';
  }
  count();
  page = 0;
  listPage();
}
el('save').addEventListener('click', () => {
  if (el('save').disabled) return;
  const files = Object.fromEntries(roles.map(role => [role, {
    expected: current(role).name, expected_sha256:current(role).sha256, result:states.get(role).status
  }]));
  const report = {schema:'autograde.distribution-check.v1', release:data.release, environment,
    server:data.server, server_kit_sha256:site.kit_sha256, grader_manifest_sha256:image.manifest_sha256,
    files, production_approved:false, license_review_complete:false, publisher_verified:false,
    live_host_inspected:false, signed:false};
  const link = create('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+'\n'],{type:'application/json'}));
  link.download = 'Autograde-' + data.release + '-' + environment.replace('/','-') + '.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),30000);
  el('message').textContent = '기록 저장을 요청했습니다. 다운로드한 JSON 파일을 확인하세요.';
});
for (const key of ['edition','platform']) el(key).addEventListener('change',() => update());
el('clear').addEventListener('click',() => {update(true); el('message').textContent = '파일 확인 내역을 초기화했습니다.';});
el('query').addEventListener('input',() => {page = 0; listPage();});
el('group').addEventListener('change',() => {page = 0; listPage();});
el('reset').addEventListener('click',() => {
  el('query').value = el('group').value = '';
  page = 0;
  listPage();
  el('query').focus();
});
el('prev').addEventListener('click',() => {page--; listPage();});
el('next').addEventListener('click',() => {page++; listPage();});
const reg = data.registry;
el('registry').textContent = 'npm ' + reg.packages + '개 패키지 버전의 레지스트리 서명 ' + reg.signatures
  + '개를 대조했습니다. ' + reg.historical + '개 버전은 만료된 키에 해당해 과거 기록으로만 구분합니다. 네 환경에 포함된 압축 파일 '
  + reg.verified_tarball_copies + '개도 확인했습니다.';
window.addEventListener('pageshow', event => { if (event.persisted) update(true); });
update();
