import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { agentDependency, assertClassroomPath, prepareClassroomEditor, prepareDesktopRuntime } from './classroom-runtime.mjs';
import { distributionInventory } from './distribution-inventory.mjs';
import { collectProductionDependencies } from './package-macos.mjs';

const host = 'out/vs/platform/agentHost/node/';
const sdk = ['@github/copilot-sdk', '@vscode/copilot-api', '@anthropic-ai/sdk'];
function fixture(t, prefix = 'ag-runtime-') {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), prefix)));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const write = (relative, text) => {
    const file = path.join(root, relative);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, typeof text === 'string' ? text : JSON.stringify(text));
  };
  write('package.json', { type: 'module', name: 'editor', version: '1.0.0', dependencies: {
    ...Object.fromEntries(sdk.map(name => [name, '1'])), retained: '1' }, devDependencies: { '@openai/codex': '1' } });
  write('product.json', { defaultChatAgent: { extensionId: 'GitHub.Copilot' }, agentSdks: { mock: true },
    target: 'system', appCenter: { linux: 'https://invalid.example/crashes' }, aiConfig: { ariaKey: 'unused' },
    updateUrl: 'https://invalid.example/update', extensionsGallery: { serviceUrl: 'https://invalid.example/gallery' } });
  write('node_modules/retained/package.json', { name: 'retained', version: '1', license: 'MIT' });
  write('node_modules/retained/LICENSE', 'retain this notice');
  const hostMain = [
    ...['CopilotAgent','ClaudeAgent','CodexAgent'].map(name => 'import { ' + name + ' } from "./provider.js";'),
    'export function start() {',
    '    providerService.registerProvider(instantiationService.createInstance(CopilotAgent));',
    '    if (true) {',
    '      providerService.registerProvider(instantiationService.createInstance(ClaudeAgent));',
    '      providerService.registerProvider(instantiationService.createInstance(CodexAgent));',
    '      disposables.add(agentConfigurationService.onDidRootConfigChange(registerCodexIfEnabled));',
    '    }', '    return "workbench";', '}'].join('\r\n');
  for (const file of ['agentHostMain.js','agentHostServerMain.js']) write(host + file, hostMain);
  write(host + 'agentSdkDownloader.js', [
    'export class Downloader {', '  isAvailable(pkg) {', '    return true;', '  }',
    '  async resolveInstalledSdkRoot(pkg) {', '    return "/external";', '  }',
    '  async loadSdkRoot(pkg, token) {', '    return "download";', '  }','}'].join('\n'));
  write(host + 'claude/claudeAgentSdkService.js', 'export class Service {\n  async _loadSdk(allowDownload = true) {\n    return import("@anthropic-ai/claude-agent-sdk");\n  }\n}');
  write(host + 'codex/codexSdk.js', 'async function defaultResolveCodexPackageJsonPath() {\n  return "module";\n}\nexport { defaultResolveCodexPackageJsonPath };');
  for (const [name, bindings, dep] of [
    ['shared/copilotApiService', 'CAPIClient, RequestType', '@vscode/copilot-api'],
    ['copilot/copilotAgent', 'CopilotClient, RuntimeConnection'],
    ['copilot/copilotPermissionAttribution', 'createAttributedPermissionResult'],
    ['copilot/localModelBridge/shim/copilotRequestHandler', 'CopilotRequestHandler'],
  ]) write(host + name + '.js', 'import { ' + bindings + ' } from "' + (dep ?? sdk[0]) + '";\nexport { ' + bindings + ' };');
  return { root, write, load: name => import(pathToFileURL(path.join(root, host + name + '.js'))),
    read: name => fs.readFileSync(path.join(root, name), 'utf8') };
}

const desktop = {
  argv: 'out/vs/platform/environment/node/argvHelper.js',
  cli: 'out/vs/code/node/cli.js',
  network: 'out/vs/base/common/network.js',
  renderer: 'out/vs/workbench/workbench.desktop.main.js',
};

