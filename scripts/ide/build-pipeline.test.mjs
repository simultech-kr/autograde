import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { parseOptions, assertBuildHost, compileSteps, nativeBuildEnvironment, sha256 } from './build-runtime.mjs';
import { verifyReports, buildTargets } from './finalize-artifacts.mjs';

const expected = { sourceRevision: 'a'.repeat(40), extensionVersion: '0.5.14',
  upstream: { repository: 'https://github.com/microsoft/vscode.git', tag: '1.143.0', commit: 'b'.repeat(40), node: '26.13.0', sourceNode: '24.18.0' } };

function fixture(t, standaloneLauncher = true) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'autograde-build-inventory-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  for (const [target, definition] of Object.entries(buildTargets)) {
    if (target === 'windows-launcher' && !standaloneLauncher) continue;
    const folder = path.join(directory, target); fs.mkdirSync(folder);
    const report = { schema: 1, status: 'release-candidate', sourceDirty: false, buildTarget: target, ...expected,
      host: { platform: definition.platform, architecture: definition.architecture, node: expected.upstream.node },
      includeWsl: target === 'linux-x64',
      checks: [...definition.checks, ...(target === 'windows-x64' && !standaloneLauncher ? ['windows-wsl2-launcher-checks'] : [])].map(name => ({ name, result: 'passed' })),
      acceptance: { productionReady: false, institution: 'not-tested', windowsWsl2: 'not-tested' }, artifacts: [] };
    for (const kind of definition.artifacts) {
      const name = `Autograde-IDE-0.5.14-${kind}.zip`, file = path.join(folder, name);
      fs.writeFileSync(file, `synthetic archive for ${kind}`);
      const digest = sha256(file);
      fs.writeFileSync(`${file}.sha256`, `${digest}  ${name}\n`);
      report.artifacts.push({ target: kind, file: name, bytes: fs.statSync(file).size, sha256: digest });
    }
    fs.writeFileSync(path.join(folder, `build-${target}.json`), JSON.stringify(report));
  }
  return directory;
}

function editReport(input, target, change) {
  const file = path.join(input, target, `build-${target}.json`), report = JSON.parse(fs.readFileSync(file, 'utf8'));
  change(report); fs.writeFileSync(file, JSON.stringify(report));
}

test('candidate publication requires one explicitly verified institution across every payload', t => {
  const input = fixture(t, false);
  const institutionProfileSha256 = '1'.repeat(64);
  const required = {...expected, institutionProfileSha256};
  assert.throws(() => verifyReports(input, required), /Institution/);
  for (const [target, kinds] of Object.entries({'windows-x64':['windows'], 'linux-x64':['linux', 'wsl'], 'macos-arm64':['macos']})) {
    editReport(input, target, report => {
      report.institutionProfileSha256 = institutionProfileSha256;
      report.checks.push(...['institution-profile', ...kinds.map(name => name + '-institution-profile')].map(name => ({name, result: 'passed'})));
    });
  }
  assert.equal(verifyReports(input, required).length, 3);
  assert.throws(() => verifyReports(input, expected), /Institution/);
  assert.throws(() => verifyReports(input, {...expected, institutionProfileSha256:'0'.repeat(64)}), /Institution/);
  editReport(input, 'linux-x64', report => report.checks.pop());
  assert.throws(() => verifyReports(input, required), /Institution/);
  editReport(input, 'linux-x64', report => {
    report.checks.push({name:'wsl-institution-profile', result:'passed'});
    report.institutionProfileSha256 = '2'.repeat(64);
  });
  assert.throws(() => verifyReports(input, required), /Institution/);
});

