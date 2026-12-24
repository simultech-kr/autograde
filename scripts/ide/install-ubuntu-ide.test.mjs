import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const scripts = path.dirname(fileURLToPath(import.meta.url));
const release = JSON.parse(fs.readFileSync(path.join(scripts, '../../docs/certification/gs/release-manifest.json')))
  .artifacts['linux-student-ide'];
const archiveName = path.basename(release.path);
const mirror = 'https://classroom.example.invalid/downloads';
const platform = {
  skip: (process.platform !== 'linux' || process.arch !== 'x64' || process.getuid() === 0) &&
    'Requires a non-root Linux x64 account and GNU installation utilities',
};

function writeExecutable(file, body) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, '#!/bin/sh\nset -eu\n' + body + '\n', { mode: 0o755 });
}

test('the installer pins both local diagnostics and refuses invalid practice options before downloading', () => {
  const installer = path.join(scripts, 'install-ubuntu-ide.sh');
  const script = fs.readFileSync(installer, 'utf8');
  for (const [key, file] of [['checker_sha256', 'check-linux-workbench.mjs'], ['classroom_sha256', 'check-ubuntu-classroom.mjs']]) {
    const digest = createHash('sha256').update(fs.readFileSync(path.join(scripts, file))).digest('hex');
    assert.ok(script.split('\n').includes(key + '=' + digest));
  }
  if (process.platform === 'win32') return;
  const duplicate = spawnSync('bash', [installer, '--verify-settings', '--verify-settings'], {encoding:'utf8'});
  assert.equal(duplicate.status, 1);
  assert.match(duplicate.stderr, /--verify-settings/);
  for (const args of [['--practice'], ['--practice', 'shell'], ['--practice', 'native', '--practice', 'python']]) {
    const invalid = spawnSync('bash', [installer, ...args], { encoding: 'utf8' });
    assert.equal(invalid.status, 1);
    assert.match(invalid.stderr, /--practice/);
  }
});

