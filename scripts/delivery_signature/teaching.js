(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const manifest = Uint8Array.from(atob('@@MANIFEST@@'), c => c.charCodeAt(0));
  const rows = JSON.parse(new TextDecoder().decode(manifest)).artifacts;
  const files = get('files'), proof = get('proof'), fp = get('fp'), mode = get('mode');
  let row, revision = 0, copy, receipt;

  function result(state, title, detail) {
    get('result').dataset.state = state;
    get('headline').textContent = title;
    get('explain').textContent = detail;
    get('run').disabled = state === 'working';
    if (!['working', 'idle'].includes(state) && matchMedia('(max-width:760px)').matches)
      get('result').focus();
  }
  function clear() {
    revision++;
    copy = receipt = null;
    get('copy').hidden = get('receipt').hidden = true;
    const local = mode.value === 'contents';
    get('trust').hidden = local;
    get('localOnly').hidden = !local;
    get('run').textContent = local ? '파일 내용만 대조' : '서명과 파일 확인';
    const selected = files.files.length === 1;
    get('needed').querySelector('strong').textContent = selected ? '선택됨' : '대기';
    result('idle', selected ? '파일 한 개를 선택했습니다' : '파일을 선택하세요',
      local ? '파일 내용만 확인하며 발행자는 확인하지 않습니다.' : '서명 파일과 별도로 받은 지문을 준비하세요.');
  }
  function choose(role) {
    row = rows.find(r => r.audience === role);
    const student = role === 'student';
    for (const item of rows)
      get(item.audience).setAttribute('aria-pressed', String(item === row));
    files.value = proof.value = fp.value = '';
    mode.value = 'signature';
    get('pick').textContent = student ? '학생에게 보낼 연습 ZIP' : '교수자용 통합 실습 ZIP';
    get('hint').textContent = student
      ? '자전거 120점 예제 전용입니다. 직접 수정한 과제는 편집기의 ‘배포 전 파일 확인’을 이용하세요.'
      : '정답과 비공개 테스트가 들어 있습니다. 학생에게 공유하지 마세요.';
    const item = document.createElement('li');
    for (const [tag, text] of [['b', student ? '학생 연습용 · 공개 예제 3개' : '교수자 전용 · 정답 포함'],
                              ['strong', '대기'], ['small', row.name + ' · ' + row.size.toLocaleString('ko-KR') + '바이트']]) {
      const field = document.createElement(tag);
      field.textContent = text;
      item.append(field);
    }
    get('needed').replaceChildren(item);
    clear();
  }
  async function digest(bytes) {
    const hashed = await crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(hashed), n => n.toString(16).padStart(2, '0')).join('');
  }
  async function check() {
    clear();
    const token = revision, expected = row, file = files.files[0], sig = proof.files[0];
    const pin = fp.value.trim(), signed = mode.value !== 'contents';
    const fail = (title, detail) => {
      if (token === revision) result('failure', title, detail);
    };
    if (!file || files.files.length !== 1)
      return fail('ZIP 한 개를 선택하세요', '압축을 풀기 전의 원본이 필요합니다.');
    if (file.name !== expected.name)
      return fail('선택한 대상의 파일이 아닙니다', '파일명을 바꾸지 말고 위에 표시된 원본을 선택하세요.');
    if (!globalThis.crypto?.subtle)
      return fail('파일을 확인할 수 없습니다', 'Chrome 또는 전산 담당자용 검증 도구로 확인하세요.');
    result('working', '파일을 확인하고 있습니다', '잠시 기다려 주세요.');
    try {
      let signature;
      if (signed) {
        if (!sig || sig.name !== 'delivery.json.sig' || !sig.size || sig.size > 4096)
          return fail('서명 파일을 확인하세요', '통합 실습용 delivery.json.sig 파일을 선택하세요.');
        signature = new Uint8Array(await sig.arrayBuffer());
        if (token !== revision) return;
        try {
          const armor = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(signature);
          await verifyDeliverySignature(armor, manifest, pin, '@@NAMESPACE@@');
        } catch (error) {
          if (error.code === 'fingerprint') return fail('공개키 지문을 확인하세요', '별도 경로로 확인한 SHA256 지문을 입력하세요.');
          if (error.code === 'unsupported') return fail('서명을 확인할 수 없습니다', '전산 담당자용 검증 도구를 이용하세요.');
          return fail('발행자 서명이 일치하지 않습니다', '설치본과 통합 실습의 서명이 다릅니다. 통합 실습용 서명을 다시 받으세요.');
        }
        if (token !== revision) return;
      }
      const bytes = file.size === expected.size ? await file.arrayBuffer() : null;
      const matches = bytes && bytes.byteLength === expected.size && await digest(bytes) === expected.sha256;
      if (token !== revision) return;
      if (!matches)
        return fail('내용이 다릅니다 · 공유 중지', '원본을 다시 받으세요. 교수자 자료의 이름을 바꾸거나 다른 과제를 선택하면 일치하지 않습니다.');
      if (signed) {
        const [manifestHash, proofHash] = await Promise.all([digest(manifest), digest(signature)]);
        if (token !== revision) return;
        receipt = {schema:'autograde.cohort-receipt.v1', release:expected.release, audience:expected.audience,
          verification_mode:'signature', verified_at_utc:new Date().toISOString().split('.')[0] + '+00:00',
          artifacts:[expected], signer_fingerprint:pin, manifest_sha256:manifestHash, signature_sha256:proofHash,
          signature_verified:true, production_approved:false, receipt_signed:false};
        get('receipt').hidden = false;
      }
      const student = expected.audience === 'student';
      if (student) {
        // Save only the checked buffer, even if the file on disk has since changed.
        copy = new Blob([bytes], {type:'application/zip'});
        get('copy').hidden = false;
      }
      get('needed').querySelector('strong').textContent = '내용 일치';
      result(signed ? 'success' : 'partial', signed ? '서명과 파일 일치' : '내용 일치 · 발행자 미확인',
        (student ? '확인한 연습 ZIP만 별도 폴더에 저장할 수 있습니다.' : '교수자 전용입니다. 학생에게 전달하지 마세요.')
        + (signed ? ' 기관의 배포 승인은 별도로 확인하세요.' : ' 내부 시연용이며 수령 기록은 발급되지 않습니다.'));
    } catch {
      if (token !== revision) return;
      clear();
      result('failure', '파일을 읽을 수 없습니다', '파일이 이동했는지 확인하고 다시 선택하세요.');
    }
  }
  function save(blob, name) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
  get('copy').addEventListener('click', () => {
    if (copy && row.audience === 'student') save(copy, row.name);
  });
  get('save').addEventListener('click', () => {
    if (receipt) save(new Blob([JSON.stringify(receipt, null, 2) + '\n'], {type:'application/json'}),
      'Autograde-Teaching-Receipt-' + receipt.audience + '-' + receipt.release + '.json');
  });
  for (const item of rows) get(item.audience).addEventListener('click', () => choose(item.audience));
  for (const control of [files, proof, fp, mode]) control.addEventListener('input', clear);
  mode.addEventListener('change', () => { proof.value = fp.value = ''; clear(); });
  get('reset').addEventListener('click', () => { choose(row.audience); files.focus(); });
  get('run').addEventListener('click', check);
  const enter = () => choose(location.hash === '#student' ? 'student' : 'instructor');
  window.addEventListener('pageshow', enter);
  window.addEventListener('hashchange', enter);
  window.addEventListener('pagehide', () => choose('instructor'));
  enter();
})();