function desktopFixture(t) {
  const f = fixture(t, 'ag-runtime 앱 #-');
  const parse = (name, skip) => [
    'export function ' + name + '(argv) {',
    '  let args = argv.slice(' + skip + ');',
    '  if (process.env["VSCODE_DEV"]) {',
    '    args = stripAppPath(args) || [];',
    '  }',
    '  return args;',
    '}',
  ].join('\r\n');
  f.write(desktop.argv, ['import { resolve } from "node:path";', parse('main', 1), parse('cli', 2),
    '//# sourceMappingURL=argv.js.map'].join('\r\n'));
  f.write(desktop.cli, 'let cliProcessMain = "./vs/code/node/cliProcessMain.js";\nexport default await import(cliProcessMain);');
  f.write('out/vs/code/node/cliProcessMain.js', 'export const loaded = true;');
  for (const file of [desktop.network, desktop.renderer]) {
    f.write(file, 'export default ["vs/../../node_modules.asar","vs/../../node_modules.asar.unpacked"];');
  }
  return { ...f, load: name => import(pathToFileURL(path.join(f.root, name))) };
}

test('packaged Electron and CLI discard only their own app argument, preserving the workspace and switches', async t => {
  const { root, read, load } = desktopFixture(t);
  prepareDesktopRuntime(root);
  const { main, cli } = await load(desktop.argv);
  const workspace = path.join(root + '-other', '학생 과제');
  for (const [parse, prefix] of [[main, ['electron']], [cli, ['electron', path.join(root, 'out/cli.js')]]]) {
    const rest = ['--user-data-dir', path.join(root, 'r/user-data'), '--new-window', workspace];
    assert.deepEqual(parse([...prefix, root, ...rest]), rest);
    assert.deepEqual(parse([...prefix, ...rest]), rest);
    assert.deepEqual(parse([...prefix, workspace]), [workspace]);
    assert.deepEqual(parse([...prefix, root + '-other', root]), [root + '-other', root]);
    assert.deepEqual(parse(prefix), []);
  }
  assert.doesNotMatch(read(desktop.argv), /sourceMappingURL|VSCODE_DEV/);
  assert.equal((await load(desktop.cli)).default.loaded, true);
  for (const file of [desktop.network, desktop.renderer]) {
    assert.deepEqual((await load(file)).default, ['vs/../../node_modules', 'vs/../../node_modules']);
  }
  assert.deepEqual(JSON.parse(read('out/nls.messages.json')), []);
});

test('unexpected desktop build output is rejected before any script or message index is replaced', async t => {
  for (const [name, file, alter, pattern] of [
    ['missing CLI argument guard', desktop.argv, text => text.replace('VSCODE_DEV', 'UNKNOWN'), /main and CLI/],
    ['changed CLI entry', desktop.cli, text => text.replace('cliProcessMain.js', 'renamed.js'), /packaged CLI/],
    ['missing ASAR location', desktop.network, text => text.replace('.asar.unpacked', ''), /module location/],
    ['duplicate renderer location', desktop.renderer, text => text + '"vs/../../node_modules.asar";', /module location/],
  ]) await t.test(name, t => {
    const { root, write, read } = desktopFixture(t);
    write(file, alter(read(file)));
    const before = Object.values(desktop).map(read);
    assert.throws(() => prepareDesktopRuntime(root), pattern);
    assert.deepEqual(Object.values(desktop).map(read), before);
    assert.equal(fs.existsSync(path.join(root, 'out/nls.messages.json')), false);
  });
});

test('packaging refuses a shared renderer inode and preserves an existing message index', t => {
  const { root, write, read } = desktopFixture(t);
  const alias = path.join(root, 'renderer-alias');
  const before = read(desktop.argv);
  fs.linkSync(path.join(root, desktop.renderer), alias);
  assert.throws(() => prepareDesktopRuntime(root), /Invalid staged/);
  fs.unlinkSync(alias);
  write('out/nls.messages.json', ['existing']);
  assert.throws(() => prepareDesktopRuntime(root), { code: 'EEXIST' });
  assert.deepEqual(JSON.parse(read('out/nls.messages.json')), ['existing']);
  assert.equal(read(desktop.argv), before);
});