function fixture(t, { omitLauncher = false } = {}) {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'autograde-ubuntu-install-'));
  t.after(() => fs.rmSync(temp, { recursive: true, force: true }));
  const home = path.join(temp, 'student home');
  const data = path.join(home, '.local/share');
  const target = path.join(data, 'autograde-ide', release.version);
  const bin = path.join(temp, 'bin');
  const sourceName = archiveName.replace(/\.tar\.gz$/, '');
  const source = path.join(temp, sourceName);
  const archive = path.join(temp, archiveName);
  const events = path.join(temp, 'events');
  const checker = path.join(temp, 'check-linux-workbench.mjs');
  const classroomChecker = path.join(temp, 'check-ubuntu-classroom.mjs');
  const installer = path.join(temp, 'install-ubuntu-ide.sh');

  fs.mkdirSync(home, { mode: 0o700 });
  fs.writeFileSync(events, '');
  fs.copyFileSync(path.join(scripts, 'check-linux-workbench.mjs'), checker);
  fs.copyFileSync(path.join(scripts, 'check-ubuntu-classroom.mjs'), classroomChecker);
  writeExecutable(path.join(source, 'bin/autograde-ide'), `
    [ "$#" = 1 ] && [ "$1" = --check ] || exit 41
    echo preflight >> "$TEST_EVENTS"
    echo '{"event":"ready","gui":"x11"}'`);
  writeExecutable(path.join(source, 'runtime/bin/node'), `
    if [ "$1" = --version ]; then exit "$TEST_NODE_STATUS"; fi
    if [ "$1" = --use-system-ca ]; then
      [ -f "$2" ] && [ "$2" = "$3/autograde/check-ubuntu-classroom.mjs" ] || exit 47
      shift 3
      if [ "$#" -gt 0 ]; then echo "classroom $*" >> "$TEST_EVENTS"; else echo classroom >> "$TEST_EVENTS"; fi
      exit "$TEST_CLASSROOM_STATUS"
    fi
    [ "$#" = 2 ] && [ -f "$1" ] && [ -d "$2" ] || exit 42
    [ "$1" = "$2/autograde/check-linux-workbench.mjs" ] || exit 43
    echo workbench >> "$TEST_EVENTS"
    if [ "$TEST_GUI_FAILURE" = yes ]; then echo 'fixture: GUI unavailable' >&2; exit 44; fi
    echo '{"event":"workbench-ready"}'
    echo '{"event":"session-cleaned"}'`);
  writeExecutable(path.join(source, 'bin/install-autograde-desktop'), `
    echo desktop >> "$TEST_EVENTS"
    mkdir -p "$XDG_DATA_HOME/applications"
    shortcut="$XDG_DATA_HOME/applications/autograde-ide.desktop"
    if [ -e "$shortcut" ] && [ "$(cat "$shortcut")" != "$0" ]; then exit 46; fi
    printf '%s\\n' "$0" > "$shortcut"`);
  fs.mkdirSync(path.join(source, 'autograde'), { recursive: true });
  fs.writeFileSync(path.join(source, 'linux-package.json'), JSON.stringify({
    version: release.version, arch: 'x64', distribution: 'linux-desktop-shared-lab',
  }));
  if (omitLauncher) fs.unlinkSync(path.join(source, 'bin/autograde-ide'));
  execFileSync('tar', ['-czf', archive, '-C', temp, sourceName]);

  // Only the temporary script copy trusts this small synthetic archive.
  const actualInstaller = fs.readFileSync(path.join(scripts, 'install-ubuntu-ide.sh'), 'utf8');
  assert.ok(actualInstaller.includes(release.sha256), 'test and shipped release must agree on the pinned archive');
  const digest = createHash('sha256').update(fs.readFileSync(archive)).digest('hex');
  fs.writeFileSync(installer, actualInstaller.replace(release.sha256, digest), { mode: 0o755 });
  writeExecutable(path.join(bin, 'ldconfig'), `
    [ "$#" = 1 ] && [ "$1" = -p ] || exit 42
    printf 'libatomic.so.1 (%s) => %s\\n' "$TEST_ABI" "$TEST_LIB"`);
  writeExecutable(path.join(bin, 'curl'), `
    out= url=
    while [ "$#" -gt 0 ]; do
      case "$1" in
        -o|--output) shift; out="$1" ;;
        https://*) url="$1" ;;
      esac
      shift
    done
    printf 'download:%s\\n' "$url" >> "$TEST_EVENTS"
    case "$url" in
      "$TEST_MIRROR/$TEST_ARCHIVE_NAME") source="$TEST_ARCHIVE" ;;
      "$TEST_MIRROR/check-linux-workbench.mjs") source="$TEST_REMOTE_CHECKER" ;;
      "$TEST_MIRROR/check-ubuntu-classroom.mjs") source="$TEST_REMOTE_CLASSROOM" ;;
      *) echo 'fixture: unexpected download' >&2; exit 45 ;;
    esac
    if [ -z "$out" ] || [ "$out" = - ]; then cat "$source"; else cp "$source" "$out"; fi`);

  const env = {
    ...process.env, HOME: home, XDG_DATA_HOME: data,
    PATH: bin + path.delimiter + process.env.PATH, DISPLAY: ':99', XDG_SESSION_TYPE: 'x11',
    TEST_EVENTS: events, TEST_ARCHIVE_NAME: archiveName, TEST_ARCHIVE: archive,
    TEST_ABI: 'libc6,x86-64', TEST_LIB: events, TEST_NODE_STATUS: '0',
    TEST_MIRROR: mirror, TEST_GUI_FAILURE: 'no', TEST_REMOTE_CHECKER: path.join(scripts, 'check-linux-workbench.mjs'),
    TEST_CLASSROOM_STATUS: '0', TEST_REMOTE_CLASSROOM: path.join(scripts, 'check-ubuntu-classroom.mjs'),
  };
  function run(args = ['--base-url', mirror], overrides = {}) {
    const result = spawnSync(installer, args, {
      env: { ...env, ...overrides }, cwd: temp, encoding: 'utf8', timeout: 10_000,
    });
    assert.ifError(result.error);
    return result;
  }
  return {
    run, archive, target, checker, classroomChecker, data, records: () => fs.readFileSync(events, 'utf8').trim().split('\n').filter(Boolean),
  };
}

test('missing or wrong-architecture libatomic stops before transfer or extraction', platform, t => {
  const f = fixture(t);
  for (const args of [['--base-url', mirror], ['--archive', f.archive]]) {
    for (const env of [{ TEST_ABI: 'libc6' }, { TEST_LIB: '/missing/libatomic.so.1' }]) {
      const result = f.run(args, env);
      assert.equal(result.status, 1);
      assert.match(result.stderr, /libatomic1:amd64/);
      assert.equal(result.stdout, '');
      assert.deepEqual(f.records(), []);
      assert.deepEqual(fs.readdirSync(path.dirname(f.target)), []);
    }
  }
});

test('a broken bundled Node cannot leave behind a completed installation', platform, t => {
  const f = fixture(t);
  const args = ['--archive', f.archive];
  const result = f.run(args, { TEST_NODE_STATUS: '127' });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /내장 Node/);
  assert.deepEqual(fs.readdirSync(path.dirname(f.target)), []);
  assert.deepEqual(f.records(), []);
  assert.equal(f.run(args).status, 0);
});

