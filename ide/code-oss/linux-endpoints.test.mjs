import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import test from 'node:test';
import { applyLinuxEndpoints } from './linux-endpoints.mjs';
import { installedLinuxSettings } from '../../scripts/ide/check-ubuntu-classroom.mjs';

const file = '/etc/autograde/institution-discovery.json';
const defaults = Object.freeze({
  'autograde.serviceBaseUrl': 'https://public.example',
  'autograde.studentPortalBaseUrl': 'https://portal.example',
  'autograde.discovery.enabled': false,
  'chat.disableAIFeatures': true,
});
const profile = () => ({
  schema: 'autograde.ide-discovery.v1', selectedInstitutionId: 'school-b',
  trustedServers: [
    { institutionId: 'school-a', displayName: '실습실 A', apiUrl: 'https://a.example:20000', portalUrl: 'https://a.example:20010' },
    { institutionId: 'school-b', displayName: '실습실 B', apiUrl: 'https://b.example/', portalUrl: 'https://portal.b.example' },
  ],
});

// Exercise actual fd, path checks and permissions without touching /etc or requiring sudo.
function fixture(t, value = profile()) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'ag-institution-')));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const resolve = name => {
    assert.ok(['/etc', '/etc/autograde', file].includes(name));
    return path.join(root, name);
  };
  const owned = info => info && Object.assign(info, { uid: 0 });
  const io = {
    lstatSync: (name, options) => owned(fs.lstatSync(resolve(name), options)),
    fstatSync: fd => owned(fs.fstatSync(fd)),
    openSync: (name, flags) => fs.openSync(resolve(name), flags),
    readSync: fs.readSync, closeSync: fs.closeSync,
  };
  fs.mkdirSync(resolve('/etc/autograde'), { recursive: true, mode: 0o755 });
  const source = resolve(file);
  fs.writeFileSync(source, JSON.stringify(value), { mode: 0o644 });
  return { root, io, source };
}

test('admin choice replaces both endpoints and the trusted list without unlocking disabled discovery', t => {
  const { io, source } = fixture(t);
  const settings = applyLinuxEndpoints(defaults, io);
  assert.deepEqual(settings, {
    ...defaults, 'autograde.serviceBaseUrl': 'https://b.example',
    'autograde.studentPortalBaseUrl': 'https://portal.b.example',
    'autograde.discovery.trustedServers': [profile().trustedServers[0],
      { ...profile().trustedServers[1], apiUrl: 'https://b.example' }],
  });
  settings['autograde.serviceBaseUrl'] = 'https://transient.example';
  assert.equal(applyLinuxEndpoints(defaults, io)['autograde.serviceBaseUrl'], 'https://b.example');
  assert.equal(fs.readFileSync(source, 'utf8'), JSON.stringify(profile()));
  fs.unlinkSync(source);
  assert.equal(applyLinuxEndpoints(defaults, io), defaults);
  fs.rmdirSync(path.dirname(source));
  assert.equal(applyLinuxEndpoints(defaults, io), defaults);
});

test('no silent fallback to the package defaults for malformed choices or secrets', async t => {
  for (const [label, mutate] of [
    ['no selection', p => delete p.selectedInstitutionId],
    ['unknown selection', p => { p.selectedInstitutionId = 'other'; }],
    ['duplicate ID', p => { p.trustedServers[0].institutionId = 'school-b'; }],
    ['credential', p => { p.trustedServers[0].password = 'PRIVATE'; }],
    ['unknown key', p => { p.token = 'PRIVATE'; }],
    ['non-HTTPS', p => { p.trustedServers[0].apiUrl = 'http://public.example'; }],
    ['IP', p => { p.trustedServers[1].portalUrl = 'https://127.0.0.1'; }],
    ['password', p => { p.trustedServers[1].apiUrl = 'https://user:PRIVATE@private.example'; }],
    ['URL path', p => { p.trustedServers[1].apiUrl = 'https://private.example/path'; }],
    ['same URL', p => { p.trustedServers[1].portalUrl = 'https://b.example'; }],
    ['too large', p => { p.trustedServers[1].displayName = 'a'.repeat(32769); }],
  ]) await t.test(label, sub => {
    const body = profile();
    mutate(body);
    const { io } = fixture(sub, body);
    assert.throws(() => applyLinuxEndpoints(defaults, io),
      e => /기관 서버 설정/.test(e.message) && !/PRIVATE|private.example/.test(e.message));
  });
});

test('refuse writable, linked, non-root or replaced profiles', async t => {
  for (const [label, mutate] of [
    ['file mode', ({ source }) => fs.chmodSync(source, 0o664)],
    ['folder mode', ({ source }) => fs.chmodSync(path.dirname(source), 0o777)],
    ['user file', ({ io }) => { const stat = io.lstatSync; io.lstatSync = name => Object.assign(stat(name), { uid: name === file ? 1000 : 0 }); }],
    ['user folder', ({ io }) => { const stat = io.lstatSync; io.lstatSync = name => Object.assign(stat(name), { uid: name === '/etc/autograde' ? 1000 : 0 }); }],
    ['file link', ({ source }) => { fs.renameSync(source, source + '.copy'); fs.symlinkSync(source + '.copy', source); }],
    ['hard link', ({ source }) => fs.linkSync(source, source + '.copy')],
    ['replaced', ({ io }) => { const stat = io.fstatSync; io.fstatSync = fd => Object.assign(stat(fd), { ino: -1 }); }],
    ['read denied', ({ io }) => { io.openSync = () => { throw new Error('PRIVATE'); }; }],
  ]) await t.test(label, sub => {
    const f = fixture(sub); mutate(f);
    assert.throws(() => applyLinuxEndpoints(defaults, f.io), /기관 서버 설정/);
  });
});

test('standalone Ubuntu check inspects the same settings, pins parser bytes, retains old package behavior', async t => {
  const { root, source, io } = fixture(t);
  const dir = path.join(root, 'autograde');
  fs.mkdirSync(dir);
  const manifest = path.join(root, 'linux-package.json');
  const parser = path.join(dir, 'linux-endpoints.mjs');
  const version = extensionVersion => fs.writeFileSync(manifest, JSON.stringify({ platform: 'linux', extensionVersion }));
  fs.writeFileSync(path.join(dir, 'runtime-settings.json'), JSON.stringify(defaults));
  version('0.5.26');
  assert.deepEqual(await installedLinuxSettings(root, io), defaults);
  version('0.5.40');
  await assert.rejects(installedLinuxSettings(root, io), /기관 서버 설정/);
  fs.copyFileSync(new URL('./linux-endpoints.mjs', import.meta.url), parser);
  version('0.5.43');
  await assert.rejects(installedLinuxSettings(root, io), /기관 서버 설정/);
  for (const reviewed of ['0.5.40', '0.5.41', '0.5.42']) {
    version(reviewed);
    assert.deepEqual(await installedLinuxSettings(root, io), applyLinuxEndpoints(defaults, io));
  }
  fs.writeFileSync(source, '{');
  await assert.rejects(installedLinuxSettings(root, io), /기관 서버 설정/);
  fs.writeFileSync(source, JSON.stringify(profile()));
  fs.appendFileSync(parser, '\n// wrong digest');
  await assert.rejects(installedLinuxSettings(root, io), /기관 서버 설정/);
  version('0.5.26');
  await assert.rejects(installedLinuxSettings(root, io), /기관 서버 설정/);
});
