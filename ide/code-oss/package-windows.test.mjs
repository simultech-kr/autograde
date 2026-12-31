import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { checkPythonPackage } from './windows/check-python-package.mjs';
import { bundleDesktopWorkbench, workbenchBuildEnvironment } from './desktop-workbench.mjs';
import { peArchitecture, windowsRelative, windowsElectronPlan, validateWindowsNativeModules, windowsManifest,
  windowsWslSupport, windowsWslInstallerFiles, bundleWindowsWslLauncher, assembleWindowsPackage, packageWindows } from './package-windows.mjs';

function fixture(t) { const root = fs.mkdtempSync(path.join(os.tmpdir(), 'autograde-win-package-')); t.after(() => fs.rmSync(root, { recursive: true, force: true })); return root; }
function write(root, name, bytes) { const file = path.join(root, name); fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, bytes); return file; }
function pe(machine = 0x8664) { const bytes = Buffer.alloc(128); bytes.write('MZ'); bytes.writeUInt32LE(64, 60); bytes.writeUInt32LE(0x4550, 64); bytes.writeUInt16LE(machine, 68); bytes.writeUInt16LE(0x20b, 88); return bytes; }
const metadata = { version: '1.143.0', extensionVersion: '0.5.14', nodeVersion: '26.13.0', upstreamCommit: 'a'.repeat(40), binaryName: 'Autograde IDE.exe', approvedBuiltins: ['autograde', 'autograde-ide-profile'] };

test('desktop renderer build keeps Windows system paths but drops runtime and credential overrides', () => {
  const env = workbenchBuildEnvironment(process.execPath, {
    Path: 'git-bin', SystemRoot: 'system', TEMP: 'temp', UserProfile: 'home',
    Esbuild_Binary_Path: 'other', NODE_OPTIONS: '--inspect', vScOdE_DeV: '1',
    VSCODE_CLI: '1', ELECTRON_RUN_AS_NODE: '1', GITHUB_TOKEN: 'secret', DYLD_INSERT_LIBRARIES: 'hook',
  });
  assert.equal(env.PATH, path.dirname(process.execPath) + path.delimiter + 'git-bin');
  assert.equal(env.SYSTEMROOT, 'system');
  assert.equal(env.USERPROFILE, 'home');
  assert.equal(env.TEMP, 'temp');
  assert.deepEqual(Object.keys(env).filter(key => /^(ESBUILD|ELECTRON|NODE|VSCODE|GITHUB|DYLD)/i.test(key)), []);
});

test('desktop renderer bundles into the staged copy only and cleans temporary files on both success and failure', t => {
  const root = fixture(t), source = path.join(root, 'Core 새 폴더'), out = path.join(root, 'app/out');
  const main = 'vs/workbench/workbench.desktop.main';
  const original = write(source, 'out/' + main + '.js', 'reusable');
  const staged = write(out, main + '.js', 'original');
  for (const name of ['workbench.html', 'workbench-dev.html']) {
    write(out, 'vs/code/electron-browser/workbench/' + name, '<head></head>');
  }
  write(source, 'build/next/index.ts', `
    import fs from 'node:fs';
    import path from 'node:path';
    import assert from 'node:assert/strict';
    assert.deepEqual(process.argv.slice(2, -1), ['bundle', '--target', 'desktop', '--minify', '--out']);
    const out = process.argv.at(-1);
    assert.equal(path.isAbsolute(out), false);
    assert.equal(out.split(path.sep)[0], '..');
    fs.mkdirSync(path.join(out, 'media'), { recursive: true });
    fs.mkdirSync(path.join(out, 'vs/workbench'), { recursive: true });
    fs.writeFileSync(path.join(out, 'media/codicon.ttf'), 'font');
    fs.writeFileSync(path.join(out, '${main}.css'), 'styles');
    fs.writeFileSync(path.join(out, '${main}.js'), fs.existsSync('bad-policy') ? 'missing' :
      '_autograde.installCourseExtension _autograde.controlOwnWindowShare AUTOGRADE_LINUX_DESKTOP');
  `);
  const before = fs.readdirSync(root).sort();
  assert.throws(() => bundleDesktopWorkbench(source, process.execPath, path.join(source, 'out')), /outside/);
  const flag = write(source, 'bad-policy', '');
  assert.throws(() => bundleDesktopWorkbench(source, process.execPath, out), /lacks the Autograde policy/);
  assert.deepEqual(fs.readdirSync(root).sort(), before);
  assert.equal(fs.readFileSync(staged, 'utf8'), 'original');
  fs.unlinkSync(flag);
  bundleDesktopWorkbench(source, process.execPath, out);
  assert.deepEqual(fs.readdirSync(root).sort(), before);
  assert.match(fs.readFileSync(staged, 'utf8'), /_autograde\.installCourseExtension/);
  assert.equal(fs.readFileSync(original, 'utf8'), 'reusable');
  assert.equal(fs.readFileSync(path.join(out, main + '.css'), 'utf8'), 'styles');
});

