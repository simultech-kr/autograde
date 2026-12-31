// Supervised acceptance only. Export check codes, staff observations and a
// round-specific target fingerprint. Never collect account or receipt numbers.
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createInterface } from 'node:readline/promises';
import { serviceOrigin } from './check-ubuntu-classroom.mjs';
import { checkWindowsClassroom, installed } from './check-windows-classroom.mjs';
import { fieldPassed, fieldSchema, fieldStages, validReport } from './windows-field-model.mjs';

const services = {seat: '실습 공간', python: '내장 Python', portal: '학생 포털', api: '채점 API'};
const confirm = async (ask, label) => {
  for (;;) {
    const answer = (await ask(label + ' [Y 예 / N 아니요] ')).trim().toUpperCase();
    if (answer === 'Y') return true;
    if (answer === 'N' || !answer) return false;
  }
};

export function saveReport(report, home, version, revision) {
  if (!validReport(report, version, revision)) throw new Error('invalid');
  const name = 'Autograde-v3-' + report.round + '-' + report.platform + '-' + report.seat + '-' + report.finished + '.json';
  const directory = fs.realpathSync(home);
  if (!fs.lstatSync(directory).isDirectory()) throw new Error('folder');
  fs.writeFileSync(path.join(directory, name), JSON.stringify(report) + '\n', { flag: 'wx', mode: 0o600 });
  return name;
}

