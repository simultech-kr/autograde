import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkSeatDirectory, checkWindowsClassroom, main } from './check-windows-classroom.mjs';
import { institutionProfileSha256 } from '../../ide/code-oss/institution-endpoint.mjs';
import { cleanupSharedSession, prepareSharedSession, sharedSessionLayout }
  from '../../ide/code-oss/shared-session.mjs';

const script = fileURLToPath(new URL('./check-windows-classroom.mjs', import.meta.url));
const checkout = fileURLToPath(new URL('../../', import.meta.url));
const source = path.join(checkout, 'extensions/vscode');
const runner = path.join(source, 'out/localPractice.js');
const compiled = { skip: !fs.existsSync(runner) && 'Compile the VS Code extension first' };
const addresses = { portal: 'https://private-seat.example:20010', api: 'https://private-seat.example:20000' };
const service = async (kind, target) => ({ ok: true, code: 'ok', detail: '정상', action: '', kind, target });
const uid = process.getuid?.() || 1501;
const sid = 'S-1-5-21-1111';
const profileProbe = { systemRoot: 'C:\\Windows', run: () => ({status: 0, stdout: sid + '\r\n'}) };
const nativeSeat = (base, profile = profileProbe) => checkSeatDirectory(base, true, undefined, profile);

function temp(t) {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'private-seat-')));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}
function write(root, name, data = '') {
  const dest = path.join(root, name);
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.writeFileSync(dest, data, { mode: 0o700 });
  return dest;
}
function fixture(t, native) {
  const base = temp(t);
  const root = path.join(base, '수업 IDE');
  const arch = 'x64', platform = native ? 'win32' : 'linux';
  const pkg = JSON.parse(fs.readFileSync(path.join(source, 'package.json')));
  const manifest = {
    schema: 1, platform, arch, lifecycle: 'shared', policy: 'standard', version: '1.143.0',
    extensionVersion: pkg.version, nodeVersion: process.versions.node, upstreamCommit: 'a'.repeat(40),
    node: native ? 'runtime/node.exe' : 'runtime/bin/node', editorRoot: 'editor/app',
    executable: native ? 'editor/electron/Autograde IDE.exe' : 'editor/electron/autograde-ide',
    approvedBuiltins: ['autograde', 'autograde-ide-profile'],
  };
  const manifestPath = write(root, native ? 'windows-package.json' : 'wsl-package.json', JSON.stringify(manifest));
  const execPath = write(root, manifest.node);
  write(root, manifest.executable);
  write(root, 'autograde/runtime-settings.json', JSON.stringify({
    'autograde.studentPortalBaseUrl': addresses.portal,
    'autograde.serviceBaseUrl': addresses.api,
  }));
  write(root, 'editor/app/out/main.js');
  write(root, native ? 'Autograde IDE.exe' : 'bin/autograde-ide');
  for (const name of [native ? 'windows-native-bootstrap.mjs' : 'wsl-launcher.mjs', 'institution-endpoint.mjs']) {
    write(root, 'autograde/' + name, fs.readFileSync(path.join(checkout, 'ide/code-oss', name)));
  }
  const extension = 'editor/app/extensions/autograde/';
  write(root, extension + 'package.json', JSON.stringify(pkg));
  write(root, extension + 'resources/local-practice-worker.mjs', fs.readFileSync(path.join(source, 'resources/local-practice-worker.mjs')));
  write(root, extension + 'resources/local-python/runtime.json', fs.readFileSync(path.join(source, 'resources/local-python/runtime.json')));
  write(root, extension + 'out/localPractice.js', fs.existsSync(runner) ? fs.readFileSync(runner) : '');
  if (fs.existsSync(runner)) write(root, extension + 'out/practiceExamples.js',
    fs.readFileSync(path.join(source, 'out/practiceExamples.js')));
  write(root, 'autograde/check-python.mjs', fs.readFileSync(path.join(checkout, 'ide/code-oss/windows/check-python.mjs')));
  write(root, 'autograde/local-practice-assets.mjs', fs.readFileSync(path.join(source, 'scripts/local-practice-assets.mjs')));
  const host = {
    platform, arch, versions: process.versions, execPath, env: {LOCALAPPDATA:base}, profileProbe,
    statfs: () => ({type:0xef53}), sandbox:{sandbox:'user-namespace'},
    wsl:{platform, uid, release:'6.6-microsoft-standard-WSL2', env:{DISPLAY:':0', WSL_DISTRO_NAME:'private-seat'},
      socketExists: file => file === '/tmp/.X11-unix/X0'},
  };
  const receipt = {ok:true, package:native ? 'windows-native' : 'wsl', check:'local-python',
    arch, extension:pkg.version, python:'3.12.12', stdin:true, siblingImport:true, unicode:true, freshRun:true, practiceExamples:true,
    extra:'private-seat'};
  const calls = [];
  const spawn = (...args) => {
    calls.push(args);
    return {status:0, stdout:JSON.stringify(receipt), stderr:'private-seat'};
  };
  const run = (overrides = {}) => checkWindowsClassroom(addresses, {host, service, spawn, linuxTemp:base, ...overrides});
  return {base, root, manifestPath, manifest, host, calls, receipt, spawn, run};
}