test('Windows and WSL packages cannot be released on a silent exit, partial probe or foreign receipt', t => {
  const destination = fixture(t);
  for (const [platform, kind, node] of [['win32','windows-native','runtime/node.exe'], ['linux','wsl','runtime/bin/node']]) {
    const manifest = {...windowsManifest(metadata), platform, node};
    const pass = {ok:true, package:kind, arch:'x64', check:'local-python', extension:metadata.extensionVersion,
      python:'3.12.12', stdin:true, siblingImport:true, unicode:true, freshRun:true};
    const result = checkPythonPackage(destination, manifest, {}, (app, args, options) => {
      assert.equal(app, path.join(destination, node));
      assert.deepEqual(args, [path.join(destination, 'autograde/check-python.mjs')]);
      assert.equal(options.cwd, destination);
      assert.ok(!options.shell && options.timeout > 0);
      return {status:0, stdout:JSON.stringify(pass)};
    });
    assert.deepEqual(result, pass);
    for (const bad of [{freshRun:false},{python:'3.13.0'},{python:['3.12.12']},{extension:'0.0.1'},{package:'mac'},{arch:'arm64'},{ok:false}]) {
      assert.throws(() => checkPythonPackage(destination, manifest, {}, () => ({status:0,stdout:JSON.stringify({...pass, ...bad})})), /check failed/);
    }
    assert.throws(() => checkPythonPackage(destination, manifest, {}, () => ({status:0,stdout:''})), /report/);
    assert.throws(() => checkPythonPackage(destination, manifest, {}, () => ({status:2,stdout:'{"stage":"assets"}'})), /assets/);
    assert.throws(() => checkPythonPackage(destination, manifest, {}, () => ({status:2,stdout:'{"stage":"examples"}'})), /examples/);
    const verify = (version, practiceExamples) => checkPythonPackage(destination, {...manifest, extensionVersion:version},
      {}, () => ({status:0, stdout:JSON.stringify({...pass, extension:version, practiceExamples})}));
    assert.equal(verify('0.5.33').ok, true);
    for (const version of ['0.5.34', '0.5.35', '0.6.0', '1.0.0']) {
      assert.equal(verify(version, true).practiceExamples, true);
      for (const value of [undefined, false, 'true', 1]) assert.throws(() => verify(version, value), /report/);
    }
  }
});

async function practiceFixture(t) {
  const destination = path.join(fs.realpathSync(fixture(t)), '수업 패키지');
  const source = fileURLToPath(new URL('../../extensions/vscode/', import.meta.url));
  const pkg = JSON.parse(fs.readFileSync(path.join(source, 'package.json'), 'utf8'));
  const manifest = windowsManifest({...metadata, extensionVersion:pkg.version});
  write(destination, 'windows-package.json', JSON.stringify(manifest));
  write(destination, manifest.node, pe());
  write(destination, manifest.executable, pe());
  const check = write(destination, 'autograde/check-python.mjs', fs.readFileSync(new URL('./windows/check-python.mjs', import.meta.url)));
  write(destination, 'autograde/local-practice-assets.mjs', fs.readFileSync(path.join(source, 'scripts/local-practice-assets.mjs')));
  return {destination, source, manifest, probe: await import(pathToFileURL(check))};
}