test('editor dependency walk excludes provider packages and their exclusive dependencies, not shared libraries', t => {
  const {root, write} = fixture(t);
  for (const name of sdk) write('node_modules/' + name + '/package.json', {name, dependencies: {exclusive:'1'}});
  assert.deepEqual([...collectProductionDependencies(root, root)].sort(), ['node_modules/retained/LICENSE','node_modules/retained/package.json']);
  write('node_modules/retained/package.json', {name:'retained', dependencies:{'@github/copilot-sdk':'1'}});
  assert.throws(() => collectProductionDependencies(root, root), /Unexpected dependency/);
  for (const name of [...sdk,'@github/copilot-sdk-linux-x64','@anthropic-ai/claude-agent-sdk','@openai/codex-win32-x64']) {
    assert.ok(agentDependency(name));
    assert.throws(() => assertClassroomPath('extensions/foo/node_modules/' + name + '/bin/agent'), /Agent SDK/);
  }
  for (const name of ['vscode-jsonrpc','@vscode/proxy-agent','@github/other']) assert.equal(agentDependency(name),false);
});

test('both built-in hosts stay loadable, onboarding works, provider calls and downloads fail locally', async t => {
  const {root, load, read} = fixture(t);
  prepareClassroomEditor(root);
  assert.deepEqual(JSON.parse(read('package.json')).dependencies, {retained:'1'});
  assert.deepEqual(JSON.parse(read('product.json')), {defaultChatAgent:{extensionId:'GitHub.Copilot'}});
  assert.equal(read('node_modules/retained/LICENSE'), 'retain this notice');
  for (const hostName of ['agentHostMain','agentHostServerMain']) assert.equal((await load(hostName)).start(),'workbench');
  const dl = new (await load('agentSdkDownloader')).Downloader();
  assert.equal(dl.isAvailable(),false);
  assert.equal(await dl.resolveInstalledSdkRoot(),undefined);
  await assert.rejects(dl.loadSdkRoot(), /disabled/);
  await assert.rejects(new (await load('claude/claudeAgentSdkService')).Service()._loadSdk(), /disabled/);
  await assert.rejects((await load('codex/codexSdk')).defaultResolveCodexPackageJsonPath(), /disabled/);
  for (const [name, ctor] of [['shared/copilotApiService','CAPIClient'], ['copilot/copilotAgent','CopilotClient'],
    ['copilot/localModelBridge/shim/copilotRequestHandler','CopilotRequestHandler']]) {
    const module = await load(name);
    assert.throws(() => new module[ctor](), /disabled/);
  }
  const permission = await load('copilot/copilotPermissionAttribution');
  assert.throws(() => permission.createAttributedPermissionResult(), /disabled/);
});

test('unrecognized provider edits and linked sources cannot produce a partial overlay', t => {
  const {root, write, read} = fixture(t);
  const before = read('package.json');
  const target = host + 'shared/copilotApiService.js';
  write(target, 'import { Unknown } from "@vscode/copilot-api";');
  assert.throws(() => prepareClassroomEditor(root), /Review changed/);
  assert.equal(read('package.json'),before);
  fs.linkSync(path.join(root,target),path.join(root,'alias'));
  assert.throws(() => prepareClassroomEditor(root), /Invalid staged/);
  assert.equal(read('package.json'),before);
});

test('inventory blocks hidden SDK aliases and dormant binaries even without a manifest', t => {
  const {root,write} = fixture(t);
  write('extensions/language/node_modules/aliased/package.json',{name:'@vscode/copilot-api'});
  assert.throws(() => distributionInventory(root,{}), /alias/);
  write('extensions/language/node_modules/aliased/package.json',{name:'other'});
  write('nested/node_modules/@github/copilot-sdk-win32-x64/copilot.exe','stub');
  assert.throws(() => distributionInventory(root,{}), /Agent SDK/);
});