test('native host checks reject wrong architecture, OS or Node', () => {
  assert.doesNotThrow(() => assertBuildHost('macos-arm64', expected.upstream, { platform: 'darwin', arch: 'arm64', versions: { node: '26.13.0' } }));
  assert.throws(() => assertBuildHost('linux-x64', expected.upstream, { platform: 'darwin', arch: 'x64', versions: { node: '24.18.0' } }), /native operating system/);
  assert.throws(() => assertBuildHost('linux-x64', expected.upstream, { platform: 'linux', arch: 'arm64', versions: { node: '24.18.0' } }), /native operating system/);
  assert.throws(() => assertBuildHost('linux-x64', expected.upstream, { platform: 'linux', arch: 'x64', versions: { node: '22.0.0' } }), /pinned Node/);
  assert.throws(() => parseOptions(['--target', 'linux-x64']), /Specify/);
});
test('native build children use the pinned distribution and retain version checks and lifecycle scripts', () => {
  const inherited = { Path: '/wrong/node/bin:/usr/bin', VSCODE_SKIP_NODE_VERSION_CHECK: '1', VSCODE_SKIP_POSTINSTALL: '1',
    NPM_CONFIG_TARGET: '1.0.0', npm_config_arch: 'arm64', npm_config_runtime: 'node', npm_config_disturl: 'https://invalid.example',
    npm_config_nodedir: '/wrong/headers', npm_config_ignore_scripts: 'true', NODE_OPTIONS: '--require /wrong/preload.js', SAFE: 'retained' };
  const env = nativeBuildEnvironment('/official/node/bin/node', 4096, inherited, 'linux');
  assert.equal(env.PATH, '/official/node/bin:/wrong/node/bin:/usr/bin');
  assert.equal(env.Path, undefined);
  for (const name of ['VSCODE_SKIP_NODE_VERSION_CHECK', 'VSCODE_SKIP_POSTINSTALL', 'NPM_CONFIG_TARGET', 'npm_config_arch', 'npm_config_runtime', 'npm_config_disturl', 'npm_config_nodedir']) assert.equal(env[name], undefined, name);
  assert.equal(env.npm_config_ignore_scripts, 'false');
  assert.equal(env.NODE_OPTIONS, '--max-old-space-size=4096');
  assert.equal(env.SAFE, 'retained');
  assert.equal(inherited.npm_config_ignore_scripts, 'true');
});
test('candidate inventory verifies distinct source and build Node pins and the compatibility check', t => {
  const input = fixture(t);
  editReport(input, 'linux-x64', report => { report.upstream.sourceNode = '26.13.0'; });
  assert.throws(() => verifyReports(input, expected), /sourceNode mismatch/);
  editReport(input, 'linux-x64', report => { report.upstream.sourceNode = expected.upstream.sourceNode; report.host.node = '24.18.0'; });
  assert.throws(() => verifyReports(input, expected), /host Node/);
  editReport(input, 'linux-x64', report => { report.host.node = expected.upstream.node; report.checks = report.checks.filter(check => check.name !== 'managed-node-build-compatibility'); });
  assert.throws(() => verifyReports(input, expected), /Missing required build check/);
});
test('source checking precedes emit, preserves cache reuse and includes Monaco checking', () => {
  const steps = compileSteps('/source', 4096), names = steps.map(([name]) => name);
  assert.ok(names.indexOf('code-oss-source-typecheck') < names.indexOf('code-oss-client-compile'));
  assert.ok(steps.find(([name]) => name === 'code-oss-source-typecheck')[1].includes('/source/src/tsconfig.typecheck.tsbuildinfo'));
  assert.ok(steps.find(([name]) => name === 'code-oss-client-compile')[1].includes('compile-client'));
  assert.ok(names.includes('code-oss-monaco-typecheck'));
});
test('uncommitted source cannot be attested as a candidate', t => {
  const input = fixture(t);
  editReport(input, 'windows-x64', report => { report.sourceDirty = true; });
  assert.throws(() => verifyReports(input, expected), /clean committed source/);
});

test('complete inventory accepts all native platforms and a separately verified WSL2 launcher', t => {
  const builds = verifyReports(fixture(t), expected);
  assert.equal(builds.length, 4);
  assert.equal(builds.flatMap(build => build.report.artifacts).length, 5);
});
test('bundled Windows launcher replaces the standalone report while the WSL runtime remains mandatory', t => {
  const input = fixture(t, false), builds = verifyReports(input, expected);
  assert.equal(builds.length, 3);
  assert.equal(builds.flatMap(build => build.report.artifacts).length, 4);
  assert.ok(builds.some(build => build.report.artifacts.some(artifact => artifact.target === 'windows-wsl2-payload')));
  fs.rmSync(path.join(input, 'windows-x64'), { recursive: true });
  assert.throws(() => verifyReports(input, expected), /three native platform/);
});

test('pairing rejects a missing Windows launcher or an unsuccessful bundled launcher check', t => {
  const input = fixture(t);
  fs.rmSync(path.join(input, 'windows-launcher'), { recursive: true });
  assert.throws(() => verifyReports(input, expected), /checked bundled Windows launcher|separate Windows launcher/);
  editReport(input, 'windows-x64', report => {report.checks.push({name:'windows-wsl2-launcher-checks', result:'failed'});});
  assert.throws(() => verifyReports(input, expected), /checked bundled Windows launcher|separate Windows launcher/);
  editReport(input, 'windows-x64', report => {report.checks.at(-1).result = 'passed';});
  assert.equal(verifyReports(input, expected).length, 3);
});