test('Windows Python diagnostics detect damaged offline assets, wrong extension and foreign payload before launch', async t => {
  const {destination, source, manifest, probe} = await practiceFixture(t);
  const payload = probe.inspect(destination, 'win32', 'x64');
  assert.throws(() => probe.inspect(destination, 'win32', 'arm64'), /package/);
  await assert.rejects(probe.checkAssets(payload));
  write(payload.extension, 'package.json', fs.readFileSync(path.join(source, 'package.json')));
  write(payload.extension, 'out/localPractice.js', 'fixture');
  fs.cpSync(path.join(source, 'resources'), path.join(payload.extension, 'resources'), {recursive:true});
  await assert.rejects(probe.checkAssets(payload), {code:'ENOENT'});
  write(payload.extension, 'out/practiceExamples.js', 'fixture');
  assert.match((await probe.checkAssets(payload)).python, /^3\.12\./);
  await assert.rejects(probe.checkAssets({...payload, extensionVersion:'0.0.0'}), /assets/);
  fs.truncateSync(path.join(payload.extension, 'resources/local-python/python.wasm'), 64);
  await assert.rejects(probe.checkAssets(payload), /checksum/);
  fs.unlinkSync(path.join(destination, 'autograde/local-practice-assets.mjs'));
  await assert.rejects(probe.checkAssets(payload), {code:'ENOENT'});
  for (const executable of ['../outside.exe', 'editor/electron/../outside.exe', 'cmd.exe', 'editor/electron/x.exe:stream']) {
    write(destination, 'windows-package.json', JSON.stringify({...manifest, executable}));
    assert.throws(() => probe.inspect(destination, 'win32', 'x64'), /package/);
  }
});

test('only a successful Electron worker may report a local Python pass', async t => {
  const {destination, probe} = await practiceFixture(t);
  const {executable} = probe.inspect(destination, 'win32', 'x64');
  probe.runEngine(executable, (binary, args, options) => {
    assert.equal(binary, executable);
    assert.deepEqual(args, [path.join(destination, 'autograde/check-python.mjs'), '--engine']);
    assert.equal(options.env.ELECTRON_RUN_AS_NODE, '1');
    assert.equal(options.cwd, destination);
    assert.ok(options.timeout > 0 && !options.shell);
    return {status:0, stdout:'python-check-examples-ok\r\n'};
  });
  for (const reply of [{status:0, stdout:''}, {status:0, stdout:'python-check-ok'},
    {status:1, stdout:'python-check-examples-ok'}, {status:null, error:new Error('timeout')}]) {
    assert.throws(() => probe.runEngine(executable, () => reply), /electron/);
  }
  for (const stage of ['practice', 'reset', 'examples']) {
    assert.throws(() => probe.runEngine(executable, () => ({status:2, stdout:stage})), new RegExp(stage));
  }
});

test('local Python probe requires Korean output, a sibling import and a new virtual filesystem on rerun', async t => {
  const {probe} = await practiceFixture(t);
  const first = {status:'completed', stdout:'(3, 12) 결과 42\n', stderr:'', exitCode:0};
  const requests = [];
  await probe.exercise(async input => {
    requests.push(input);
    return requests.length === 1 ? first : {...first,stdout:'False\n'};
  });
  assert.deepEqual(requests[0].files.map(file => file.path), ['main.py','helper.py']);
  assert.equal(requests[0].stdin, '21\n');
  assert.match(requests[1].files[0].content, /os\.path\.exists/);
  await assert.rejects(probe.exercise(async () => ({...first,stdout:'(3, 11) 결과 42\n'})), /practice/);
  await assert.rejects(probe.exercise(async input => input.stdin ? first : {...first,stdout:'True\n'}), /reset/);
});

