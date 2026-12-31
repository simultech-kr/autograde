'use strict';
const byId = id => document.getElementById(id);
const exportsByName = JSON.parse(byId('data').textContent);
const report = JSON.parse(exportsByName['review.json']);
const profiles = byId('profile');
const sheet = byId('sheet');
const fields = byId('detail');
const labels = {
  'macos-arm64': 'Mac · Apple Silicon', 'ubuntu-amd64': 'Ubuntu · x86-64', 'ubuntu-arm64': 'Ubuntu · ARM64'
};
const titles = ['Python 채점기', 'pip 내장 코드', '서버 검토 항목', '설치·좌석 도구', '공통 고지문', '채점기 실행 파일'];
const pageSize = 10;
let category = 0, page = 0, groups, results, selected, cpu, image;
function element(tag, text, style) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (style) item.className = style;
  return item;
}
function file(label, href, save = false) {
  const link = element('a', label, 'download');
  if (save) {
    if (!Object.hasOwn(exportsByName, href)) throw new Error('저장할 검토 파일이 없습니다.');
    link.href = URL.createObjectURL(new Blob([exportsByName[href]], {type:'application/json'}));
    link.download = href;
    sheet.addEventListener('close', () => URL.revokeObjectURL(link.href), {once:true});
  } else { link.href = href; link.target = '_blank'; link.rel = 'noopener'; }
  fields.append(link);
}
function openPanel(title, summary, entries = []) {
  byId('detailTitle').textContent = title;
  fields.replaceChildren(element('p', summary));
  const list = element('dl');
  for (const [key, value] of entries) {
    list.append(element('dt', key), element('dd', value, /^[a-f0-9]{64}$/.test(value) ? 'hash' : ''));
  }
  fields.append(list);
  sheet.showModal();
  sheet.scrollTop = 0;
}
function showRow(r) {
  openPanel(r.title, r.description, [
    ['검토할 설치판', profiles.selectedOptions[0].textContent], ['확인 구분', r.status], ...r.details
  ]);
  for (const [label, hash] of r.texts) {
    if (/^[a-f0-9]{64}$/.test(hash)) file(label, 'notices/' + hash + '.txt');
  }
  if (!r.texts.length) {
    file('전체 근거 JSON 저장', 'review.json', true);
  } else {
    // Keep the primary action visible on small screens, above long source paths.
    const list = fields.querySelector('dl');
    const evidence = element('details');
    evidence.append(element('summary', '출처와 파일 지문'));
    const remaining = element('dl');
    while (list.children.length > 4) remaining.append(list.children[4]);
    evidence.append(remaining);
    fields.append(evidence);
  }
}
function row(title, version, source, status, description, details, texts = []) {
  return {title, version, source, status, description, details, texts};
}
function sectionRows() {
  const inside = '고지문 포함';
  const helper = report.helpers;
  const selectedTools = helper.packages[selected.name];
  const debian = image.debian_packages.map(d => row(d.name, d.version, d.source + ' · ' + d.source_version,
    inside, '채점 이미지의 dpkg 기록과 저작권 문서를 대조했습니다. 소스 배포물과 별도 제공 조건을 확인하세요.', [
      ['설치 패키지', d.name + ' ' + d.version + ' (' + d.arch + ')'],
      ['소스 이름', d.source + (d.source_field ? ' · Source에 명시' : ' · Package 기준')],
      ['소스 버전', d.source_version + (d.source_version_field ? ' · Source에 명시' : ' · Version 기준')],
      ['기록 위치', 'var/lib/dpkg/status · ' + d.status_line + '행부터'],
      ['이미지 내 원문', d.image_notice], ['채점기 내 고지', d.notice], ['고지문 SHA-256', d.notice_sha256]
    ], [['저작권 문서 열기', d.notice_sha256]]));
  const runtime = ['CPython', 'pip'].map(name => {
    const path = 'notices/' + name + '.txt';
    const version = name === 'pip' ? image.pip_version : image.python_version;
    return row(name, version, 'Python 실행 환경', inside,
      name === 'pip' ? 'pip에 내장된 라이브러리 18개는 별도 검토 범위입니다.' : 'Python 런타임과 함께 제공된 고지문입니다.',
      [['버전', version], ['채점기 내 원문', path], ['고지문 SHA-256', image.notices[path]]],
      [['고지 원문 열기', image.notices[path]]]);
  });
  const pip = report.supplement.vendors.map(v => row(v.name, v.version, 'pip ' + image.pip_version + ' 원본',
    '고지문 별도 확보', '개별 고지문은 채점기에 들어 있지 않습니다. 원본에서 대조한 고지문을 열고 설치본에 추가할 범위를 확인하세요.',
    [['내장 버전', v.version], ['보충 자료', 'pip-' + image.pip_version + '.tar.gz'],
     ['원본 SHA-256', report.supplement.source_sha256], ...v.notices.flatMap(n => [
       ['원문 위치', n.source], ['원문 SHA-256', n.sha256]])],
    v.notices.map(n => [n.source.split('/').pop() + ' 열기', n.sha256])));
  const servers = selected.review_ids.map(id => {
    const item = report.server_review[id];
    const version = item.version || '버전 미확인';
    return row(item.title, version, item.group, '추가 검토', item.remaining,
      [['항목 번호', id], ['버전', version], ['항목 SHA-256', item.sha256], ['검토 기록', 'server/review.json'], ['검토 기록 SHA-256', selected.files['server/review.json']]]);
  });
  const helpers = Object.entries(selectedTools.files).map(([path, hash]) => {
    const isSeat = path.endsWith('.pyz');
    const title = isSeat ? '좌석 점검 도구' : path === 'check.py' ? '설치 검사기' : path;
    const origin = isSeat ? helper.seats.builder : (helper.sources[path] || '설치 파일 목록');
    const details = [['설치본 내 경로', path], ['출처', origin], ['파일 SHA-256', hash]];
    if (isSeat) details.push(['구성 파일', Object.keys(helper.seats.files).join(', ')]);
    return row(title, report.release, origin, '추가 검토',
      '추가 도구 전용 고지 파일은 확인되지 않았습니다. 제작 경로와 별도 고지 필요 여부를 확인하세요.', details);
  });
  const common = Object.entries(image.notices).filter(([name]) => name.startsWith('notices/common-licenses/'))
    .map(([name, hash]) => row(name.split('/').pop().replace(/\.txt$/, ''), '', '공통 원문', inside,
      '공통 라이선스 원문입니다. 개별 패키지에 적용되는 조건은 저작권 문서에서 확인하세요.',
      [['채점기 내 위치', name], ['원문 SHA-256', hash]], [['공통 원문 열기', hash]]));
  const boot = [['실행 코드', '__main__.py', image.bootstrap_sha256], ['안내문', 'README.md', image.readme_sha256],
    ['이미지 명세', 'inventory.json', image.inventory_sha256], ['Linux 채점 이미지', 'python.tar', image.archive_sha256]]
    .map(([title, path, hash]) => row(title, path, 'linux/' + cpu, '추가 검토',
      '실제 배포한 채점기 파일과 원본을 대조했습니다. 제작 출처와 전달 범위를 별도로 검토하세요.',
      [['채점기', image.path], ['내부 경로', path], ['파일 SHA-256', hash], ['이미지 선언 SHA-256', image.manifest_sha256]]));
  return [[...runtime, ...debian], pip, servers, helpers, common, boot];
}
function display() {
  const term = byId('search').value.trim().toLowerCase();
  results = groups[category].filter(r => [r.title, r.version, r.source, ...r.details.flat()].join(' ').toLowerCase().includes(term));
  const total = Math.ceil(results.length / pageSize);
  const start = page * pageSize;
  byId('count').textContent = results.length + '개 항목';
  byId('page').textContent = total ? (page + 1) + ' / ' + total : '0 / 0';
  byId('prev').disabled = !page;
  byId('next').disabled = page + 1 >= total;
  byId('empty').hidden = Boolean(total);
  byId('csv').disabled = !total;
  const list = byId('rows');
  list.replaceChildren();
  for (const r of results.slice(start, start + pageSize)) {
    const button = element('button', undefined, 'row');
    const title = element('b', r.title);
    if (r.version) title.append(element('small', r.version));
    button.append(title, element('span', r.source), element('strong', r.status, r.status === '고지문 포함' ? '' : 'pending'));
    button.setAttribute('aria-haspopup', 'dialog');
    button.addEventListener('click', () => showRow(r));
    list.append(button);
  }
}
function select(index) {
  category = index;
  page = 0;
  const hints = [
    '실행 환경 2개와 Debian 패키지 ' + image.debian_package_count + '개를 대조했습니다. 항목을 선택하면 출처와 고지 원문을 볼 수 있습니다.',
    'pip 원본과 파일 ' + report.supplement.matched_per_image + '개를 대조했습니다. 고지문 21개는 별도 보충 자료입니다.',
    '서버 검토 43건 중 선택한 설치판에 포함된 항목입니다. 항목을 열면 확인할 내용을 볼 수 있습니다.',
    '좌석 점검 프로그램과 설치 검사기, 안내문과 파일 목록을 대조했습니다. 추가 도구 전용 고지는 없습니다.',
    '채점기 안의 공통 문서입니다. 개별 패키지에 어떤 조건이 적용되는지는 해당 저작권 문서를 확인하세요.',
    '채점기 안의 실행 코드와 안내문, 검사 명세와 이미지입니다. 각 항목에서 지문을 확인하세요.'
  ];
  byId('heading').textContent = titles[index];
  byId('origin').textContent = ['소스 이름과 버전', '고지 출처', '검토 분야', '제작 경로', '문서 유형', '대상 환경'][index];
  byId('hint').textContent = hints[index];
  Array.from(byId('categories').children).forEach((button, i) => {
    button.setAttribute('aria-pressed', String(i === index));
    button.querySelector('span').textContent = groups[i].length;
  });
  display();
}
function changeProfile() {
  selected = report.profiles[profiles.value];
  cpu = selected.grader_cpu;
  image = report.graders[cpu];
  byId('filename').textContent = selected.name;
  groups = sectionRows();
  select(category);
}
function flip(delta) {
  page += delta;
  display();
  byId('rows').firstElementChild?.focus();
}
function exportList() {
  const quote = v => {
    const text = String(v ?? '');
    const safe = /^[\s\u0000-\u001f]*[=+@-]/.test(text) ? "'" + text : text;
    return '"' + safe.replaceAll('"','""') + '"';
  };
  const rows = [['설치판','통합 ZIP SHA-256','검토 범위','이름','버전 또는 파일','출처','확인 구분','확인할 사항','원문 SHA-256','배포 상태'],
    ...results.map(r => [selected.name, selected.zip_sha256, titles[category], r.title, r.version, r.source, r.status,
      r.description, r.texts.map(t => t[1]).join(' '), '승인 대기'])];
  const data = rows.map(r => r.map(quote).join(',')).join('\r\n') + '\r\n';
  const url = URL.createObjectURL(new Blob(['\ufeff' + data], { type:'text/csv;charset=utf-8' }));
  const anchor = element('a');
  anchor.href = url;
  anchor.download = selected.name.slice(0,-4) + '-' + titles[category] + '.csv';
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
byId('guide').onclick = () => openPanel('검토 절차', '내부 검토용 자료입니다. 원문이 있다는 사실만으로 외부 배포를 승인할 수 없습니다.', [
  ['1. 설치판 선택', '운영체제와 인증 방식을 고르고 파일 지문을 대조합니다.'],
  ['2. 구성별 확인', '채점기의 원문과 별도 확보한 고지를 구분합니다. 설치·좌석 도구와 서버의 추가 검토 내용을 확인합니다.'],
  ['3. 검토 요청', '목록 CSV 저장으로 현재 범위와 검색어에 해당하는 모든 항목을 전달합니다. 승인 결과와 발행자 서명은 별도로 관리합니다.'],
  ['검토 경계', '소스 이름과 버전은 설치 기록에서 얻었습니다. 소스 코드 제공 여부 및 동적 실행을 모두 확인한 자료는 아닙니다.']
]);
byId('downloads').onclick = () => {
  openPanel('자료 받기', '검토 근거는 설치판 6개를 포함합니다. CycloneDX는 해당 CPU의 채점 이미지에 한정된 부분 목록입니다.');
  file('전체 검토 근거 · JSON','review.json',true);
  file('채점기 · Linux ' + cpu + ' · CycloneDX 1.6','grader-linux-' + cpu + '.cdx.json',true);
  file('검토 자료 SHA-256 목록 열기','SHA256SUMS');
};
byId('fingerprint').onclick = () => openPanel('파일 지문 확인', '선택한 파일의 SHA-256을 대조하세요. 발행자의 서명과 외부 제공 승인은 별도 확인이 필요합니다.', [
  ['통합 설치본', selected.name], ['통합 ZIP SHA-256', selected.zip_sha256],
  ['원본 서버 ZIP SHA-256', selected.source_server_sha256], ['채점기 PYZ SHA-256', image.sha256],
  ['좌석 점검 도구 PYZ SHA-256', report.helpers.seats.pyz_sha256]
]);
titles.forEach((title,i) => {
  const button = element('button', title);
  button.append(element('span'));
  button.onclick = () => { byId('search').value = ''; select(i); };
  byId('categories').append(button);
});
byId('prev').onclick = () => flip(-1);
byId('next').onclick = () => flip(1);
byId('clear').onclick = () => { byId('search').value = ''; byId('search').focus(); page = 0; display(); };
byId('search').oninput = () => { page = 0; display(); };
byId('csv').onclick = exportList;
byId('edition').textContent = 'CLASSROOM   /   ' + report.release;
for (const [key,label] of Object.entries(labels)) {
  for (const edition of ['standard','google']) {
    profiles.add(new Option(label + ' · ' + (edition === 'standard' ? '표준판' : 'Google 연동판'), edition + '/' + key));
  }
}
profiles.onchange = changeProfile;
changeProfile();
