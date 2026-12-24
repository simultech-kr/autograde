(() => {
  'use strict';
  const manifest = Uint8Array.from(atob('{{MANIFEST}}'), c => c.charCodeAt(0));
  const entries = JSON.parse(new TextDecoder().decode(manifest)).artifacts;
  const get = id => document.getElementById(id);
  const audience = get('audience'), artifact = get('artifact');
  const signature = get('signature'), fingerprint = get('fingerprint'), action = get('verify');
  const messages = {
    empty: ['ZIP 파일을 선택하세요', '압축을 풀기 전의 파일을 선택하세요.'],
    name: ['목록에 없는 파일입니다', '통합본 또는 실습용 ZIP의 원래 이름을 확인하세요. 과제 편집기에서 만든 ZIP은 이 화면에서 확인할 수 없습니다.'],
    audience: ['수령 대상이 다릅니다', '교수자 통합 ZIP에는 정답이 있습니다. 학생에게는 student 폴더의 실습 ZIP만 전달하세요.'],
    signature: ['통합본 서명을 확인할 수 없습니다', '배포 담당자에게 두 ZIP의 통합본용 delivery.json.sig를 요청하세요. 서버 설치용 서명은 사용할 수 없습니다.'],
    namespace: ['서명 용도가 다릅니다', '연습용 서명은 사용할 수 없습니다. 기관 평가용 서명을 요청하세요.'],
    fingerprint: ['공개키 지문을 확인하세요', '학교에서 별도로 확인한 SHA256:으로 시작하는 지문을 입력하세요.'],
    content: ['파일 내용이 다릅니다', '열거나 공유하지 마세요. 배포 담당자에게 원본을 다시 받아 확인하세요.'],
    unsupported: ['이 브라우저에서는 확인할 수 없습니다', '최신 Chrome으로 다시 열거나 전산 담당자에게 검증을 요청하세요.'],
    read: ['파일을 읽지 못했습니다', '파일이 이동되거나 변경되었는지 확인한 뒤 다시 선택하세요.'],
  };
  let signed = true, revision = 0;
  function mark(id, state) {
    const item = get(id);
    item.dataset.state = state;
    item.querySelector('strong').textContent = {
      idle:'대기', pass:'일치', fail:'확인 필요', unchecked:'미확인',
    }[state];
  }
  function show(state, title, explanation) {
    get('result').dataset.state = state;
    get('headline').textContent = title;
    get('explain').textContent = explanation;
  }
  function clear() {
    revision++;
    action.disabled = false;
    const entry = entries.find(e => e.audience === audience.value);
    get('expected').textContent = entry.name + ' · ' + (entry.size / 1048576).toFixed(1) + ' MiB';
    get('hint').textContent = entry.audience === 'student'
      ? '학생용 자전거 요금 실습입니다.'
      : '정답과 비공개 테스트가 있습니다. 학생에게 보내지 마세요.';
    get('receipt').hidden = true;
    get('digest').open = false;
    for (const id of ['next-title', 'next', 'checked', 'hash']) get(id).textContent = '';
    mark('who','idle');
    mark('trust',signed ? 'idle' : 'unchecked');
    mark('content','idle');
    show('idle', artifact.files.length ? '확인할 준비가 됐습니다' : '파일을 선택하세요',
         signed ? '서명과 공개키 지문을 대조한 뒤 파일을 확인합니다.' : '파일의 이름과 크기, SHA-256을 대조합니다. 배포자 서명은 확인하지 않습니다.');
  }
  function changeMode(requireProof) {
    signed = requireProof;
    get('signed').setAttribute('aria-pressed', String(signed));
    get('rehearsal').setAttribute('aria-pressed', String(!signed));
    get('proof').hidden = !signed;
    get('mode-note').textContent = signed
      ? '서명 파일과 공개키 지문이 필요합니다. 서명 없는 시연본은 ‘시연본 파일 대조’를 선택하세요.'
      : '이 화면에 기록된 파일 정보와 비교합니다. 출처가 분명한 시연본에만 사용하세요.';
    action.textContent = signed ? '서명과 파일 확인' : '파일 내용 대조';
    for (const input of [artifact, signature, fingerprint]) input.value = '';
    clear();
  }
  function reset() {
    audience.value = location.hash === '#student' ? 'student' : 'instructor';
    changeMode(true);
  }
  function fail(code) {
    throw Object.assign(new Error(code), {code});
  }
  async function verify() {
    clear();
    const token = revision;
    const file = artifact.files[0];
    let step = 'who';
    action.disabled = true;
    show('working', '확인하고 있습니다', '잠시 기다려 주세요.');
    try {
      if (!file) fail('empty');
      const entry = entries.find(item => item.name === file.name);
      if (!entry) fail('name');
      if (entry.audience !== audience.value) fail('audience');
      mark(step, 'pass');
      if (signed) {
        step = 'trust';
        const proof = signature.files[0], pin = fingerprint.value.trim();
        if (!proof || !proof.size || proof.size > 4096) fail('signature');
        if (!pin) fail('fingerprint');
        const armor = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(await proof.arrayBuffer());
        if (token !== revision) return;
        await verifyDeliverySignature(armor, manifest, pin, '{{NAMESPACE}}');
        if (token !== revision) return;
        mark(step, 'pass');
      }
      step = 'content';
      if (file.size !== entry.size) fail('content');
      if (!globalThis.crypto?.subtle) fail('unsupported');
      const bytes = await file.arrayBuffer();
      if (token !== revision) return;
      const hash = await crypto.subtle.digest('SHA-256', bytes);
      if (token !== revision) return;
      const actual = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('');
      if (bytes.byteLength !== entry.size || actual !== entry.sha256) fail('content');
      mark(step, 'pass');
      get('checked').textContent = entry.name;
      get('hash').textContent = actual;
      get('next-title').textContent = signed ? '파일 사용 안내' : '출처를 확인한 후 진행하세요';
      get('next').textContent = entry.audience === 'student'
        ? '압축을 모두 풀고 Chrome으로 Autograde-Python-Lab.html을 여세요. 연습을 마치면 main.py를 저장하세요.'
        : '새 폴더에 압축을 풀고 Chrome에서 START-HERE.html을 여세요. ‘이 PC에서 Python 점검’으로 시작합니다.';
      get('receipt').hidden = false;
      if (signed) {
        show('success','서명과 파일이 일치합니다','입력한 공개키 지문과 일치하는 키로 서명한 목록에서 확인했습니다.');
      } else {
        show('compared','파일 내용이 일치합니다','배포자 서명은 확인하지 않았습니다. 학교 담당자에게 출처를 확인하세요.');
      }
    } catch (error) {
      if (token !== revision) return;
      mark(step,'fail');
      const code = Object.hasOwn(messages, error?.code) ? error.code : step === 'trust' ? 'signature' : 'read';
      show('failure', ...messages[code]);
    } finally {
      if (token === revision) {
        action.disabled = false;
        if (matchMedia('(max-width:760px)').matches) get('result').scrollIntoView({block:'nearest'});
      }
    }
  }
  for (const input of [audience, artifact, signature, fingerprint]) {
    input.addEventListener('input',clear);
    input.addEventListener('change',clear);
  }
  get('signed').addEventListener('click', () => { if (!signed) changeMode(true); });
  get('rehearsal').addEventListener('click', () => { if (signed) changeMode(false); });
  get('reset').addEventListener('click', () => { changeMode(signed); audience.focus(); });
  action.addEventListener('click',verify);
  window.addEventListener('pageshow',reset);
  window.addEventListener('hashchange',reset);
  reset();
})();