test('the Python receipt requires the wrong and corrected programs to run and compare differently', async t => {
  const {probe} = await practiceFixture(t);
  const examples = {
    parsePracticeExamples(language, items) {
      assert.equal(language, 'python-3.12');
      assert.deepEqual(items, [{title:'무료 시간 직후 첫 1분', input:'31\n', output:'500\n'}]);
      return items;
    },
    comparePracticeOutput(actual, expected) {
      assert.equal(expected, '500\n');
      return {match:actual === expected};
    },
  };
  const seen = [];
  const run = async ({entrypoint, files, stdin}) => {
    assert.equal(entrypoint, 'main.py');
    assert.equal(stdin, '31\n');
    assert.equal(files.length, 1);
    assert.equal(files[0].path, entrypoint);
    const corrected = files[0].content.includes('(n + 9) // 10');
    seen.push(corrected);
    return {status:'completed', stdout:corrected ? '500\n' : '0\n', stderr:'', exitCode:0};
  };
  await probe.exerciseExamples(run, examples);
  assert.deepEqual(seen, [false,true]);
  for (const bad of [{status:'runtime_error'},{exitCode:1},{stderr:'error'},{stdout:'500\n'},{stdout:'0\n'},{stdout:'0'}]) {
    await assert.rejects(probe.exerciseExamples(async input => ({...await run(input), ...bad}), examples), /examples/);
  }
  for (const match of [true,false,undefined]) {
    await assert.rejects(probe.exerciseExamples(run, {...examples, comparePracticeOutput: () => ({match})}), /examples/);
  }
  await assert.rejects(probe.exerciseExamples(run, {...examples, parsePracticeExamples: () => undefined}), /examples/);
});

test('Windows payload binaries are identified by PE machine and 64-bit image headers', t => {
  const root = fixture(t);
  assert.equal(peArchitecture(write(root, 'node.exe', pe())), 'x64');
  assert.equal(peArchitecture(write(root, 'arm.node', pe(0xaa64))), 'arm64');
  for (const [name, data] of [['elf', Buffer.from('\x7fELF')], ['truncated', Buffer.from('MZ')], ['x86', pe(0x14c)]]) assert.throws(() => peArchitecture(write(root, name, data)));
  const wrongMagic = pe(); wrongMagic.writeUInt16LE(0x10b, 88); assert.throws(() => peArchitecture(write(root, 'pe32', wrongMagic)), /64-bit/);
});
test('Windows runtime paths reject traversal, device names and alternate streams', () => {
  assert.equal(windowsRelative('node_modules\\module\\addon.node'), 'node_modules/module/addon.node');
  for (const value of ['../outside', '/absolute', 'C:\\file', 'name:stream', 'dir/NUL.txt', 'dir/end.', 'dir/end ', 'dir//file']) assert.throws(() => windowsRelative(value));
});
test('native dependency validation rejects Linux/Mac or wrong-architecture active addons', t => {
  const root = fixture(t), file = 'node_modules/addon/build/Release/addon.node';
  write(root, file, pe()); assert.doesNotThrow(() => validateWindowsNativeModules(root, { files: [file] }));
  write(root, file, pe(0xaa64)); assert.throws(() => validateWindowsNativeModules(root, { files: [file] }), /Foreign/);
  write(root, file, Buffer.from('\x7fELF')); assert.throws(() => validateWindowsNativeModules(root, { files: [file] }), /Windows PE/);
});
test('Electron plan requires all resources and rejects foreign DLLs', t => {
  const root = fixture(t);
  for (const name of ['LICENSE', 'LICENSES.chromium.html', 'icudtl.dat', 'resources.pak', 'v8_context_snapshot.bin', 'locales/en-US.pak']) write(root, name, 'resource');
  write(root, 'Autograde IDE.exe', pe()); assert.equal(windowsElectronPlan(root, 'Autograde IDE.exe').length, 7);
  write(root, 'foreign.dll', pe(0xaa64)); assert.throws(() => windowsElectronPlan(root, 'Autograde IDE.exe'), /Foreign/);
});
test('Windows assembly materializes aliases and bundles only explicit runtime inputs', t => {
  const root = fixture(t), source = path.join(root, 'source'), electron = path.join(root, 'electron'), launchers = path.join(root, 'launchers'), destination = path.join(root, 'payload');
  write(source, 'out/main.js', 'main'); write(source, 'node_modules/real/index.js', 'runtime'); write(source, '.env', 'not shipped');
  const node = write(root, 'runtime/node.exe', pe()), nodeLicense = write(root, 'runtime/LICENSE', 'node license');
  write(electron, 'Autograde IDE.exe', pe());
  for (const name of ['windows-native-bootstrap.mjs', 'institution-endpoint.mjs', 'seat-reporter.mjs', 'runtime-settings.json', 'windows/INSTALL-NATIVE-WINDOWS.md']) write(launchers, name, '{}');
  const plan = { files: ['out/main.js', 'node_modules/real/index.js'], links: { 'node_modules\\alias': 'real' } };
  assembleWindowsPackage({ source, node, nodeLicense, editorPlan: plan, electronRoot: electron, electronFiles: ['Autograde IDE.exe'], destination, manifest: windowsManifest(metadata), launcherRoot: launchers });
  const alias = path.join(destination, 'editor/app/node_modules/alias');
  assert.equal(fs.lstatSync(alias).isSymbolicLink(), false); assert.equal(fs.readFileSync(path.join(alias, 'index.js'), 'utf8'), 'runtime');
  assert.equal(fs.existsSync(path.join(destination, 'editor/app/.env')), false);
  for (const name of ['check-python.mjs', 'local-practice-assets.mjs']) assert.ok(fs.statSync(path.join(destination, 'autograde', name)).isFile());
  const manifest = JSON.parse(fs.readFileSync(path.join(destination, 'windows-package.json'), 'utf8'));
  assert.equal(manifest.requires.wsl, false);
  assert.equal(manifest.requires.toolchain, undefined);
  assert.match(manifest.optional.nativeBuild, /MSVC/);
  assert.deepEqual(manifest.wsl, {launcher: 'wsl/Autograde IDE.exe', installer: 'wsl/Install-Shortcut.ps1',
    runtime: 'separate-linux-payload', requires: ['WSL2', 'WSLg']});
  assert.throws(() => assembleWindowsPackage({ source, node, nodeLicense, editorPlan: plan, electronRoot: electron, electronFiles: [], destination, manifest: {} }), /new Windows package/);
});

