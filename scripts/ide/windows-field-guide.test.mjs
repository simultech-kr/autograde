import assert from 'node:assert/strict';
import test from 'node:test';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawnSync } from 'node:child_process';
import { guide, saveReport } from './windows-field-guide.mjs';
import { fieldIssues, fieldPassed, fieldStages, validReport } from './windows-field-model.mjs';
import { bundleSeatCheck } from './package-windows-classroom-check.mjs';

const metadata = JSON.parse(fs.readFileSync(new URL('../../extensions/vscode/package.json', import.meta.url)));
const kit = {revision:'R10.49.104', extension:metadata.version};
const addresses = {portal:'https://institution.example:20010', api:'https://institution.example:20000'};
// SHA-256 of the uppercase round and the two canonical ASCII origins, joined by LF, no final LF.
const target = 'dafae29962e30274e89a30e5e1cda00a82d73b0c909eb79a03068ff0bb77458e';
const codes = {seat:'ok', python:'ok', portal:'ok', api:'ok'};
const current = Date.now();
const prior = {schema:'autograde.ide-seat.v2', ...kit, platform:'windows-native', round:'FDABCE', target,
  seat:41, started:current - 9, finished:current, before:codes, submitted:true, faculty:true,
  between:codes, isolated:true, after:codes};
const base = {...prior, schema:'autograde.ide-seat.v3', approved:true, normalRestore:true, checkpoint:true,
  interrupted:true, freshStart:true, restart:codes, secondIsolation:true, postB:codes, restored:true, final:codes};