export async function guide({ extension, revision }, {
  ask, write = console.log, host = process, load = installed, check = checkWindowsClassroom,
  save = saveReport, now = Date.now, home = os.homedir,
}) {
  const platform = {win32: 'windows-native', linux: 'wsl2'}[host.platform];
  if (!platform) {
    write('학생이 사용할 Windows 네이티브 또는 WSL2 IDE에서 실행하세요.');
    return 1;
  }
  write('Autograde   /   실습실 점검   ' + revision + '   ·   ' + extension + '   ·   ' + platform);
  write('전산 담당자용입니다. 모의 계정만 사용하세요. 이 창에 학번·비밀번호·수령 코드·접수번호를 입력하지 마세요.');
  let bundle;
  try { bundle = load(host); } catch (error) {
    if (error?.code === 'institution_settings_invalid') {
      write('기관 서버 설정과 설치본이 일치하는지 확인할 수 없어 연결을 중단했습니다. 같은 기관의 승인된 전체 설치본을 새 폴더에 설치하세요.');
      return 1;
    }
  }
  if (!bundle || bundle.manifest.extensionVersion !== extension) {
    write('설치 폴더와 점검 도구의 버전을 확인하세요. WSL2는 일반 계정과 Linux 저장소를 사용하세요.');
    return 1;
  }
  const portal = serviceOrigin(bundle.defaults?.['autograde.studentPortalBaseUrl']);
  const api = serviceOrigin(bundle.defaults?.['autograde.serviceBaseUrl']);
  if (!portal || !api) {
    write('설치본의 포털·채점 API 기본 HTTPS 주소를 확인할 수 없습니다. 기관용 설정을 확인하세요.');
    return 1;
  }
  if (portal === api) {
    write('학생 포털과 채점 API의 호스트 또는 포트가 달라야 합니다. 기관용 설정을 확인하세요.');
    return 1;
  }
  write('학생 포털  ' + portal + '\n채점 API   ' + api);
  write('승인한 기관 주소에만 연결하세요. 공개 상태 경로 세 곳을 조회하며 로그인을 요청하지 않습니다.');
  if (!await confirm(ask, '두 주소가 맞습니까?')) {
    write('서버에 연결하지 않고 점검을 중단했습니다.');
    return 1;
  }
  write('\n간단히 준비 상태만 확인하려면 Enter를 누르세요.');
  write('두 모의 계정으로 좌석 교대를 시험하려면 담당자 PC의 RESULTS.html에서 만든 회차를 입력하세요.');
  let round, seat;
  do {
    round = (await ask('점검 회차 (영문 6자 또는 Enter)  ')).trim().toUpperCase();
    if (round && !/^[A-Z]{6}$/.test(round)) write('RESULTS.html에 표시된 영문 여섯 글자를 입력하세요.');
  } while (round && !/^[A-Z]{6}$/.test(round));
  if (round) {
    do {
      const input = (await ask('점검용 좌석 번호 (1~120)  ')).trim();
      seat = /^[0-9]{1,3}$/.test(input) ? Number(input) : 0;
    } while (seat < 1 || seat > 120);
  }
  // serviceOrigin returns the URL's ASCII origin, including non-default ports.
  const target = round ? createHash('sha256').update([round, portal, api].join('\n'), 'ascii').digest('hex') : null;
  const row = {schema:fieldSchema, revision, extension, platform, round, target, seat, started:now(),
    finished:null, ...Object.fromEntries(fieldStages.map(stage => [stage, null]))};
  // A previous exercise with the same synthetic users must not satisfy this run.
  const marker = round + '-' + seat + '-' + row.started;
  const deferred = platform === 'windows-native'
    ? '다음 시작 시 정리 정책이라면 저장을 확인하고 IDE를 한 번 더 열어 로그인 없이 종료하세요.' : '';

  async function probe(stage, label) {
    write('\n' + label + '   ·   내장 Python을 실행하고 서버 연결과 실습 공간을 확인합니다.');
    const result = await check({portal, api});
    if (result.platform !== platform || !result.checks) throw new Error('platform');
    const codes = {};
    for (const [key, title] of Object.entries(services)) {
      const item = result.checks[key];
      if (item.ok !== (item.code === 'ok')) throw new Error('check');
      codes[key] = item.code;
      write((item.ok ? '  통과   ' : '  조치   ') + title + '   ' + item.detail);
      if (!item.ok) write('         ' + item.code + ' · ' + item.action);
    }
    row[stage] = codes;
    return Object.values(codes).every(code => code === 'ok');
  }

  const good = await probe('before', '시작 전');
  if (!round) {
    write(good ? '\n사전 점검 4개 통과 · 실제 제출과 좌석 교대는 확인하지 않았습니다.' :
      '\n사전 점검 실패 · 문제를 해결한 뒤 다시 점검하세요.');
    return good ? 0 : 2;
  }
  if (good) {
    write('v3 · 실제 학생·운영 수업은 사용하지 마세요. 담당자가 승인된 범위에서만 직접 IDE 중단을 모의합니다. 이 도구는 프로세스를 종료하지 않습니다.');
    row.approved = await confirm(ask, '전용 시험 좌석·모의 계정 두 개와 중단 시험 승인을 확인했습니까?');
  }
  if (row.approved) {
    write('\n1 / 6   모의 학생 A');
    write('공식 실행기로 IDE를 열고 시험 과제를 받으세요. 채점 결과를 매번 확인하면서 60점 → 100점 → 60점 순으로 세 번 제출하세요.');
    write('학생의 내 점수에서 마지막 접수번호와 두 점수를 확인하세요. 담당자 PC의 교수자 화면과 직접 대조하세요.');
    write('제출 후 소스에 시험용 주석 A1-' + marker + '을 추가해 저장하세요. 다시 제출하지 말고 서버 보관 버전이 갱신되면 공용 실습을 종료하고 학생 웹에서 로그아웃하세요.');
    write('별도 저장한 다운로드·내보내기 사본과 클립보드도 점검하세요. 종료 후 정리가 끝나면 답하세요.');
    if (deferred) write(deferred);
    row.submitted = await confirm(ask, '세 번 제출한 A의 학생 화면에서 최신 60점·이전 최고 100점과 A1 서버 저장을 확인하고 종료했습니까?');
  }
  if (row.submitted) {
    write('\n2 / 6   교수자 화면 대조');
    write('담당자 PC의 최근 제출 결과 확인에서 A의 같은 과제를 대조한 결과를 답하세요. 학생 PC에 교수자로 로그인하지 마세요.');
    row.faculty = await confirm(ask, '교수자 화면의 마지막 접수번호가 학생 화면과 같고 최신 60점·이전 최고 100점이 맞습니까?');
  }
  if (row.faculty && await probe('between', 'A 종료 후')) {
    write('\n3 / 6   모의 학생 B');
    write('같은 좌석에서 IDE와 학생 웹을 다시 여세요. A의 로그인·소스·자료가 보이면 B로 로그인하지 마세요.');
    write('A의 흔적이 없으면 B로 실습을 수령하고 본인 자료만 보이는지 확인하세요. 공용 실습 종료와 웹 로그아웃까지 마치세요.');
    if (deferred) write(deferred);
    row.isolated = await confirm(ask, 'A의 정보가 보이지 않고 B의 수령과 종료를 확인했습니까?');
  }
  if (row.isolated && await probe('after', 'B 종료 후')) {
    write('\n4 / 6   정상 교대 후 A 복원');
    write('이전 로그인·파일이 보이면 중지하세요. A의 새 코드로 같은 과제를 받고 ‘서버 작업 저장본 복원’에서 A1 버전을 새 폴더에 복원하세요.');
    row.normalRestore = await confirm(ask, 'A1 주석이 복원되고 B의 정보가 보이지 않습니까? 대조할 값은 A1-' + marker + '입니다.');
  }
  if (row.normalRestore) {
    write('복원한 폴더에서 주석을 A2-' + marker + '로 변경해 저장하고 제출하지 마세요. 서버 보관 버전이 갱신될 때까지 기다리세요. 학생 웹에서 로그아웃하고 클립보드를 비우세요.');
    row.checkpoint = await confirm(ask, 'A2가 새 버전으로 서버에 저장된 것을 확인했습니까?');
  }
  if (row.checkpoint) {
    write('담당자가 기관의 승인 절차에 따라 시험용 IDE만 비정상 종료한 상황을 재현합니다. PC와 WSL 전체를 중지하지 마세요.');
    row.interrupted = await confirm(ask, 'A2 저장 후 시험용 IDE의 비정상 종료를 직접 확인했습니까?');
  }
  if (row.interrupted) {
    write('\n5 / 6   중단 후 좌석 교대');
    write('공식 실행기로 다시 시작하세요. 이전 로그인·코드·자료가 보이거나 정리가 막히면 즉시 중지하세요. 로그인 없이 종료하세요.');
    row.freshStart = await confirm(ask, '첫 재시작에서 정리가 완료되고 A의 정보가 보이지 않았습니까?');
  }
  if (row.freshStart && await probe('restart', '중단 후 첫 재시작')) {
    write('같은 좌석에서 B의 새 코드로 다시 수령하세요. 본인 자료만 확인하고 공용 실습 종료와 웹 로그아웃을 마치세요.');
    if (deferred) write(deferred);
    row.secondIsolation = await confirm(ask, 'B에게 A의 로그인·자료·저장본이 보이지 않고 수령과 종료가 되었습니까?');
  }
  if (row.secondIsolation && await probe('postB', '교대 재확인 후')) {
    write('\n6 / 6   중단 전 서버 저장본 복원');
    write('B의 흔적이 없을 때만 A의 새 코드로 같은 과제를 수령하세요. 서버에서 A2 버전을 새 폴더로 복원하세요. 확인 후 공용 실습을 종료하고 웹에서 로그아웃하세요.');
    if (deferred) write(deferred);
    row.restored = await confirm(ask, 'A2가 복원되고 B의 자료가 없으며 종료까지 마쳤습니까? 대조할 값은 A2-' + marker + '입니다.');
  }
  if (row.restored) await probe('final', '복원·종료 후');
  row.finished = now();
  if (!validReport(row, extension, revision, now())) {
    write('점검 시각이나 항목이 올바르지 않습니다. 새 회차로 다시 시작하세요.');
    return 1;
  }
  const ok = fieldPassed(row);
  write(ok ? '\n좌석 교대 확인 · 자동 검사와 담당자 응답을 기록했습니다.' :
    '\n좌석 배정 보류 · 확인되지 않은 단계가 있습니다. 담당자가 점검하기 전에 좌석을 넘기지 마세요.');
  write('점검 회차·좌석 번호, 버전·환경, 시작·종료 시각, 상태 코드, 담당자 응답과 회차별 주소 지문을 저장합니다.');
  write('서버 주소 원문과 계정, 접수번호, 점수는 저장하지 않습니다.');
  write('서버로 보내지 않습니다. 파일을 담당자에게 전달한 후 공용 PC에서 사본을 정리하세요.');
  if (await confirm(ask, '결과 JSON을 현재 사용자의 홈 폴더에 저장할까요?')) {
    try {
      const name = save(row, home(), extension, revision);
      write('저장 완료   ' + name + '\n담당자 PC의 RESULTS.html에 이 파일을 넣으세요.');
    } catch {
      write('결과를 저장할 수 없습니다. 홈 폴더의 쓰기 권한과 기존 파일을 확인한 뒤 다시 점검하세요.');
      return 1;
    }
  }
  return ok ? 0 : 2;
}

export async function runGuide(kit) {
  if (!process.stdin.isTTY || !process.stdout.isTTY) {
    console.error('회차 점검은 별도 터미널에서 직접 실행하세요. 자동 점검에는 --json 옵션을 사용하세요.');
    return 1;
  }
  const rl = createInterface({input:process.stdin, output:process.stdout});
  rl.on('SIGINT', () => { rl.close(); process.exitCode = 1; });
  try {
    return await guide(kit, {ask: prompt => rl.question(prompt)});
  } finally { rl.close(); }
}
