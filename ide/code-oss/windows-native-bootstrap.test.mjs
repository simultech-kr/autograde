import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { windowsManifest } from './package-windows.mjs';
import { canonical, digest } from './release-channel.mjs';
import { institutionProfile, institutionProfileSha256, readInstitutionProfile,
  verifyInstitutionDefaults } from './institution-endpoint.mjs';
import { loadWindowsPackage, packagePath, prepareWindowsSession, windowsLaunchSpec, windowsSeatReporterOptions } from './windows-native-bootstrap.mjs';

function fixture(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'autograde-native-bootstrap-')));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const write = (name, data) => { const file = path.join(root, name); fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, typeof data === 'object' ? JSON.stringify(data) : data); };
  write('windows-package.json', windowsManifest({ version: '1.143.0', extensionVersion: '0.5.14', nodeVersion: '26.13.0', upstreamCommit: 'a'.repeat(40), binaryName: 'Autograde IDE.exe', approvedBuiltins: ['autograde', 'autograde-ide-profile'] }));
  write('editor/app/out/main.js', ''); write('editor/electron/Autograde IDE.exe', ''); write('runtime/node.exe', ''); write('autograde/runtime-settings.json', { 'chat.disableAIFeatures': true });
  write('editor/app/extensions/autograde/package.json', { name: 'autograde-vscode', publisher: 'autograde', version: '0.5.14' });
  const bundle = loadWindowsPackage(root, { platform: 'win32', arch: 'x64', versions: { node: '26.13.0' } });
  const id = 'a'.repeat(24), session = path.join(root, 'sessions/current'), pid = process.pid;
  const owner = { schema: 1, sid: 'S-1-5-21-example', sessionId: id, root: session, launcherPid: pid,
    launcherStarted: '123', rootIdentity: '12345678:0000000000000001', jobName: `Local\\AutogradeNative-S-1-5-21-example-${id}` };
  write('sessions/current/.native-owner.json', owner);
  write('sessions/.current-owner.json', owner);
  return { root, write, bundle, session, pid, owner };
}
test('native bootstrap requires the matching bundled Windows runtime and contained package paths', t => {
  const { root } = fixture(t);
  assert.throws(() => loadWindowsPackage(root, { platform: 'linux', arch: 'x64', versions: { node: '26.13.0' } }), /mismatch/);
  assert.throws(() => loadWindowsPackage(root, { platform: 'win32', arch: 'x64', versions: { node: '24.18.0' } }), /mismatch/);
  assert.throws(() => packagePath(root, '../outside'), /Invalid/);
  assert.throws(() => packagePath(root, 'runtime/node.exe:stream'), /Invalid/);
});
const institutionId = 'lab-07', apiUrl = 'https://api.campus.example:20000', portalUrl = 'https://portal.campus.example';
const profile = {schema:'autograde.ide-institution.v1', institutionId, apiUrl, portalUrl};
const trusted = {institutionId, displayName:institutionId, apiUrl, portalUrl};
const settings = {'autograde.serviceBaseUrl':apiUrl, 'autograde.studentPortalBaseUrl':portalUrl,
  'autograde.discovery.enabled':true, 'autograde.discovery.trustedServers':[trusted]};

test('packaged institution identity is canonical, public and bound to distinct HTTPS DNS origins', () => {
  const equivalent = {...profile, apiUrl:apiUrl + '/', portalUrl:'HTTPS://PORTAL.CAMPUS.EXAMPLE:443/'};
  assert.deepEqual(institutionProfile(equivalent), profile);
  assert.equal(institutionProfileSha256(equivalent), digest(canonical(profile)));
  for (const invalid of [null, [], 0, { ...profile, schema:'wrong' }, {...profile, secret:true},
    {...profile, institutionId:['lab']}, {...profile, institutionId:''}, {...profile, institutionId:'a'.repeat(65)},
    {...profile, institutionId:'LAB'}, {...profile, apiUrl:portalUrl + ':443/'}]) {
    assert.throws(() => institutionProfile(invalid));
  }
  for (const invalid of [null, 1, [], [apiUrl], '', 'https://', 'https://127.0.0.1', 'https://127.1', 'https://[::1]',
    'https://localhost','https://lab.example.', 'https://-lab.example', 'https://lab..example', 'https://lab.example:0',
    'https://lab.example:65536', 'https://lab.example:', 'https://lab.example:0123', 'https://lab.example#',
    'https://@lab.example', 'https://user:pass@lab.example', 'https://lab.example?', 'https://lab.example/..',
    'https://lab.example\\', 'https://%6cab.example', 'https://lab.example\n', 'http://lab.example']) {
    assert.throws(() => institutionProfile({...profile, apiUrl:invalid}), /HTTPS/);
    assert.throws(() => institutionProfile({...profile, portalUrl:invalid}), /HTTPS/);
  }
});