test('verifies a mirrored archive, checks the workbench before creating the shortcut and rechecks offline', platform, t => {
  const f = fixture(t);
  const download = 'download:' + mirror + '/' + archiveName;
  const first = f.run();
  assert.equal(first.status, 0, first.stderr + first.stdout);
  assert.deepEqual(f.records(), [download, 'preflight', 'workbench', 'desktop', 'classroom']);
  assert.ok(fs.statSync(path.join(f.target, 'bin/autograde-ide')).isFile());
  fs.unlinkSync(f.archive);
  fs.unlinkSync(f.checker);
  fs.unlinkSync(f.classroomChecker);
  const second = f.run();
  assert.equal(second.status, 0, second.stderr + second.stdout);
  assert.deepEqual(f.records(), [download, 'preflight', 'workbench', 'desktop', 'classroom', 'preflight', 'workbench', 'desktop', 'classroom']);
});

test('standalone installer obtains its pinned workbench checker from the same mirror', platform, t => {
  const f = fixture(t);
  fs.unlinkSync(f.checker);
  fs.unlinkSync(f.classroomChecker);
  const result = f.run();
  assert.equal(result.status, 0, result.stderr + result.stdout);
  assert.ok(f.records().includes('download:' + mirror + '/check-linux-workbench.mjs'));
  assert.deepEqual(f.records().slice(-4), ['workbench', 'desktop', 'download:' + mirror + '/check-ubuntu-classroom.mjs', 'classroom']);
});

test('verified local Python kit installs without a mirror and never removes the original archive', platform, t => {
  const f = fixture(t);
  const args = ['--archive', f.archive, '--practice', 'python'];
  const result = f.run(args);
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(f.records(), ['preflight', 'workbench', 'desktop', 'classroom --practice python']);
  assert.ok(fs.existsSync(f.archive));
  fs.unlinkSync(f.archive);
  assert.equal(f.run([...args, '--check-classroom', '--verify-settings']).status, 0);
  assert.deepEqual(f.records().slice(4), ['classroom --practice python --verify-settings']);
});

test('local archive and companion diagnostics are verified before installation with no fallback download', platform, t => {
  const f = fixture(t);
  const original = fs.readFileSync(f.archive);
  fs.appendFileSync(f.archive, 'unknown');
  const invalid = f.run(['--archive', f.archive]);
  assert.notEqual(invalid.status, 0);
  assert.match(invalid.stderr, /SHA-256/);
  fs.writeFileSync(f.archive, original);
  fs.unlinkSync(f.classroomChecker);
  const missing = f.run(['--archive', f.archive]);
  assert.notEqual(missing.status, 0);
  assert.match(missing.stderr, /check-ubuntu-classroom/);
  assert.deepEqual(f.records(), []);
  assert.ok(!fs.existsSync(f.target));
});

test('a corrupt download leaves no installed release or shortcut and preserves the prior directory', platform, t => {
  const f = fixture(t);
  const previous = path.join(path.dirname(f.target), 'previous-version');
  fs.mkdirSync(previous, { recursive: true });
  fs.writeFileSync(path.join(previous, 'keep'), 'previous release');
  fs.appendFileSync(f.archive, 'changed in transit');
  const result = f.run();
  assert.notEqual(result.status, 0);
  assert.deepEqual(f.records(), ['download:' + mirror + '/' + archiveName]);
  assert.deepEqual(fs.readdirSync(path.dirname(f.target)), ['previous-version']);
  assert.equal(fs.existsSync(path.join(f.data, 'applications/autograde-ide.desktop')), false);
  assert.equal(fs.readFileSync(path.join(previous, 'keep'), 'utf8'), 'previous release');
});

test('an unrelated nonempty target is retained intact and never executed', platform, t => {
  const f = fixture(t);
  fs.mkdirSync(f.target, { recursive: true });
  fs.writeFileSync(path.join(f.target, 'keep'), 'existing user content');
  assert.notEqual(f.run().status, 0);
  assert.deepEqual(fs.readdirSync(f.target), ['keep']);
  assert.equal(fs.readFileSync(path.join(f.target, 'keep'), 'utf8'), 'existing user content');
  assert.ok(!f.records().includes('preflight'));
});

test('an incomplete package is cleaned up after checksum verification without publishing a partial release', platform, t => {
  const f = fixture(t, { omitLauncher: true });
  const result = f.run();
  assert.notEqual(result.status, 0);
  assert.deepEqual(fs.readdirSync(path.dirname(f.target)), []);
  assert.deepEqual(f.records(), ['download:' + mirror + '/' + archiveName]);
});

