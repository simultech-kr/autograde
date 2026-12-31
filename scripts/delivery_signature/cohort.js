(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const manifest = Uint8Array.from(atob('@@MANIFEST@@'), c => c.charCodeAt(0));
  const entries = JSON.parse(new TextDecoder().decode(manifest)).artifacts;
  const files = get('files'), mode = get('mode'), fp = get('fp'), proof = get('proof');
  const roles = ['instructor', 'institution'];
  let audience, revision = 0, receipt;
  const selected = () => entries.filter(item => item.audience === audience);
  const label = name => name.startsWith('Autograde-Python-Portable') ? '교수자용 시연'
    : name.startsWith('Autograde-Compare') ? '설치 파일 대조'
    : name.startsWith('Autograde-Classroom') ? '수업 준비 점검' : '수업 서버 설치';
  function result(state, title, text) {
    get('result').dataset.state = state;
    get('headline').textContent = title;
    get('explain').textContent = text;
    get('run').disabled = state === 'working';
    if (state !== 'working' && state !== 'idle' && matchMedia('(max-width:760px)').matches)
      get('result').focus();
  }
  function mark(i, state, detail) {
    const li = get('needed').children[i];
    li.dataset.state = state;
    li.querySelector('strong').textContent = detail;
  }
  function clear() {
    ++revision;
    receipt = undefined;
    get('receipt').hidden = true;
    get('needed').replaceChildren();
    const picked = new Set(Array.from(files.files, f => f.name));
    for (const item of selected()) {
      const row = document.createElement('li');
      for (const [tag, text] of [['b', label(item.name)], ['strong', picked.has(item.name) ? '선택됨' : '대기'],
                                  ['small', item.name + ' · ' + (item.size / 1000000).toFixed(1) + ' MB']]) {
        const field = document.createElement(tag);
        field.textContent = text;
        row.append(field);
      }
      get('needed').append(row);
    }
    const unsigned = mode.value === 'contents';
    get('trust').hidden = unsigned;
    get('localOnly').hidden = !unsigned;
    get('run').textContent = unsigned ? '파일 내용만 대조' : '서명과 파일 확인';
    result('idle', files.files.length ? '파일 ' + files.files.length + '개 선택됨' : '파일을 선택하세요',
      unsigned ? '이 범위에서는 발행자를 확인하지 않습니다.' : '서명과 지문을 준비한 뒤 확인을 누르세요.');
  }
  function choose(role) {
    audience = role;
    for (const id of roles) get(id).setAttribute('aria-pressed', String(id === audience));
    files.value = proof.value = fp.value = '';
    mode.value = 'signature';
    files.multiple = audience === 'institution';
    get('pick').textContent = files.multiple ? '기관용 ZIP 세 개 함께 선택' : '교수자용 ZIP 한 개';
    get('hint').textContent = files.multiple
      ? 'artifacts 폴더에서 서버 설치, 설치 파일 대조, 수업 준비 점검 ZIP을 함께 선택하세요.'
      : '정답과 비공개 채점 기준이 포함된 교수자용 자료입니다. 학생에게 공유하지 마세요.';
    clear();
  }
  async function digest(bytes) {
    const hashed = await crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(hashed), x => x.toString(16).padStart(2, '0')).join('');
  }
  async function check() {
    clear();
    const token = revision, expected = selected(), incoming = Array.from(files.files);
    const signed = mode.value === 'signature', sigFile = proof.files[0], pin = fp.value.trim();
    const fail = (title, detail) => {
      if (token === revision) result('failure', title, detail);
    };
    const byName = new Map(incoming.map(file => [file.name, file]));
    if (byName.size !== incoming.length || incoming.some(f => !expected.some(row => row.name === f.name)))
      return fail('다른 자료가 섞여 있습니다', '수령 대상과 파일명을 확인하고 화면에 표시된 ZIP만 다시 선택하세요.');
    if (incoming.length !== expected.length) {
      expected.forEach((row, i) => { if (!byName.has(row.name)) mark(i, 'fail', '누락'); });
      return fail('필요한 파일이 빠졌습니다', '누락된 ZIP을 포함해 전체 파일을 한 번에 선택하세요.');
    }
    if (!globalThis.crypto?.subtle)
      return fail('브라우저에서 확인할 수 없습니다', 'Chrome 또는 전산 담당자용 검증 도구를 사용하세요.');
    result('working', '확인 중입니다', '창을 닫지 마세요.');
    try {
      let bytes;
      if (signed) {
        if (!sigFile || sigFile.name !== 'delivery.json.sig' || !sigFile.size || sigFile.size > 4096)
          return fail('배포 목록 서명을 확인하세요', '이 버전과 함께 받은 delivery.json.sig 파일을 선택하세요.');
        bytes = new Uint8Array(await sigFile.arrayBuffer());
        if (token !== revision) return;
        try {
          const armor = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(bytes);
          await verifyDeliverySignature(armor, manifest, pin, '@@NAMESPACE@@');
        } catch (error) {
          if (error.code === 'fingerprint')
            return fail('공개키 지문을 확인하세요', '학교를 통해 별도로 확인한 SHA256 지문과 일치해야 합니다.');
          if (error.code === 'unsupported')
            return fail('이 브라우저에서는 서명을 확인할 수 없습니다', '전산 담당자용 검증 도구로 확인하세요.');
          return fail('발행자 서명을 확인할 수 없습니다', 'R10.49.24 평가판의 서명과 검증 도구를 다시 확인하세요.');
        }
      }
      let failed = false;
      for (const [i, row] of expected.entries()) {
        if (token !== revision) return;
        const file = byName.get(row.name);
        const ok = file.size === row.size && await digest(await file.arrayBuffer()) === row.sha256;
        if (token !== revision) return;
        mark(i, ok ? (signed ? 'pass' : 'idle') : 'fail', ok ? '내용 일치' : '불일치');
        failed ||= !ok;
      }
      if (failed) return fail('파일 내용이 다릅니다', '표시된 파일을 열지 마세요. 원본을 다시 받아 전체를 재확인하세요.');
      if (!signed)
        return result('partial', '내용 일치 · 발행자 미확인', '현재 도구에 기록된 내용과 같습니다. 서명을 검사하지 않아 수령 기록은 발급되지 않습니다.');
      const [manifestHash, proofHash] = await Promise.all([digest(manifest), digest(bytes)]);
      if (token !== revision) return;
      receipt = {schema:'autograde.cohort-receipt.v1', release:expected[0].release, audience,
        verification_mode:'signature', verified_at_utc:new Date().toISOString().split('.')[0] + '+00:00',
        artifacts:expected, signer_fingerprint:pin, manifest_sha256:manifestHash, signature_sha256:proofHash,
        signature_verified:true, production_approved:false, receipt_signed:false};
      get('receipt').hidden = false;
      result('success', '서명과 파일 ' + expected.length + '개 일치',
        '입력한 지문으로 서명을 확인했습니다. 기관의 운영 승인 여부는 별도로 확인하세요.');
    } catch {
      fail('파일을 읽을 수 없습니다', '파일이 이동되었는지 확인한 뒤 다시 선택하세요.');
    }
  }
  get('save').addEventListener('click', () => {
    if (!receipt) return;
    const blob = new Blob([JSON.stringify(receipt, null, 2) + '\n'], {type:'application/json'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'Autograde-Receipt-' + audience + '-' + receipt.release + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  });
  for (const role of roles) get(role).addEventListener('click', () => choose(role));
  for (const control of [files, proof, fp, mode]) control.addEventListener('input', clear);
  mode.addEventListener('change', () => { proof.value = fp.value = ''; clear(); });
  get('reset').addEventListener('click', () => { choose(audience); files.focus(); });
  get('run').addEventListener('click', check);
  window.addEventListener('pageshow', () => choose(location.hash === '#institution' ? 'institution' : 'instructor'));
  window.addEventListener('pagehide', () => choose('instructor'));
  choose(location.hash === '#institution' ? 'institution' : 'instructor');
})();
