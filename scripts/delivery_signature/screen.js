(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const manifest = Uint8Array.from(atob('{{MANIFEST}}'), c => c.charCodeAt(0));
  const entries = JSON.parse(new TextDecoder().decode(manifest)).artifacts;
  const sample = {{EXAMPLE}};
  const namespace = '{{NAMESPACE}}';
  const audience = byId('audience'), input = byId('artifact'), action = byId('verify');
  const key = byId('fingerprint'), signature = byId('signature');
  const role = {student:'학생', instructor:'교수자', institution:'전산 담당자'};
  const messages = {
    'empty': ['확인할 파일을 선택하세요','배포받은 원래 파일을 선택한 뒤 다시 확인하세요.'],
    'name': ['배포 목록에 없는 파일입니다','이 버전의 파일인지 확인하세요. 파일명에 (1) 등이 붙었다면 배포 담당자에게 원래 이름을 확인하세요.'],
    'audience': ['수령 대상이 다릅니다','교수자용 파일과 학생용 파일을 구분해 주세요. 확인하려는 파일의 수령 대상을 다시 확인하세요.'],
    'signature': ['배포 목록의 서명을 확인할 수 없습니다','배포 담당자가 제공한 이 버전의 delivery.json.sig 파일을 다시 선택하세요.'],
    'namespace': ['서명 용도가 다릅니다','연습용과 기관 평가용 서명은 서로 바꿔 쓸 수 없습니다. 배포 담당자에게 서명을 확인하세요.'],
    'fingerprint': ['공개키 지문을 확인하세요','학교 전산 담당자에게 별도로 받은 SHA256:으로 시작하는 지문을 정확히 입력하세요.'],
    'unsupported': ['이 브라우저에서는 확인할 수 없습니다','최신 Chrome에서 이 파일을 다시 열거나 전산 담당자에게 터미널 검증을 요청하세요.'],
    'read': ['파일을 읽을 수 없습니다','파일이 이동되었거나 접근 권한이 없을 수 있습니다. 원본을 다시 선택하세요.'],
    'different': ['파일 내용이 다릅니다','파일을 열거나 공유하지 마세요. 배포 담당자에게 원본을 다시 받아 확인하세요.'],
  };
  const steps = ['who', 'trust', 'content'];
  let revision = 0;
  function update(state, title, note) {
    byId('result').dataset.state = state;
    byId('headline').textContent = title;
    byId('explain').textContent = note;
    action.disabled = state === 'working';
  }
  function mark(id, state) {
    const item = byId(id);
    item.dataset.state = state;
    item.querySelector('strong').textContent = {idle:'대기',pass:'일치',fail:'확인 필요'}[state];
  }
  function clear() {
    revision++;
    byId('receipt').hidden = true;
    byId('hash').textContent = byId('checked').textContent = '';
    for (const step of steps) mark(step,'idle');
    byId('hint').textContent = {
      student:'실습 자료 HTML 또는 Ubuntu 학생용 ZIP을 선택하세요.',
      instructor:'교수자 시연 ZIP에는 정답이 포함되어 있습니다. 학생과 공유하지 마세요.',
      institution:'기관 설치 평가판 또는 설치 점검 ZIP을 선택하세요.',
    }[audience.value];
    update('idle', input.files.length ? '확인할 준비가 됐습니다' : '파일을 선택하세요',
           '이 브라우저 안에서만 파일을 읽습니다. 서버로 전송하지 않습니다.');
  }
  function fail(code) { throw Object.assign(new Error(code), {code}); }
  async function digest(data) {
    const hash = await crypto.subtle.digest('SHA-256',data);
    return Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('');
  }
  async function verify(file, example = false) {
    clear();
    const token = revision;
    let step = 'who';
    update('working','파일을 확인하고 있습니다','확인이 끝날 때까지 기다려 주세요.');
    try {
      if (!file) fail('empty');
      const entry = entries.find(e=>e.name === file.name);
      if (!entry) fail('name');
      if (entry.audience !== audience.value) fail('audience');
      mark(step,'pass');
      step = 'trust';
      const fp = sample ? sample.pin : key.value.trim();
      if (!fp) fail('fingerprint');
      const proof = signature?.files[0];
      if (!sample && (!proof || !proof.size || proof.size > 4096)) fail('signature');
      const armor = sample ? sample.proof :
        new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await proof.arrayBuffer());
      if (token !== revision) return;
      await verifyDeliverySignature(armor,manifest,fp,namespace);
      if (token !== revision) return;
      mark(step,'pass');
      step = 'content';
      if (entry.size !== file.size) fail('different');
      const size = 8 * 1024 * 1024;
      const hashes = entry.chunks || [entry.sha256];
      if (entry.chunks && hashes.length !== Math.ceil(entry.size / size)) fail('different');
      for (let i = 0; i < hashes.length; i++) {
        if (token !== revision) return;
        if (hashes.length > 1) {
          byId('explain').textContent = '파일 대조 중 · ' + (i + 1) + ' / ' + hashes.length;
        }
        const segment = entry.chunks ? file.slice(i * size,(i + 1) * size) : file;
        const data = await segment.arrayBuffer();
        if (data.byteLength !== segment.size || await digest(data) !== hashes[i]) fail('different');
      }
      if (token !== revision) return;
      mark(step,'pass');
      byId('checked').textContent = role[entry.audience] + ' · ' + entry.release + ' · ' + entry.name;
      byId('hash').textContent = entry.sha256;
      byId('receipt').hidden = false;
      update('success', sample ? '연습용 서명과 파일이 일치합니다' : '배포자 서명과 파일이 일치합니다',
             sample ? (example ? '내장 예제' : '선택한 파일') + '를 연습용 키로 대조했습니다. 실제 배포자 인증에는 사용할 수 없습니다.'
                    : '입력한 지문과 일치하는 키로 서명한 목록에서 파일을 확인했습니다. 기관의 배포 승인 상태는 별도로 확인하세요.');
    } catch (err) {
      if (token !== revision) return;
      mark(step,'fail');
      const code = Object.hasOwn(messages,err?.code) ? err.code : (step === 'trust' ? 'signature' : 'read');
      if (example && code === 'different') {
        update('failure','변경된 예제를 찾았습니다','파일명과 용량은 같지만 내용이 한 바이트 바뀌었습니다. 이 경우 원본을 다시 받아야 합니다.');
      } else {
        update('failure',...messages[code]);
      }
    } finally {
      if (token === revision && matchMedia('(max-width:760px)').matches) {
        byId('result').scrollIntoView({block:'nearest'});
      }
    }
  }
  for (const control of [audience,input,key,signature].filter(Boolean)) {
    control.addEventListener('input',clear);
    control.addEventListener('change',clear);
  }
  action.addEventListener('click',()=>verify(input.files[0]));
  function reset() {
    for (const field of [input,key,signature].filter(Boolean)) field.value='';
    audience.value=sample ? 'student' : 'instructor';
    clear();
  }
  byId('reset').addEventListener('click',()=>{ reset(); audience.focus(); });
  if (sample) {
    for (const id of ['sample-good','sample-bad']) {
      byId(id).addEventListener('click',()=>{
        reset();
        const bytes=Uint8Array.from(atob(sample.source),c=>c.charCodeAt(0));
        if (id==='sample-bad') bytes[bytes.length-1]^=1;
        verify(new File([bytes],'Signal-Practice.html'),true);
      });
    }
  }
  window.addEventListener('pageshow',reset);
  reset();
})();