for (const native of [true,false]) {
  const target = native ? 'native' : 'WSL2';
  test(target + ' blocks mixed institution packages without running Python or probing any origin', compiled, async t => {
    const f = fixture(t,native), requests = [], profile = {schema:'autograde.ide-institution.v1', institutionId:'classroom',
      apiUrl:addresses.api, portalUrl:addresses.portal};
    const pin = institutionProfileSha256(profile);
    const trusted = {institutionId:profile.institutionId, displayName:profile.institutionId, apiUrl:addresses.api, portalUrl:addresses.portal};
    const defaults = {'autograde.serviceBaseUrl':addresses.api, 'autograde.studentPortalBaseUrl':addresses.portal,
      'autograde.discovery.enabled':true, 'autograde.discovery.trustedServers':[trusted]};
    const run = () => f.run({service:(kind,value) => { requests.push(kind); return service(kind,value); }});
    const rejected = async () => {
      const result = await run();
      assert.equal(result.ok,false);
      assert.equal(result.checks.seat.code,'package');
      assert.equal(result.checks.python.code,'not_run');
      assert.match(result.checks.seat.detail,/기관/);
      assert.doesNotMatch(JSON.stringify(result),/private-seat|https:|classroom/);
      assert.deepEqual(requests,[]);
      assert.equal(f.calls.length,0);
    };
    fs.writeFileSync(f.manifestPath,JSON.stringify({...f.manifest, institutionProfileSha256:pin}));
    await rejected();
    write(f.root,'autograde/institution-profile.json',JSON.stringify(profile));
    await rejected();
    write(f.root,'autograde/runtime-settings.json',JSON.stringify({...defaults, 'autograde.serviceBaseUrl':'https://elsewhere.example'}));
    await rejected();
    write(f.root,'autograde/runtime-settings.json',JSON.stringify(defaults));
    assert.equal((await run()).ok,true);
    assert.deepEqual(requests,['portal','api','ideApi']);
    assert.equal(f.calls.length,1);
  });
  test(target + ' standalone check rejects stale launcher or validator code before any network attempt', async t => {
    const f = fixture(t,native), calls = [];
    const run = () => f.run({service:async () => calls.push('network')});
    for (const name of [native ? 'windows-native-bootstrap.mjs' : 'wsl-launcher.mjs','institution-endpoint.mjs']) {
      const file = path.join(f.root,'autograde',name), bytes = fs.readFileSync(file);
      fs.appendFileSync(file,'\n// stale');
      assert.equal((await run()).checks.seat.code,'package');
      fs.writeFileSync(file,bytes);
    }
    assert.equal(f.calls.length,0);
    assert.deepEqual(calls,[]);
  });
  test(target + ' refuses missing or modified practice files before launching the probe', compiled, async t => {
    const f = fixture(t, native);
    const folder = path.join(f.root, 'editor/app/extensions/autograde');
    for (const name of ['out/localPractice.js', 'out/practiceExamples.js',
      'resources/local-practice-worker.mjs', 'resources/local-python/runtime.json']) {
      const file = path.join(folder, name);
      const bytes = fs.readFileSync(file);
      fs.unlinkSync(file);
      assert.equal((await f.run()).checks.python.code, 'assets', 'missing ' + name);
      fs.writeFileSync(file, Buffer.concat([bytes, Buffer.from(' ')]));
      assert.equal((await f.run()).checks.python.code, 'assets', 'changed ' + name);
      fs.writeFileSync(file, bytes);
    }
    assert.equal(f.calls.length, 0);
    assert.equal((await f.run()).checks.python.code, 'ok');
    assert.equal(f.calls.length, 1);
  });
  test(target + ' accepts CRLF copies but refuses mismatched packaged extension identity', compiled, async t => {
    const f = fixture(t, native);
    const file = path.join(f.root, 'autograde/check-python.mjs');
    fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replace(/\r?\n/g, '\r\n'));
    assert.equal((await f.run()).ok, true);
    const metadata = path.join(f.root,'editor/app/extensions/autograde/package.json');
    const pkg = JSON.parse(fs.readFileSync(metadata));
    for (const change of [{publisher:'other'}, {name:'other'}, {version:'0.5.31'}, {autogradePythonManifestSha256:null}]) {
      fs.writeFileSync(metadata, JSON.stringify({...pkg, ...change}));
      assert.equal((await f.run()).checks.python.code, 'assets');
    }
    assert.equal(f.calls.length, 1);
  });
  test(target + ' sends no request if the package cannot be identified or one address includes credentials', async t => {
    const f = fixture(t, native);
    const calls = [];
    const probes = {host:f.host, spawn:f.spawn, linuxTemp:f.base, service: kind => {calls.push(kind);}};
    const bad = await checkWindowsClassroom({...addresses, api:'https://user:private-seat@localhost'}, probes);
    assert.equal(bad.checks.api.code, 'invalid_url');
    assert.equal(bad.checks.portal.code, 'not_run');
    fs.unlinkSync(f.manifestPath);
    const missing = await f.run(probes);
    assert.ok(!missing.ok && !missing.checks.portal.ok && !missing.checks.api.ok);
    assert.deepEqual(calls, []);
  });
  test(target + ' accepts only the installed Python receipt and sends no private data to the report', compiled, async t => {
    const f = fixture(t, native);
    const probes = [];
    const result = await f.run({service: (kind, value) => { probes.push([kind,value]); return service(kind,value); }});
    assert.deepEqual(probes,[['portal',addresses.portal],['api',addresses.api],['ideApi',addresses.api]]);
    assert.equal(result.ok,true);
    assert.equal(result.platform,native ? 'windows-native' : 'wsl2');
    assert.equal(result.checks.python.python,'3.12.12');
    assert.equal(result.checks.python.extension,f.receipt.extension);
    assert.match(result.checks.python.detail, /31 → 500/);
    assert.doesNotMatch(JSON.stringify(result),/private-seat|https:|수업 IDE|LOCALAPPDATA|DISPLAY|S-1-/);
    assert.equal(f.calls.length,1);
    const [[file,args,opts]] = f.calls;
    assert.equal(file,f.host.execPath);
    assert.deepEqual(args,[path.join(f.root,'autograde/check-python.mjs')]);
    assert.equal(opts.cwd,f.root);
    assert.ok(!opts.shell && opts.timeout > 0);
    assert.ok(!Object.keys(opts.env).some(name => /^(NODE|ELECTRON|AUTOGRADE|VSCODE|LD)_/i.test(name)));
    assert.deepEqual(fs.readdirSync(f.base),['수업 IDE']);
    f.receipt.freshRun = false;
    assert.equal((await f.run()).checks.python.code,'report');
  });
  test(target + ' accepts CRLF builds but rejects a changed comparison module before probing', compiled, async t => {
    const f = fixture(t, native);
    const folder = path.join(f.root, 'editor/app/extensions/autograde/out');
    for (const file of ['localPractice.js', 'practiceExamples.js']) {
      const src = path.join(folder, file);
      fs.writeFileSync(src, fs.readFileSync(src, 'utf8').replace(/\r?\n/g, '\r\n'));
    }
    assert.equal((await f.run()).ok, true);
    fs.appendFileSync(path.join(folder, 'practiceExamples.js'), '/* changed */');
    assert.equal((await f.run()).checks.python.code, 'assets');
    assert.equal(f.calls.length, 1);
  });
  test(target + ' verifies the student defaults without contacting or disclosing an unexpected address', compiled, async t => {
    const f = fixture(t, native);
    const settings = path.join(f.root, 'autograde/runtime-settings.json');
    const requests = [];
    const run = (portal, api) => {
      requests.length = 0;
      fs.writeFileSync(settings, JSON.stringify({
        'autograde.studentPortalBaseUrl': portal, 'autograde.serviceBaseUrl': api,
      }));
      return f.run({service: (kind, value) => {
        requests.push(value);
        return service(kind, value);
      }});
    };
    assert.equal((await run(addresses.portal.toUpperCase(), addresses.api + '/')).ok, true);
    for (const [portal, api, bad] of [
      [addresses.portal, addresses.portal, 'api'],
      [undefined, addresses.api, 'portal'],
      [addresses.portal, 'https://secret@private-seat.example:20000', 'api'],
      [addresses.portal + '/private', addresses.api, 'portal'],
    ]) {
      const result = await run(portal, api);
      assert.equal(result.ok, false);
      assert.equal(result.checks[bad].code, 'settings_mismatch');
      assert.deepEqual(requests, bad === 'portal' ? [addresses.api, addresses.api] : [addresses.portal]);
      assert.ok(result.checks[bad === 'portal' ? 'api' : 'portal'].ok);
      assert.doesNotMatch(JSON.stringify(result), /private-seat|secret|https:/);
    }
  });
  test(target + ' cannot pass a portal-only /readyz or a failed IDE API route', compiled, async t => {
    const f = fixture(t, native);
    for (const [kind, code] of [['ideApi','not_found'], ['ideApi','invalid_response'],
      ['ideApi','tls_untrusted'], ['api','service_unavailable']]) {
      const lines = [];
      const status = await main(['--portal-url', addresses.portal, '--api-url', addresses.api, '--json'], {
        host:f.host, spawn:f.spawn, linuxTemp:f.base, write: line => lines.push(line),
        service: async (name, target) => name === kind
          ? {ok:false, code, detail:'오류', action:'인증서 확인', target} : service(name, target),
      });
      assert.equal(status, 2);
      const { ok, checks } = JSON.parse(lines[0]);
      assert.equal(ok, false);
      assert.ok(checks.portal.ok && checks.seat.ok && checks.python.ok);
      assert.equal(checks.api.code, code);
      if (kind === 'ideApi') assert.match(checks.api.detail, /\/v1\/healthz/);
      if (code === 'tls_untrusted') assert.match(checks.api.action, /인증서/);
      if (code === 'not_found') assert.match(checks.api.action, /Nginx/);
      assert.doesNotMatch(lines[0], /private-seat|https:/);
    }
  });
  test(target + ' never runs replaced commands or reports an installation error path', async t => {
    const f = fixture(t,native);
    write(f.root,'autograde/check-python.mjs',"throw new Error('private-seat')");
    assert.equal((await f.run()).checks.python.code,'assets');
    for (const [key, value] of [['node','../private-seat'], ['executable','editor/electron/other.exe'], ['lifecycle','persistent']]) {
      fs.writeFileSync(f.manifestPath,JSON.stringify({...f.manifest,[key]:value}));
      const result = await f.run();
      assert.equal(result.ok,false);
      assert.equal(result.checks.python.code,'not_run');
      assert.equal(result.checks.seat.code,'package');
      assert.doesNotMatch(JSON.stringify(result),/private-seat/);
    }
    assert.equal(f.calls.length,0);
  });
}