test('Linux reports cannot omit the WSL runtime, its packaging check or its CLI verification', t => {
  for (const change of [report => {report.includeWsl = false;}, report => {delete report.includeWsl;},
    report => {report.artifacts = report.artifacts.filter(artifact => artifact.target !== 'windows-wsl2-payload');},
    report => {report.checks = report.checks.filter(check => check.name !== 'package-wsl');},
    report => {report.checks = report.checks.filter(check => check.name !== 'wsl-packaged-cli-version');}]) {
    const input = fixture(t, false);
    editReport(input, 'linux-x64', change);
    assert.throws(() => verifyReports(input, expected), /WSL2 runtime payload|Missing or duplicate platform artifact|Missing required build check/);
  }
});

test('a supplied standalone launcher must still validate even when the native bundle includes one', t => {
  const input = fixture(t);
  editReport(input, 'windows-x64', report => {report.checks.push({name:'windows-wsl2-launcher-checks', result:'passed'});});
  assert.equal(verifyReports(input, expected).length, 4);
  editReport(input, 'windows-launcher', report => {report.extensionVersion = 'old-version';});
  assert.throws(() => verifyReports(input, expected), /same Autograde revision and extension version/);
});

for (const [target, kind] of [['linux-x64', 'linux'], ['linux-x64', 'wsl'], ['windows-x64', 'windows']]) {
  test(`a candidate requires its own successful ${kind} Python practice check`, t => {
    const name = kind + '-packaged-local-python';
    for (const standalone of [true, false]) {
      const input = fixture(t, standalone);
      editReport(input, target, report => {
        report.checks.find(check => check.name === name).result = 'failed';
      });
      assert.throws(() => verifyReports(input, expected), new RegExp('Missing required build check: ' + name));
      if (kind !== 'linux') {
        editReport(input, target, report => report.checks.push({name, result:'passed'}));
        assert.throws(() => verifyReports(input, expected), new RegExp('Duplicate Python check: ' + name));
      }
      editReport(input, target, report => {
        report.checks = report.checks.filter(check => check.name !== name);
      });
      assert.throws(() => verifyReports(input, expected), new RegExp('Missing required build check: ' + name));
    }
  });
}

test('pairing rejects version skew or missing policy compilation', t => {
  const input = fixture(t);
  editReport(input, 'linux-x64', report => { report.extensionVersion = '0.5.13'; });
  assert.throws(() => verifyReports(input, expected), /same Autograde revision and extension version/);
  editReport(input, 'linux-x64', report => { report.extensionVersion = expected.extensionVersion; report.checks = report.checks.filter(check => check.name !== 'teacher-only-policy-overlay'); });
  assert.throws(() => verifyReports(input, expected), /Missing required build check/);
});

test('pairing rejects modified archive bytes or checksum sidecar', t => {
  const input = fixture(t), target = path.join(input, 'windows-launcher');
  const archive = fs.readdirSync(target).find(file => file.endsWith('.zip'));
  fs.appendFileSync(path.join(target, archive), 'modified');
  assert.throws(() => verifyReports(input, expected), /size\/hash mismatch/);
  const clean = fixture(t), cleanTarget = path.join(clean, 'windows-launcher');
  fs.writeFileSync(path.join(cleanTarget, `${archive}.sha256`), `${'0'.repeat(64)}  ${archive}\n`);
  assert.throws(() => verifyReports(clean, expected), /sidecar mismatch/);
});

test('inventory cannot promote candidates or accept foreign native builds', t => {
  const input = fixture(t);
  editReport(input, 'linux-x64', report => { report.acceptance.productionReady = true; });
  assert.throws(() => verifyReports(input, expected), /cannot certify/);
  editReport(input, 'linux-x64', report => { report.acceptance.productionReady = false; report.host.platform = 'darwin'; });
  assert.throws(() => verifyReports(input, expected), /platform\/architecture mismatch/);
});

test('inventory rejects duplicate payload targets and escaping archive names', t => {
  const input = fixture(t);
  editReport(input, 'linux-x64', report => { report.artifacts[1].target = 'linux-native'; });
  assert.throws(() => verifyReports(input, expected), /duplicate platform artifact/);
  const clean = fixture(t);
  editReport(clean, 'windows-launcher', report => { report.artifacts[0].file = '../outside.zip'; });
  assert.throws(() => verifyReports(clean, expected), /Unsafe/);
});