test('runtime defaults must select only the institution and exact trusted pair from the package', () => {
  assert.doesNotThrow(() => verifyInstitutionDefaults(profile, {...settings, 'update.mode':'none'}));
  for (const servers of [null, [], [trusted, trusted], [{...trusted, extra:true}], [{...trusted, institutionId:'other'}],
    [{...trusted, displayName:'other'}], [{...trusted, apiUrl:portalUrl}], [{...trusted, portalUrl:apiUrl}]]) {
    assert.throws(() => verifyInstitutionDefaults(profile, {...settings, 'autograde.discovery.trustedServers':servers}));
  }
  for (const change of [{'autograde.discovery.enabled':1}, {'autograde.serviceBaseUrl':portalUrl},
    {'autograde.studentPortalBaseUrl':apiUrl}]) assert.throws(() => verifyInstitutionDefaults(profile, {...settings,...change}));
});

test('native bootstrap rejects missing, unbound, substituted or linked profiles before writing settings', t => {
  const {root,write,bundle,session,pid} = fixture(t);
  const load = () => loadWindowsPackage(root, {platform:'win32', arch:'x64', versions:{node:'26.13.0'}});
  const file = 'autograde/institution-profile.json', absolute = path.join(root,file);
  const pin = institutionProfileSha256(profile);
  const manifest = institutionProfileSha256 => write('windows-package.json', {...bundle.manifest,institutionProfileSha256});
  const reject = () => assert.throws(load, {code:'institution_settings_invalid'});
  manifest(null);
  load();
  manifest(pin);
  reject();
  write(file,profile);
  assert.deepEqual(readInstitutionProfile(absolute),profile);
  reject();
  write('autograde/runtime-settings.json',settings);
  for (const invalid of [undefined,null,1, [pin], '0'.repeat(64)]) { manifest(invalid); reject(); }
  manifest(pin);
  for (const bad of ['{', ' '.repeat(16385), {...profile, institutionId:'changed'}]) { write(file,bad); reject(); }
  write(file,profile);
  const alias = path.join(root,'alias');
  fs.linkSync(absolute,alias);
  reject();
  fs.unlinkSync(alias);
  assert.equal(fs.existsSync(path.join(session,'r')),false);
  const {runtime} = prepareWindowsSession(load(),session,pid,{parentPid:pid});
  verifyInstitutionDefaults(profile, JSON.parse(fs.readFileSync(path.join(runtime,'user-data/User/settings.json'))));
});
test('session marker uses real inode/device, parent supervisor and policy-compatible runtime layout', t => {
  const { bundle, session, pid } = fixture(t);
  assert.throws(() => prepareWindowsSession(bundle, session, pid + 1, { parentPid: pid }), /supervisor/);
  const layout = prepareWindowsSession(bundle, session, pid, { parentPid: pid, toolchain: "msvc" });
  const marker = JSON.parse(fs.readFileSync(path.join(session, '.autograde-session.json'), 'utf8')), stat = fs.statSync(session);
  assert.equal(marker.rootDev, stat.dev); assert.equal(marker.rootIno, stat.ino); assert.equal(marker.policy, 'standard');
  assert.equal(marker.sessionId, 'a'.repeat(24)); assert.equal(path.basename(layout.root), 'current');
  assert.equal(marker.cleanupMode, 'on_exit'); assert.equal(layout.cleanupMode, 'on_exit');
  assert.deepEqual(windowsSeatReporterOptions(bundle, layout), {version: bundle.manifest.version,
    extensionVersion: bundle.manifest.extensionVersion, platform: 'win32', architecture: 'x64', cleanupMode: 'on_exit'});
  assert.equal(layout.workspace, path.join(session, 'workspace'));
  assert.equal(layout.runtime, path.join(session, 'r'));
  const tasks = JSON.parse(fs.readFileSync(path.join(layout.runtime, 'user-data/User/tasks.json'), 'utf8')).tasks;
  assert.ok(tasks[0].args.includes('/std:c++17')); assert.ok(tasks[1].args.includes('/std:c17'));
  assert.equal(tasks[0].options.cwd, path.join(session, 'build'));
  assert.equal(fs.existsSync(path.join(layout.workspace, '.vscode')), false);
  assert.equal(JSON.parse(fs.readFileSync(path.join(layout.runtime, 'user-data/User/settings.json'), 'utf8'))['workbench.localHistory.enabled'], false);
  assert.equal(JSON.parse(fs.readFileSync(path.join(layout.runtime, 'user-data/User/settings.json'), 'utf8'))['window.confirmBeforeClose'], 'always');
});