test('native checks require the real account even for first launch and never trust marker format alone', t => {
  const base = temp(t), root = path.join(base, 'AutogradeNative');
  const calls = [];
  const profile = { ...profileProbe, run: (...args) => {
    calls.push(args);
    return profileProbe.run();
  }};
  assert.ok(nativeSeat(base, profile).ok);
  const [[exe, args, options]] = calls;
  assert.equal(exe, 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe');
  assert.deepEqual(args.slice(0, -1), ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command']);
  assert.match(args.at(-1), /WindowsIdentity.*GetCurrent/);
  assert.match(args.at(-1), /GetFolderPath.*LocalApplicationData/);
  assert.match(args.at(-1), /DriveFormat.*NTFS/);
  assert.match(args.at(-1), /GetAccessRules/);
  assert.doesNotMatch(args.at(-1), /SetAccessControl|Set-Acl|Remove-Item|device\.json|private-seat/);
  assert.equal(options.shell, false);
  assert.ok(options.timeout > 0 && options.maxBuffer <= 1024);
  assert.equal(options.env.AUTOGRADE_CHECK_PARENT, base);
  assert.ok(!Object.keys(options.env).some(k => /^(NODE|ELECTRON|PSMODULEPATH|VSCODE)_?/i.test(k)));
  assert.deepEqual(fs.readdirSync(base), []);
  const marker = write(root, '.autograde-native-root.json', JSON.stringify({schema:1,sid:'S-1-5-21-2222'}));
  fs.mkdirSync(path.join(root,'sessions'));
  const mismatch = nativeSeat(base);
  assert.equal(mismatch.code, 'seat_storage');
  assert.doesNotMatch(JSON.stringify(mismatch), /S-1-|private-seat/);
  assert.equal(JSON.parse(fs.readFileSync(marker)).sid, 'S-1-5-21-2222');
});

test('native ACL failures, unavailable profile inspection and invalid SID replies fail closed', t => {
  const base = temp(t);
  for (const [status, stdout, expected] of [
    [41, 'private-seat', 'seat_storage'], [null, '', 'seat_profile'], [1, sid, 'seat_profile'],
    [0, '', 'seat_profile'], [0, sid + '\n' + sid, 'seat_profile'], [0, 'private-seat', 'seat_profile'],
  ]) {
    const report = nativeSeat(base, {...profileProbe, run: () => ({status, stdout, stderr:'private-seat'})});
    assert.equal(report.code, expected);
    assert.doesNotMatch(JSON.stringify(report), /S-1-|private-seat/);
  }
  assert.equal(nativeSeat(base, {...profileProbe, run: () => {throw new Error('private-seat');}}).code, 'seat_profile');
  assert.equal(nativeSeat(base, {...profileProbe, systemRoot: 'private-seat'}).code, 'seat_profile');
  assert.deepEqual(fs.readdirSync(base), []);
});

test('native diagnostics leave exports, pending cleanup, credentials and student files untouched', t => {
  const base = temp(t);
  const root = path.join(base,'AutogradeNative');
  const marker = write(root,'.autograde-native-root.json', JSON.stringify({schema:1,sid:'S-1-5-21-1111'}));
  const lease = write(root,'.lease');
  fs.mkdirSync(path.join(root,'sessions'));
  const exported = write(root,'exports/private-seat.zip','private-seat');
  assert.equal(nativeSeat(base).ok,true);
  const code = write(root,'sessions/current/workspace/private-seat/main.py','private-seat');
  const proof = write(root,'sessions/.current-owner.json','private-seat');
  const p = nativeSeat(base);
  assert.equal(p.code,'session_pending');
  assert.doesNotMatch(JSON.stringify(p),/private-seat|S-1-/);
  for (const file of [exported,code,proof]) assert.equal(fs.readFileSync(file,'utf8'),'private-seat');
  assert.equal(fs.statSync(lease).size,0);
  fs.writeFileSync(marker,'invalid');
  assert.equal(nativeSeat(base).code,'seat_storage');
});

test('native cleanup modes give different guidance without authorizing reuse or changing the seat', t => {
  const base = temp(t), root = path.join(base, 'AutogradeNative');
  write(root, '.autograde-native-root.json', JSON.stringify({schema:1,sid}));
  const current = path.join(root, 'sessions', 'current');
  const sessionId = 'a'.repeat(24);
  const owner = { schema:1, sid, sessionId, root:current, jobName:'Local\\AutogradeNative-' + sid + '-' + sessionId };
  const file = write(current, 'workspace/answer.py', 'private-seat');
  for (const [fields, expected] of [
    [{cleanupMode:'next_start'}, /다음 시작 시 정리/],
    [{cleanupMode:'on_exit'}, /종료 시 정리/],
    [{cleanupMode:'next_start', sid:'S-1-5-21-2222'}, /정리 대기/],
    [{cleanupMode:'unknown'}, /정리 대기/],
  ]) {
    const proof = JSON.stringify({...owner,...fields});
    const marker = write(root, 'sessions/.current-owner.json', proof);
    const report = nativeSeat(base);
    assert.equal(report.code, 'session_pending');
    assert.match(report.detail, expected);
    assert.doesNotMatch(JSON.stringify(report), /S-1-|private-seat|[a-f0-9]{24}|answer.py/);
    assert.equal(fs.readFileSync(marker, 'utf8'), proof);
    assert.equal(fs.readFileSync(file, 'utf8'), 'private-seat');
  }
});

test('a seat used during HTTPS probes is blocked in the final result', compiled, async t => {
  const f = fixture(t, true), root = path.join(f.base, 'AutogradeNative');
  const report = await f.run({service: (kind,value) => {
    if (kind === 'ideApi') {
      write(root, '.autograde-native-root.json', JSON.stringify({schema:1,sid}));
      write(root, 'sessions/current/workspace/main.py', 'private-seat');
    }
    return service(kind,value);
  }});
  assert.equal(report.ok, false);
  assert.equal(report.checks.seat.code, 'session_pending');
  assert.ok(report.checks.python.ok && report.checks.api.ok && report.checks.portal.ok);
  assert.doesNotMatch(JSON.stringify(report), /private-seat|S-1-/);
});

test('linked session roots cannot masquerade as idle seats', t => {
  const base = temp(t);
  const other = path.join(base,'other');
  fs.mkdirSync(other);
  fs.symlinkSync(other,path.join(base,'AutogradeNative'),process.platform === 'win32' ? 'junction' : 'dir');
  assert.equal(nativeSeat(base).code,'seat_storage');
});

const posixSeat = { skip: process.platform === 'win32' || !process.getuid?.() };
test('WSL temporary lock and folder permissions require operator review, with no recovery', posixSeat, t => {
  const dir = temp(t);
  const folder = path.join(dir,'ag-wsl-lab-' + uid);
  fs.mkdirSync(folder,{mode:0o700});
  assert.ok(checkSeatDirectory(dir,false,uid).ok);
  const lock = write(folder,'.autograde-shared-lock.json','private-seat');
  assert.equal(checkSeatDirectory(dir,false,uid).code,'session_pending');
  fs.chmodSync(folder,0o777);
  assert.equal(checkSeatDirectory(dir,false,uid).code,'seat_storage');
  assert.equal(fs.readFileSync(lock,'utf8'),'private-seat');
});

function claimFixture(t) {
  const dir = temp(t);
  const base = path.join(dir, 'ag-wsl-lab-' + uid);
  fs.mkdirSync(base, { mode: 0o700 });
  const sid = 'a'.repeat(24), first = path.join(base, '.autograde-recovered-' + sid + '.json');
  const next = id => path.join(base, '.autograde-recovery-' + sid + '-' + id + '.json');
  const claim = { schema: 2, sessionId: sid, recoveringPid: 99999997, claimId: 'b'.repeat(24) };
  const put = (file, data) => fs.writeFileSync(file, JSON.stringify(data) + '\n', {mode: 0o600});
  return {base, sid, first, next, claim, put, check: () => checkSeatDirectory(dir, false, uid)};
}

for (const predecessor of [0, 1, 2]) test('WSL checker accepts only a closed shared-session recovery · existing claim ' +
    predecessor, posixSeat, t => {
  const {base, sid, first, put, claim, check} = claimFixture(t);
  const layout = id => sharedSessionLayout(base, 'fixture-seat', 'standard', id);
  const stopped = {isAlive: () => false, isGroupAlive: () => false};
  const a = prepareSharedSession(layout(sid), {});
  const answer = write(a.workspace, 'answer.py', 'private-seat');
  if (predecessor === 1) put(first, {schema: 1, sessionId: sid, recoveringPid: 99999998});
  if (predecessor === 2) put(first, claim);
  assert.equal(check().code, 'session_pending');
  assert.equal(fs.readFileSync(answer, 'utf8'), 'private-seat');
  // Use the real launcher with simulated process termination, including
  // legacy and current interrupted recovery records.
  const b = prepareSharedSession(layout(), {}, stopped);
  assert.deepEqual(b.recovered, [sid]);
  assert.deepEqual(fs.readdirSync(b.workspace), []);
  assert.equal(check().code, 'session_pending');
  cleanupSharedSession(b);
  const c = prepareSharedSession(layout(), {});
  cleanupSharedSession(c);
  const records = () => fs.readdirSync(base).map(name => [name, fs.readFileSync(path.join(base, name), 'utf8')]);
  const before = records();
  assert.equal(before.length, predecessor ? 2 : 1);
  const result = check();
  assert.equal(result.ok, true);
  assert.match(result.detail, /이전 복구 기록/);
  assert.doesNotMatch(JSON.stringify(result), /[a-f0-9]{24}|private-seat|recoveringPid/);
  assert.deepEqual(records(), before);
});

test('WSL markers never hide an active lease, student files, unfinished cleanup or extra data', posixSeat, t => {
  const {base, first, sid, claim, put, check} = claimFixture(t);
  put(first, claim);
  for (const name of ['current', 'e-' + sid, '.autograde-shared-lock.json', '.autograde-ready-' + sid + '.json',
    '.autograde-cleanup-' + sid + '.json', '.autograde-recovered-' + sid + '.json.bak', 'answer.py']) {
    const item = write(base, name, 'private-seat');
    assert.equal(check().code, 'session_pending');
    assert.equal(fs.readFileSync(item, 'utf8'), 'private-seat');
    fs.unlinkSync(item);
  }
  const second = 'c'.repeat(24);
  put(path.join(base, '.autograde-recovered-' + second + '.json'), { ...claim, sessionId: second });
  assert.ok(check().ok);
});

test('WSL refuses ambiguous, malformed, non-private or linked claims without disclosing them', posixSeat, t => {
  const {base, first, sid, claim, put, check} = claimFixture(t);
  for (const invalid of [null, {...claim, schema: 3}, {...claim, schema: 1},
    {...claim, recoveringPid: -1}, {...claim, recoveringPid: 1.5}, {...claim, claimId: [sid]},
    {...claim, sessionId: 'd'.repeat(24)}, {...claim, extra: 'private-seat'}]) {
    put(first, invalid);
    assert.equal(check().code, 'seat_storage');
    assert.doesNotMatch(JSON.stringify(check()), /private-seat|[0-9a-f]{24}/);
  }
  for (const content of ['{', 'a'.repeat(8193), '{"schema":1,' + JSON.stringify(claim).slice(1)]) {
    fs.writeFileSync(first, content);
    assert.equal(check().code, 'seat_storage');
  }
  put(first, claim);
  fs.chmodSync(first, 0o644);
  assert.equal(check().code, 'seat_storage');
  fs.chmodSync(first, 0o600);
  const outside = path.resolve(base, '../other');
  fs.linkSync(first, outside);
  assert.equal(check().code, 'seat_storage');
  fs.unlinkSync(first);
  fs.symlinkSync(outside, first);
  assert.equal(check().code, 'seat_storage');
  assert.deepEqual(JSON.parse(fs.readFileSync(outside)), claim);
});

test('WSL rejects a missing predecessor, cycle, wrong successor or more than 64 claims', posixSeat, t => {
  const {first, next, claim, put, check} = claimFixture(t);
  put(next(claim.claimId), claim);
  assert.equal(check().code, 'seat_storage');
  put(first, claim);
  assert.equal(check().code, 'seat_storage');
  put(next(claim.claimId), {schema: 1, sessionId: claim.sessionId, recoveringPid: 99999999});
  assert.equal(check().code, 'seat_storage');
  let id = claim.claimId;
  for (let i = 1; i <= 64; i++) {
    const newId = i.toString(16).padStart(24, '0');
    put(next(id), {...claim, claimId: newId});
    id = newId;
    if (i === 63) assert.ok(check().ok);
  }
  assert.equal(check().code, 'seat_storage');
});

test('WSL1, root, missing graphics and Windows-mounted package block Python with specific actions', async t => {
  const f = fixture(t,false);
  for (const [change,expected] of [[{uid:0},'root_user'],[{socketExists:()=>false},'gui_unavailable'],
    [{release:'4.4-microsoft'},'wsl1_unsupported']]) {
    const result = await f.run({host:{...f.host,wsl:{...f.host.wsl,...change}}});
    assert.equal(result.checks.seat.code,expected);
    assert.ok(result.checks.seat.action);
    assert.equal(result.checks.python.code,'not_run');
  }
  f.host.statfs = () => ({type:0x01021997});
  assert.equal((await f.run()).checks.seat.code,'unsafe_install');
  assert.equal(f.calls.length,0);
});

test('independent failures retain only the fixed Korean remediation and public error category', compiled, async t => {
  const f = fixture(t,true);
  for (const stage of ['practice','examples','reset','electron','assets']) {
    const result = await f.run({
      spawn: () => ({status:2,stdout:JSON.stringify({stage,message:'private-seat'})}),
      service: async kind => {
        if (kind === 'api') throw new Error('private-seat');
        return service(kind,addresses.portal);
      },
    });
    assert.equal(result.ok,false);
    assert.equal(result.checks.portal.ok,true);
    assert.equal(result.checks.api.code,'service_error');
    assert.equal(result.checks.python.code,stage);
    assert.match(result.checks.python.action,/[가-힣]/);
    assert.doesNotMatch(JSON.stringify(result),/private-seat/);
  }
});

test('invalid origins and unexpected CLI options do not echo user input', async t => {
  const f = fixture(t,true);
  const result = await checkWindowsClassroom({portal:'https://user:private-seat@localhost',api:'http://localhost'},
    {host:f.host,spawn:()=>({status:2})});
  assert.equal(result.checks.portal.code,'invalid_url');
  assert.equal(result.checks.api.code,'invalid_url');
  assert.doesNotMatch(JSON.stringify(result),/private-seat|localhost/);
  for (const bad of [['--exec','private-seat'], ['--api-url','private-seat'], ['--json']]) {
    const run = spawnSync(process.execPath,[script,'--portal-url',addresses.portal,'--api-url',addresses.api,'--json',...bad],{encoding:'utf8'});
    assert.equal(run.status,1);
    assert.equal(JSON.parse(run.stdout).code,'usage');
    assert.doesNotMatch(run.stdout+run.stderr,/private-seat/);
  }
});

test('CLI emits one sanitized JSON result or Korean guidance and blocks a pending desktop', compiled, async t => {
  const {base, host, spawn} = fixture(t, true);
  const lines = [];
  const probes = {host, spawn, service, write: line => lines.push(line)};
  const args = ['--portal-url',addresses.portal,'--api-url',addresses.api];
  assert.equal(await main([...args, '--json'], probes), 0);
  assert.equal(lines.length, 1);
  const report = JSON.parse(lines[0]);
  assert.deepEqual(Object.keys(report.checks).sort(), ['api', 'portal', 'python', 'seat']);
  assert.doesNotMatch(lines[0], /private-seat/);
  const profile = path.join(base, 'AutogradeNative');
  write(profile, '.autograde-native-root.json', JSON.stringify({schema:1, sid:'S-1-5-21-1111'}));
  const code = write(profile, 'sessions/current/workspace/private-seat/main.py', 'user code');
  lines.length = 0;
  assert.equal(await main(args, probes), 2);
  const message = lines.join('\n');
  assert.match(message, /공용 실습 종료/);
  assert.match(message, /Python 3\.12\.12/);
  assert.match(message, /학생 포털[\s\S]+채점 API/);
  assert.doesNotMatch(message, /private-seat|S-1-|user code/);
  assert.equal(fs.readFileSync(code, 'utf8'), 'user code');
});