function wslFixture(t) {
  const root = fixture(t), destination = path.join(root, 'payload'), stage = path.join(root, 'stage'), launcherRoot = path.join(root, 'inputs');
  fs.mkdirSync(destination); fs.mkdirSync(stage);
  write(destination, 'Autograde IDE.exe', 'native launcher');
  for (const name of windowsWslInstallerFiles) write(launcherRoot, `windows/${name}`, `installer input: ${name}`);
  const calls = [];
  const options = {destination, stage, launcherRoot, extensionVersion: metadata.extensionVersion, powershell: 'powershell.exe',
    run(command, args, spawnOptions) {
      calls.push({command, args, spawnOptions});
      const output = args[args.indexOf('-OutputDirectory') + 1];
      write(output, 'Autograde IDE.exe', 'managed WSL launcher');
      write(output, 'Autograde Launcher Checks.exe', 'managed WSL checks');
      write(output, 'launcher-version.json', JSON.stringify({schema: 1, extensionVersion: metadata.extensionVersion,
        assemblyVersion: `${metadata.extensionVersion}.0`}));
      write(output, 'AssemblyInfo.cs', 'build-only');
      write(output, 'launcher.json', 'private operator settings');
    }};
  return {root, options, calls};
}

test('Windows sends the public digest to the WSL compiler and rejects an unpaired launcher', t => {
  const {options, calls} = wslFixture(t);
  const profilePin = '1'.repeat(64);
  assert.throws(() => bundleWindowsWslLauncher({...options, profilePin: '../test'}), /institution pin/);
  assert.equal(calls.length, 0);
  assert.throws(() => bundleWindowsWslLauncher({...options, profilePin}), /institution profiles differ/);
  assert.deepEqual(calls[0].args.slice(-3), ['-InstitutionProfileSha256', profilePin, '-RunChecks']);
  assert.ok(!fs.existsSync(path.join(options.destination, 'wsl')));
  const paired = wslFixture(t).options;
  bundleWindowsWslLauncher({...paired, profilePin, run(...args) {
    paired.run(...args);
    const file = path.join(paired.stage, 'wsl-launcher/launcher-version.json');
    fs.writeFileSync(file, JSON.stringify({...JSON.parse(fs.readFileSync(file)), institutionProfileSha256: profilePin}));
  }});
  assert.equal(JSON.parse(fs.readFileSync(path.join(paired.destination, 'wsl/launcher-version.json'))).institutionProfileSha256, profilePin);
});