test('remote-only seats open a normal terminal without unusable local build tasks', t => {
  const {bundle, session, pid} = fixture(t);
  const layout = prepareWindowsSession(bundle, session, pid, {parentPid: pid, toolchain: 'remote'});
  const user = path.join(layout.runtime, 'user-data/User');
  const settings = JSON.parse(fs.readFileSync(path.join(user, 'settings.json'), 'utf8'));
  assert.equal(settings['terminal.integrated.defaultProfile.windows'], 'Autograde');
  assert.ok(settings['terminal.integrated.profiles.windows'].Autograde);
  assert.equal(settings['files.defaultLanguage'], undefined);
  assert.equal(fs.existsSync(path.join(user, 'tasks.json')), false);
  const spec = windowsLaunchSpec(bundle, layout, {AUTOGRADE_NATIVE_TOOLCHAIN:'msvc'});
  assert.equal(spec.options.env.AUTOGRADE_NATIVE_TOOLCHAIN, 'remote');
  assert.equal(spec.options.env.AUTOGRADE_SESSION_ROOT, session);
});

test('the supervisor cleanup snapshot reaches the session marker, IDE environment and machine reporter', t => {
  const { bundle, session, pid, write, owner } = fixture(t);
  const updated = {...owner, cleanupMode: 'next_start'};
  write('sessions/current/.native-owner.json', updated);
  write('sessions/.current-owner.json', updated);
  const layout = prepareWindowsSession(bundle, session, pid, {parentPid: pid});
  const marker = JSON.parse(fs.readFileSync(path.join(session, '.autograde-session.json'), 'utf8'));
  const spec = windowsLaunchSpec(bundle, layout, {AUTOGRADE_SESSION_CLEANUP_MODE: 'on_exit'});
  assert.equal(marker.cleanupMode, 'next_start');
  assert.equal(spec.options.env.AUTOGRADE_SESSION_CLEANUP_MODE, 'next_start');
  const reporting = windowsSeatReporterOptions(bundle, layout);
  assert.equal(reporting.cleanupMode, 'next_start');
  assert.equal(reporting.cleanupMode, spec.options.env.AUTOGRADE_SESSION_CLEANUP_MODE);
  assert.equal('cleanup' in reporting, false);
  assert.equal('id' in reporting, false);
  assert.equal('root' in reporting, false);
});

test('unknown or mismatched cleanup snapshots fail before creating student runtime files', t => {
  const { bundle, session, pid, write, owner } = fixture(t);
  for (const [local, parent] of [['next_start', 'on_exit'], ['next_start', undefined], ['forever', 'forever'], [null, null]]) {
    write('sessions/current/.native-owner.json', {...owner, cleanupMode: local});
    write('sessions/.current-owner.json', {...owner, cleanupMode: parent});
    assert.throws(() => prepareWindowsSession(bundle, session, pid, {parentPid: pid}), /ownership mismatch/);
    assert.equal(fs.existsSync(path.join(session, 'workspace')), false);
  }
  assert.throws(() => windowsLaunchSpec(bundle, {cleanupMode: 'forever'}), /cleanup mode/);
  assert.throws(() => windowsSeatReporterOptions(bundle, {cleanupMode: 'forever'}), /cleanup mode/);
});

