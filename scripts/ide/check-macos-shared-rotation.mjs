// Synthetic macOS rotation check. Use the packaged launcher and client modules
// with the bundle's Node as the supervised child, without opening an IDE window.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import * as fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';

const mode = process.argv[2];
const resources = process.argv[3];
const require = createRequire(import.meta.url);
const { loadMacBundle, runMacSession } = await import(pathToFileURL(path.join(resources, 'autograde/mac-launcher.mjs')));
const bundle = loadMacBundle(resources);
assert.equal(process.platform, 'darwin');
assert.equal(fs.realpathSync(process.execPath), fs.realpathSync(path.join(resources, bundle.manifest.node)));
const moduleDir = path.join(bundle.source, 'extensions/autograde');
const load = name => require(path.join(moduleDir, 'out', name + '.js'));
const { version } = require(path.join(moduleDir, 'package.json'));
assert.equal(version, bundle.manifest.extensionVersion);

async function exercise({ scratch, origin, assignment, student, claim, sample, restoring, stop }) {
  const seat = path.join(scratch, 'seat');
  assert.equal(process.env.AUTOGRADE_SESSION_ROOT, path.join(seat, 'current'));
  // A second launch while the first owner is alive must fail before spawning
  // anything and without clearing the active student's workspace.
  await assert.rejects(runMacSession(bundle, {
    runtimeBase: seat, discoveryProfilePath: null,
    start() { throw new Error('Unexpected duplicate launch'); },
  }), /another shared IDE session is active/i);
  const { SharedLearningSession } = load('sharedLearningSession');
  const { AutogradeClient, HttpTransport, TokenManager } = load('api');
  const { createSubmissionBundle, extractSubmissionBundle, extractStarterBundle, writeWorkspaceMarker, sha256Hex } = load('bundle');
  const { ContentApi } = load('contentApi');
  const { syncContent } = load('contentSync');
  const { runLocalPractice } = load('localPractice');
  const session = await SharedLearningSession.fromEnvironment('Autograde IDE', process.env);
  assert.ok(session);
  // A restored seat gets a fresh desktop as well as a fresh Code-OSS profile.
  // Verify the actual child process, not just the launcher's computed options.
  const suffix = Buffer.from(process.env.AUTOGRADE_SESSION_ID, 'hex').toString('base64url');
  assert.match(suffix, /^[A-Za-z0-9_-]{16}$/);
  for (const [key, folder] of Object.entries({
    HOME:'home', TMPDIR:'tmp', XDG_CACHE_HOME:'cache', XDG_DATA_HOME:'data',
    XDG_CONFIG_HOME:'config', XDG_STATE_HOME:'state',
  })) {
    const expected = path.join(session.root, folder, suffix);
    assert.equal(process.env[key], expected);
    assert.equal(fs.realpathSync(expected), expected);
    assert.equal(fs.statSync(expected).mode & 0o777, 0o700);
    assert.deepEqual(fs.readdirSync(expected), []);
  }
  assert.equal(process.env.ZDOTDIR, process.env.HOME);
  assert.equal(process.env.HISTFILE, path.join(process.env.HOME, '.shell_history'));
  assert.equal(process.env.PYTHON_HISTORY, path.join(process.env.HOME, '.python_history'));
  assert.ok(!process.env.GITHUB_TOKEN && !process.env.PYTHONSTARTUP && !process.env.GIT_CONFIG_GLOBAL);
  for (const target of [process.env.HISTFILE, process.env.PYTHON_HISTORY, path.join(process.env.HOME, '.zsh_history')]) {
    fs.writeFileSync(target, 'synthetic', { flag:'wx', mode:0o600 });
  }
  assert.deepEqual(fs.readdirSync(path.join(session.root, 'r/shared-data')), []);
  assert.deepEqual(fs.readdirSync(path.join(session.root, 'r/extensions')), []);
  assert.equal(session.authenticationUsed, false);
  assert.equal(session.studentKey, undefined);
  assert.deepEqual(fs.readdirSync(session.initialWorkspace), []);
  assert.deepEqual(fs.readdirSync(process.env.AUTOGRADE_LEARNER_MATERIALS), []);
  const profile = path.join(session.root, 'r/user-data/User');
  assert.deepEqual(fs.readdirSync(profile), ['settings.json']);
  fs.writeFileSync(path.join(profile, 'synthetic.txt'), sample, { flag: 'wx', mode: 0o600 });

  const transport = new HttpTransport(() => origin, (url, options) => {
    assert.equal(new URL(url).origin, origin);
    return fetch(url, { ...options, redirect: 'error' });
  });
  const tokens = new TokenManager(transport);
  const client = new AutogradeClient(transport, tokens);
  const signal = AbortSignal.timeout(55_000);
  assert.equal(await tokens.hasSession(), false);
  const device = await client.createDeviceAuthorization('Mac rotation', version, signal, origin, claim);
  const accepted = await client.redeemAssignmentClaim(claim, device.device_code, signal, origin);
  assert.equal(accepted.assignmentId, assignment);
  await tokens.storeSession(await client.exchangeDeviceCode(device.device_code, signal, origin), origin);
  const identity = await client.getAuthenticatedStudentKey();
  assert.equal(identity, student);
  await session.markAuthenticated(identity);
  assert.throws(() => session.assertCanAuthenticate(), /공용 실습/);
  await assert.rejects(session.markAuthenticated(student === '990001' ? '990002' : '990001'), /공용 실습/);
  assert.equal(session.workspace, path.join(session.initialWorkspace, student));
  assert.equal(session.materials, path.join(process.env.AUTOGRADE_LEARNER_MATERIALS, student));
  const [item] = await client.getAssignments();
  assert.equal(item.id, assignment);
  assert.equal(item.environmentPackage, 'python-3.12');
  const folder = path.join(session.workspace, 'assignment');
  const archive = await client.getStarter(assignment, item.starterUrl);
  assert.equal(sha256Hex(archive), item.starterSha256);
  await extractStarterBundle(archive, folder);
  await session.assertWorkspacePath(folder);
  await writeWorkspaceMarker(folder, { schemaVersion: 1, serviceBaseUrl: origin, assignmentId: assignment });
  await session.assertMaterialsDirectory();
  const api = new ContentApi(client);
  const context = await api.context(signal);
  const { collections } = await api.catalog(context, signal);
  const reference = await api.manifest(collections[0].release_id, context, signal);
  const sync = await syncContent(api, reference, { origin, context, root: session.materials, signal,
    assignmentDirectories: [folder], assertCurrent: () => assert.equal(client.getBaseUrl(), origin) });
  assert.equal(sync.downloadedFiles, 1);
  assert.equal(sync.reusedFiles, 0);
  const scope = { assignmentId: assignment, baseUrl: origin, generation: tokens.getSessionGeneration(),
    rootPath: folder, scheme: 'file', authority: '' };
  const history = await client.getLearningCheckpoints(scope, signal);
  const main = path.join(folder, 'main.py');
  const code = n => 'print("' + sample + '-' + n + '")\n';
  if (!restoring) {
    assert.deepEqual(history, []);
    for (const revision of [1, 2]) {
      if (revision === 2) await sleep(10_100); // Observe the real checkpoint store's ten-second interval.
      fs.writeFileSync(main, code(revision));
      const source = await createSubmissionBundle(folder);
      const receipt = await client.saveLearningCheckpoint(scope, source.archive, source.sha256, signal);
      assert.equal(receipt.version, revision);
    }
    // This edit was not acknowledged by the server. It must not reappear later.
    fs.writeFileSync(main, code(3));
  } else {
    assert.deepEqual(history.map(record => record.version), [2, 1]);
    const target = path.join(session.workspace, 'restored');
    const source = await client.getLearningCheckpointBundle(scope, history[0], signal);
    await extractSubmissionBundle(source, target);
    await session.assertWorkspacePath(target);
    const content = fs.readFileSync(path.join(target, 'main.py'), 'utf8');
    assert.ok(content === code(2), 'Restored source does not belong to this student and revision');
    const result = await runLocalPractice({ entrypoint: 'main.py', stdin: '', files: [{ path: 'main.py', content }] });
    assert.equal(result.status, 'completed');
    assert.ok(result.stdout === sample + '-2\n', 'Unexpected local output after recovery');
  }
  fs.writeFileSync(path.join(session.root, 'tmp/rotation-ok'), 'verified', { flag: 'wx', mode: 0o600 });
  if (stop === 'kill-child') process.kill(process.pid, 'SIGKILL');
}