const pass = ['Y','fdabce','041',...Array(10).fill('Y'),'Y'];
const valid = (r, now=current) => validReport(r, kit.extension, kit.revision, now);
function fixture(t) {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'seat-guide-')));
  t.after(() => fs.rmSync(dir,{recursive:true,force:true}));
  return dir;
}
async function simulate(answers, {overrides={}, failedStage=0, failKey='seat', failCode='session_pending',
  route=addresses, expected=addresses, platform='win32'} = {}) {
  const queue = answers.slice(), lines = [];
  let saved, calls=0;
  const status = await guide(kit, {
    host:{platform}, load:() => ({manifest:{extensionVersion:kit.extension},defaults:{
      'autograde.studentPortalBaseUrl':route.portal, 'autograde.serviceBaseUrl':route.api}}),
    ask: async prompt => {lines.push(prompt);assert.ok(queue.length,'unexpected question');return queue.shift();},
    write: text => lines.push(text),
    check: async urls => {
      assert.deepEqual(urls,expected);
      calls++;
      const checks={};
      for (const key of Object.keys(codes)) {
        const ok=calls!==failedStage || key!==failKey;
        checks[key]={ok,code:ok?'ok':failCode,detail:'diagnostic',action:'recover',token:'must-not-export'};
      }
      return {platform:platform==='linux'?'wsl2':'windows-native',checks};
    },
    now:() => current,save:r=>{saved=r;return 'example.json';},
    ...overrides,
  });
  assert.deepEqual(queue,[]);
  return {status,saved,calls,log:lines.join('\n')};
}
for (const platform of ['win32','linux']) {
  test(platform + ' blocks mixed institution packages before prompting or contacting a server', async () => {
    const {status,saved,calls,log} = await simulate([], {platform, overrides:{load() {
      throw Object.assign(new Error('private data'), {code: 'institution_settings_invalid'});
    }}});
    assert.equal(status, 1);
    assert.equal(calls, 0);
    assert.equal(saved, undefined);
    assert.match(log, /기관 서버 설정/);
    assert.doesNotMatch(log, /private data|https:/);
  });
  test(platform + ' records six clean checks and ten operator observations separately', async () => {
    const {status,saved,calls,log} = await simulate(['y','xx','fdabce','0','121','4.1','041','yes',...pass.slice(3)],{platform});
    assert.equal(calls,6); assert.equal(status,0);
    assert.deepEqual(saved,{...base,platform:platform==='linux'?'wsl2':'windows-native',started:current});
    assert.ok(valid(saved) && fieldPassed(saved));
    assert.deepEqual(fieldIssues(saved),[]);
    assert.match(log,/60점 → 100점 → 60점.*세 번 제출/);
    assert.match(log,/학생 화면에서 최신 60점·이전 최고 100점/);
    assert.match(log,/교수자 화면의 마지막 접수번호.*학생 화면.*최신 60점·이전 최고 100점/);
    assert.ok(log.indexOf('교수자 화면의 마지막 접수번호') < log.indexOf('A 종료 후'));
    assert.match(log,/A1 주석이 복원.*A2가 새 버전.*비정상 종료를 직접 확인.*첫 재시작.*B에게 A의.*A2가 복원/s);
    assert.equal(log.includes('다음 시작 시 정리 정책'),platform==='win32');
    for (const suffix of ['A1','A2']) {
      const value = suffix + '-FDABCE-41-' + current;
      assert.equal(log.split(value).length,3);
      assert.equal(JSON.stringify(saved).includes(value),false);
    }
    assert.doesNotMatch(JSON.stringify(saved),/https:|example|diagnostic|token|recover|must-not-export|receipt|score/);
  });
}
test('the target binds the exact round, portal and API after serviceOrigin normalization', async () => {
  const variants = [
    ['fdabce',{portal:'HTTPS://INSTITUTION.example:20010/',api:addresses.api+'/'},addresses,target],
    ['abcdef',addresses,addresses,'ff3e0ff471b9ea416d471d65282aca67de85dc9b90431014676bf23dab14dee5'],
    ['fdabce',{...addresses,portal:'https://Institution.Example:443/'},{...addresses,portal:'https://institution.example'},
      '2ce932dd618d1a45407be366238dd335ed4ce66236f0c0fa7a2fa67c4d4feaea'],
    ['fdabce',{...addresses,api:'https://institution.example:20100'},{...addresses,api:'https://institution.example:20100'},
      '0679ae6772e9bd8eb1e4a55d881216a4af936f092baa6b9d7771b4a701947c60'],
  ];
  for (const [round,route,expected,pin] of variants) {
    const {saved} = await simulate(['Y',round,...pass.slice(2)], {route,expected});
    assert.equal(saved.target,pin);
    assert.doesNotMatch(JSON.stringify(saved),/institution|https/);
  }
});
test('invalid or unconfirmed origins cannot contact any service or leak a malformed address', async () => {
  for (const api of ['http://private.example','https://user:secret@private.example','https://private.example/?auth=secret',null]) {
    const result = await simulate([], {route:{...addresses,api}});
    assert.equal(result.status,1);
    assert.equal(result.calls,0);
    assert.doesNotMatch(result.log,/private|secret/);
  }
  assert.equal((await simulate(['n'])).calls,0);
  const same = await simulate([], {route:{portal:'https://a.example:443/',api:'https://A.EXAMPLE'}});
  assert.equal(same.status,1);assert.equal(same.calls,0);
  assert.equal((await simulate([], {overrides:{load:()=>{throw Error('sensitive');}}})).calls,0);
  assert.equal((await simulate([], {overrides:{load:()=>({manifest:{extensionVersion:'0.5.37'}})}})).calls,0);
  assert.equal((await simulate([], {platform:'darwin'})).calls,0);
});
test('short mode and an explicit no to saving never write handoff records', async () => {
  for (const [answers,calls] of [[['y',''],1],[[...pass.slice(0,-1),'N'],6]]) {
    const result = await simulate(answers);
    assert.equal(result.status,0);assert.equal(result.calls,calls);
    assert.equal(result.saved,undefined);
  }
  assert.equal((await simulate(['y',''],{failedStage:1})).status,2);
  const failedSave = await simulate(pass,{overrides:{save:()=>{throw Error('private path');}}});
  assert.equal(failedSave.status,1);assert.doesNotMatch(failedSave.log,/private path/);
});
for (const [index,phase] of fieldStages.entries()) {
  test('a failed ' + phase + ' stops before the next activity, preserving only the safe receipt', async () => {
    const priorStages = fieldStages.slice(0,index);
    const manual = priorStages.filter(key => base[key] === true).length;
    const isCheck = base[phase] === codes;
    const calls = index - manual + Number(isCheck);
    const answers = [...Array(manual).fill('y'),...(isCheck?[]:['n']),'y'];
    const result = await simulate(['Y','FDABCE','41',...answers],{failedStage:isCheck?calls:0});
    assert.equal(result.calls,calls);
    assert.equal(result.status,2);
    assert.ok(valid(result.saved) && !fieldPassed(result.saved));
    assert.equal(fieldIssues(result.saved).length,1);
    for (const key of fieldStages.slice(index+1)) assert.equal(result.saved[key],null);
    if (phase==='approved') assert.doesNotMatch(result.log,/모의 학생 A/);
    if (phase==='checkpoint') assert.doesNotMatch(result.log,/종료한 상황을 재현/);
    if (phase==='freshStart') assert.doesNotMatch(result.log,/B의 새 코드/);
    if (phase==='submitted') {
      assert.equal(result.saved.faculty,null);
      assert.doesNotMatch(result.log,/교수자 화면의 마지막 접수번호/);
    }
    if (phase==='faculty') {
      assert.equal(result.saved.submitted,true);
      assert.equal(result.saved.faculty,false);
      assert.equal(result.saved.between,null);
      assert.equal(result.saved.isolated,null);
      assert.doesNotMatch(result.log,/모의 학생 B/);
      assert.match(fieldIssues(result.saved)[0],/교수자.*접수번호.*최신 60점·이전 최고 100점/);
    }
    if (phase==='between') {
      assert.equal(result.saved.isolated,null);
      assert.doesNotMatch(result.log,/모의 학생 B/);
      assert.match(fieldIssues(result.saved)[0],/session_pending/);
    }
  });
}
test('an empty faculty answer stops before turnover and cannot count as a pass', async () => {
  const result = await simulate(['y','FDABCE','41','y','y','','y']);
  assert.equal(result.status,2);
  assert.equal(result.calls,1);
  assert.equal(result.saved.faculty,false);
  assert.ok(valid(result.saved) && !fieldPassed(result.saved));
  assert.doesNotMatch(result.log,/A 종료 후|모의 학생 B/);
});
test('v2, relabeled v2 and missing or false v3 observations never pass', async () => {
  for (const record of [prior, {...prior,schema:base.schema}, {...base,schema:prior.schema}]) {
    assert.equal(valid(record),false);
    assert.equal(fieldPassed(record),false);
  }
  for (const key of fieldStages) {
    const partial = {...base};
    delete partial[key];
    assert.equal(valid(partial),false);
    assert.equal(fieldPassed(partial),false);
  }
  const blank = await simulate([...pass.slice(0,9),'','y']);
  assert.equal(blank.status,2);
  assert.equal(blank.saved.interrupted,false);
  assert.equal(blank.saved.freshStart,null);
});
test('rejects invalid chronology, mixed targets, hidden payload, unsupported status and future receipts', () => {
  assert.ok(valid(base));
  for (const patch of [{extension:'0.5.39'},{revision:'R8.5'},{student:'secret'},{seat:121},{seat:'41'},
    {schema:'autograde.ide-seat.v1'}, {target:addresses.api}, {target:target.toUpperCase()}, {target:target.slice(1)},
    {target:target+'a'}, {target:[target]}, {target:null}, {faculty:'Y'}, {faculty:null}, {faculty:false},
    {started:current-28800000},{finished:current+120001},{started:current+1},{platform:'win32'},
    {before:{...codes,student:'user'}},{after:{...codes,python:'tls_error'}},{after:{...codes,api:'secret'}},
    {submitted:false},{isolated:false},{round:'123456'},{between:{...codes,seat:'session_pending'}},{after:null}]) {
    assert.equal(valid({...base,...patch}),false);
  }
  const {target:ignored, faculty, ...legacy} = base;
  assert.equal(valid(legacy), false);
  assert.equal(valid({...legacy,faculty}), false);
  assert.equal(valid({...legacy,target}), false);
  assert.equal(fieldPassed(legacy), false);
});
test('fresh files in the selected home cannot overwrite a previous receipt', t => {
  const home=fixture(t);
  const name=saveReport(base,home,kit.extension,kit.revision);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(home,name))),base);
  assert.throws(()=>saveReport(base,home,kit.extension,kit.revision),/EEXIST/);
  assert.throws(()=>saveReport({...base,round:'../bad'},home,kit.extension,kit.revision),/invalid/);
  assert.deepEqual(fs.readdirSync(home),[name]);
});
test('the packaged WSL launcher uses the bundled runtime with literal paths even when moved', {
  skip: process.platform==='win32' && 'Runs in the WSL Linux build',
}, t => {
  const root=path.join(fixture(t),'학기 1 & #2 $(false)');
  const target=path.join(root,'windows-check');
  bundleSeatCheck(root,{platform:'linux',extensionVersion:kit.extension});
  const bin=path.join(root,'runtime/bin/node'),script=path.join(target,'Start-WSL.sh');
  for (const name of ['wsl-package.json','bin/autograde-ide','runtime/bin/node']) {
    const f=path.join(root,name);
    fs.mkdirSync(path.dirname(f),{recursive:true});
    fs.writeFileSync(f,'',{mode:0o700});
  }
  fs.writeFileSync(bin,'#!/bin/sh\nprintf "%s\\n" "$@" "$NODE_OPTIONS"\nexit 2\n');
  const p=spawnSync('bash',[script],{encoding:'utf8',cwd:os.tmpdir(),env:{...process.env,NODE_OPTIONS:'not-valid'}});
  assert.equal(p.status,2);
  assert.deepEqual(p.stdout.split('\n'),['--use-system-ca',path.join(target,'Check.mjs'),'--guide','','']);
});