test('new native launches use the fixed current path and must match parent ownership proof', t => {
  const { bundle, session, pid, write, owner } = fixture(t);
  const prepare = () => prepareWindowsSession(bundle, session, pid, { parentPid: pid });
  for (const field of ['sessionId', 'rootIdentity', 'launcherStarted', 'jobName', 'sid']) {
    write('sessions/.current-owner.json', { ...owner, [field]: 'changed' });
    assert.throws(prepare, /ownership mismatch/);
  }
  write('sessions/.current-owner.json', owner);
  assert.throws(() => prepareWindowsSession(bundle, path.join(path.dirname(session), `e-${owner.sessionId}`), pid, { parentPid: pid }), /supervisor/);
  write('sessions/current/.native-owner.json', {...owner, sessionId: 'not-a-session'});
  assert.throws(prepare, /ownership mismatch/);
  assert.equal(fs.existsSync(path.join(session, 'workspace')), false);
});

test('a fixed path can host a fresh identity only after the old session tree was cleared', t => {
  const { bundle, session, pid, write, owner } = fixture(t);
  const old = prepareWindowsSession(bundle, session, pid, {parentPid: pid});
  fs.writeFileSync(path.join(old.workspace, 'old-answer.cpp'), 'previous student');
  assert.throws(() => prepareWindowsSession(bundle, session, pid, {parentPid: pid}), /EEXIST/);
  fs.rmSync(session, {recursive: true});
  const fresh = {...owner, sessionId: 'b'.repeat(24), jobName: owner.jobName.replace(/a{24}$/, 'b'.repeat(24)), rootIdentity: '12345678:0000000000000002'};
  write('sessions/current/.native-owner.json', fresh); write('sessions/.current-owner.json', fresh);
  const next = prepareWindowsSession(bundle, session, pid, {parentPid: pid});
  assert.equal(next.workspace, old.workspace); assert.notEqual(next.id, old.id);
  assert.deepEqual(fs.readdirSync(next.workspace), []);
});
test('spawn environment removes interpreter injection, confines caches and carries shared-session hints', t => {
  const { bundle, session, pid } = fixture(t), layout = prepareWindowsSession(bundle, session, pid, { parentPid: pid });
  const inherited = { PATH: 'MSVC', NODE_OPTIONS: '--require hostile', ELECTRON_RUN_AS_NODE: '1',
    NODE_ENV: 'development', VSCODE_DEV: '1', Vscode_Dev_Server_URL: 'http://localhost', VSCODE_APPDATA: 'outside',
    VSCODE_PORTABLE: 'outside', AUTOGRADE_SESSION_ROOT: 'outside', INCLUDE: 'SDK' };
  const spec = windowsLaunchSpec(bundle, layout, inherited);
  assert.equal(spec.options.env.NODE_ENV, 'production');
  assert.equal(spec.options.env.VSCODE_PORTABLE, layout.runtime);
  assert.equal(Object.keys(spec.options.env).some(key => /^VSCODE_(DEV|APPDATA)/i.test(key)), false);
  for (const flag of ['--disable-updates', '--disable-telemetry', '--disable-crash-reporter', '--use-inmemory-secretstorage']) {
    assert.ok(spec.args.includes(flag), flag);
  }
  for (const folder of ['user-data', 'extensions', 'shared-data']) {
    const flag = '--' + folder + '-dir';
    assert.equal(spec.args[spec.args.indexOf(flag) + 1], path.join(layout.runtime, folder), flag);
  }
  assert.equal(spec.args[0], bundle.editor);
  assert.equal(spec.args.at(-1), layout.workspace);
  assert.equal(spec.options.shell, false); assert.equal(spec.options.env.NODE_OPTIONS, undefined); assert.equal(spec.options.env.ELECTRON_RUN_AS_NODE, undefined);
  assert.equal(spec.options.env.AUTOGRADE_SESSION_ROOT, session); assert.equal(spec.options.env.AUTOGRADE_LEARNING_LIFETIME, 'shared');
  assert.equal(spec.options.env.INCLUDE, 'SDK'); assert.equal(spec.options.env.USERPROFILE, path.join(session, 'home'));
  assert.equal(spec.args.includes('--no-sandbox'), false); assert.ok(spec.args.includes(path.join(session, 'r/user-data')));
});