async function supervise(data) {
  const seat = path.join(data.scratch, 'seat');
  const current = path.join(seat, 'current');
  // The launcher and the test agree only on a fresh, test-owned root. No use of
  // the machine discovery profile, user settings or production host is allowed.
  const options = { runtimeBase: seat, discoveryProfilePath: null, inherited: {
    PATH: '/usr/bin:/bin', HOME: data.scratch, LANG: 'en_US.UTF-8',
    GITHUB_TOKEN: 'synthetic', PYTHONSTARTUP: '/synthetic/start.py', GIT_CONFIG_GLOBAL: '/synthetic/config',
  }};
  const events = [];
  let completed = false;
  const result = await runMacSession(bundle, { ...options, report: event => events.push(event.event),
    start(_executable, _args, spec) {
      const worker = spawn(process.execPath, [fileURLToPath(import.meta.url), 'client', resources],
        { ...spec, stdio: ['pipe', 'ignore', 'inherit'] });
      worker.stdin.end(JSON.stringify(data));
      // Interrupt the supervisor only when the test child has already exited.
      // This leaves an owned, stopped lease with no orphan process.
      worker.once('exit', (code, signal) => {
        completed = fs.existsSync(path.join(current, 'tmp/rotation-ok'));
        if (completed && data.stop === 'kill-launcher' && code === 0 && !signal) process.kill(process.pid, 'SIGKILL');
      });
      return worker;
    },
  });
  assert.ok(completed, 'Packaged client did not finish its acceptance steps');
  assert.deepEqual(events, ['ide-started', 'session-cleaned']);
  if (data.stop === 'kill-child') assert.equal(result.signal, 'SIGKILL');
  else assert.deepEqual(result, { code: 0, signal: null });
  assert.equal(fs.existsSync(current), false);
  assert.equal(fs.existsSync(path.join(seat, '.autograde-shared-lock.json')), false);
  console.log(JSON.stringify({ extension: version, exit: data.stop }));
}

let raw = '';
for await (const chunk of process.stdin) raw += chunk;
const data = JSON.parse(raw);
assert.match(data.scratch, /^\/private\/tmp\/agrot-[\w-]+$/);
if (mode === 'supervisor') assert.equal(process.env.HOME, data.scratch);
const root = fs.lstatSync(data.scratch);
assert.ok(root.isDirectory() && root.uid === process.getuid() && !(root.mode & 0o077));
assert.match(data.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(['normal', 'kill-child', 'kill-launcher'].includes(data.stop));
assert.ok(['supervisor', 'client'].includes(mode));
if (mode === 'supervisor') await supervise(data);
else await exercise(data);