test('a different downloaded checker is rejected and never executed', platform, t => {
  const f = fixture(t);
  fs.writeFileSync(f.checker, 'wrong checker');
  const result = f.run(undefined, { TEST_REMOTE_CHECKER: f.checker });
  assert.notEqual(result.status, 0);
  assert.deepEqual(f.records(), [
    'download:' + mirror + '/' + archiveName, 'download:' + mirror + '/check-linux-workbench.mjs',
  ]);
  assert.deepEqual(fs.readdirSync(path.dirname(f.target)), []);
});

test('workbench failure reports a failed installation check and keeps the previous shortcut until a successful retry', platform, t => {
  const f = fixture(t);
  const shortcut = path.join(f.data, 'applications/autograde-ide.desktop');
  fs.mkdirSync(path.dirname(shortcut), { recursive: true });
  fs.writeFileSync(shortcut, 'previous shortcut');
  const first = f.run(undefined, { TEST_GUI_FAILURE: 'yes' });
  assert.notEqual(first.status, 0);
  assert.match(first.stderr + first.stdout, /fixture: GUI unavailable/);
  assert.equal(fs.readFileSync(shortcut, 'utf8'), 'previous shortcut');
  assert.ok(fs.statSync(path.join(f.target, 'bin/autograde-ide')).isFile());
  // A real desktop registration also preserves shortcuts owned by another package.
  // Simulate the operator unregistering the old package before a subsequent retry.
  fs.unlinkSync(shortcut);
  fs.unlinkSync(f.archive);
  const second = f.run();
  assert.equal(second.status, 0, second.stderr + second.stdout);
  assert.deepEqual(f.records(), [
    'download:' + mirror + '/' + archiveName, 'preflight', 'workbench', 'preflight', 'workbench', 'desktop', 'classroom',
  ]);
});

test('an HTTP mirror is rejected before a download begins', platform, t => {
  const f = fixture(t);
  assert.notEqual(f.run(['--base-url', 'http://classroom.example.invalid/files']).status, 0);
  assert.deepEqual(f.records(), []);
});

test('classroom attention preserves the installed IDE and rechecks without GUI or a second download', platform, t => {
  const f = fixture(t);
  const first = f.run(undefined, { TEST_CLASSROOM_STATUS: '2' });
  assert.equal(first.status, 2);
  assert.ok(fs.existsSync(path.join(f.data, 'applications/autograde-ide.desktop')));
  const before = f.records().length;
  const args = ['--portal-url', 'https://school.example', '--api-url', 'https://api.example'];
  const second = f.run(['--check-classroom', ...args], { DISPLAY: '', WAYLAND_DISPLAY: '' });
  assert.equal(second.status, 0, second.stderr);
  assert.deepEqual(f.records().slice(before), ['classroom ' + args.join(' ')]);
});

test('Python class installation and a later all-language recheck forward their own practice selection', platform, t => {
  const f = fixture(t);
  const first = f.run(['--practice', 'python', '--base-url', mirror]);
  assert.equal(first.status, 0, first.stderr);
  assert.equal(f.records().at(-1), 'classroom --practice python');
  const before = f.records().length;
  const second = f.run(['--check-classroom', '--practice', 'all'], { DISPLAY: '', WAYLAND_DISPLAY: '' });
  assert.equal(second.status, 0, second.stderr);
  assert.deepEqual(f.records().slice(before), ['classroom --practice all']);
  const unavailable = f.run(['--check-classroom', '--practice', 'python'], { TEST_CLASSROOM_STATUS: '127' });
  assert.equal(unavailable.status, 2);
  assert.match(unavailable.stderr, /libatomic1/);
});

test('an older installation can obtain the new checker without reinstalling or using an unverified copy', platform, t => {
  const f = fixture(t);
  assert.equal(f.run().status, 0);
  const installed = path.join(f.target, 'autograde/check-ubuntu-classroom.mjs');
  fs.unlinkSync(installed);
  fs.unlinkSync(f.archive);
  fs.unlinkSync(f.classroomChecker);
  const args = ['--check-classroom', '--base-url', mirror];
  const before = f.records().length;
  const invalid = f.run(args, { TEST_REMOTE_CLASSROOM: f.checker });
  assert.equal(invalid.status, 2, invalid.stderr);
  assert.match(invalid.stderr, /SHA-256/);
  assert.equal(fs.existsSync(installed), false);
  assert.equal(f.run(args).status, 0);
  const download = 'download:' + mirror + '/check-ubuntu-classroom.mjs';
  assert.deepEqual(f.records().slice(before), [download, download, 'classroom']);
});