test('Windows packages always build and check a matching WSL launcher with only explicit installer inputs', t => {
  const {options, calls} = wslFixture(t);
  write(options.launcherRoot, 'windows/device.json', 'private token');
  assert.deepEqual(bundleWindowsWslLauncher(options), windowsWslSupport());
  assert.equal(calls.length, 1);
  assert.equal(calls[0].command, 'powershell.exe');
  assert.deepEqual(calls[0].args, ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
    path.join(options.launcherRoot, 'windows/Build-Launcher.ps1'), '-OutputDirectory', path.join(options.stage, 'wsl-launcher'),
    '-ExtensionVersion', metadata.extensionVersion, '-RunChecks']);
  assert.deepEqual(calls[0].spawnOptions, {stdio: 'inherit'});
  assert.deepEqual(fs.readdirSync(path.join(options.destination, 'wsl')).sort(),
    [...windowsWslInstallerFiles, 'Autograde IDE.exe', 'Autograde Launcher Checks.exe', 'launcher-version.json'].sort());
  assert.equal(fs.readFileSync(path.join(options.destination, 'Autograde IDE.exe'), 'utf8'), 'native launcher');
  assert.equal(fs.readFileSync(path.join(options.destination, 'wsl/Autograde IDE.exe'), 'utf8'), 'managed WSL launcher');
  const version = JSON.parse(fs.readFileSync(path.join(options.destination, 'wsl/launcher-version.json'), 'utf8'));
  assert.equal(version.assemblyVersion, `${metadata.extensionVersion}.0`);
  assert.equal(fs.existsSync(path.join(options.destination, 'wsl/launcher.json')), false);
});

test('WSL compiler or lifecycle-check failure preserves staged output without publishing a launcher', t => {
  const {options} = wslFixture(t);
  options.run = (_command, args) => {
    write(args[args.indexOf('-OutputDirectory') + 1], 'compile-error.log', 'failed');
    throw new Error('WSL launcher checks failed');
  };
  assert.throws(() => bundleWindowsWslLauncher(options), /checks failed/);
  assert.equal(fs.existsSync(path.join(options.destination, 'wsl')), false);
  assert.equal(fs.readFileSync(path.join(options.stage, 'wsl-launcher/compile-error.log'), 'utf8'), 'failed');
  assert.equal(fs.readFileSync(path.join(options.destination, 'Autograde IDE.exe'), 'utf8'), 'native launcher');
});

test('missing artifacts and mismatched WSL versions prevent packaging', async t => {
  for (const failure of ['missing-checks', 'wrong-version']) await t.test(failure, t => {
    const {options} = wslFixture(t), original = options.run;
    options.run = (...args) => {
      original(...args);
      const compiled = path.join(options.stage, 'wsl-launcher');
      if (failure === 'missing-checks') fs.unlinkSync(path.join(compiled, 'Autograde Launcher Checks.exe'));
      else write(compiled, 'launcher-version.json', JSON.stringify({schema: 1, extensionVersion: '0.0.1', assemblyVersion: '0.0.1.0'}));
    };
    assert.throws(() => bundleWindowsWslLauncher(options), failure === 'missing-checks' ? /ENOENT/ : /version/);
    assert.equal(fs.existsSync(path.join(options.destination, 'wsl')), false);
  });
});

test('WSL packaging never overwrites previous outputs or builds without complete installer sources', async t => {
  for (const failure of ['destination-exists', 'build-exists', 'installer-missing']) await t.test(failure, t => {
    const {options, calls} = wslFixture(t);
    let previous;
    if (failure === 'destination-exists') previous = write(options.destination, 'wsl/keep.txt', 'preserved');
    else if (failure === 'build-exists') previous = write(options.stage, 'wsl-launcher/keep.txt', 'preserved');
    else fs.unlinkSync(path.join(options.launcherRoot, 'windows/Install-Shortcut.ps1'));
    assert.throws(() => bundleWindowsWslLauncher(options));
    assert.equal(calls.length, 0);
    if (previous) assert.equal(fs.readFileSync(previous, 'utf8'), 'preserved');
  });
});

test('public Windows packaging refuses non-Windows build hosts', { skip: process.platform === 'win32' }, () => {
  assert.throws(() => packageWindows({}), /Windows x64/);
});
