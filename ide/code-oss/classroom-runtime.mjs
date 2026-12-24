// Applied to the copied Code-OSS tree before inventory and signing. Never
// change upstream checkout, dependencies or third-party license documents.
import * as fs from 'node:fs';
import * as path from 'node:path';

const sdk = /^(?:@github\/copilot(?:-sdk)?(?:-[a-z0-9-]+)?|@vscode\/copilot-api|@anthropic-ai\/(?:sdk|claude-agent-sdk(?:-[a-z0-9-]+)?)|@openai\/codex(?:-[a-z0-9-]+)?)$/i;
export const agentDependency = name => typeof name === 'string' && sdk.test(name);
export function assertClassroomPath(file) {
  const parts = file.split('/');
  for (let i = 0; i < parts.length; ++i) {
    if (parts[i].toLowerCase() === 'node_modules' && agentDependency(parts.slice(i + 1, i + 3).join('/'))) {
      throw new Error('Agent SDK found in classroom runtime: ' + file);
    }
  }
}

const host = 'out/vs/platform/agentHost/node/';
const blocked = 'throw new Error("AI agents are disabled in Autograde IDE");';
const changed = '/* Autograde classroom: built-in agent providers disabled. */';
function once(source, expression, replacement, label) {
  const matches = [...source.matchAll(expression)];
  if (matches.length !== 1) throw new Error('Review changed Code-OSS integration: ' + label);
  return source.replace(expression, replacement);
}

function disableProviders(text) {
  // Remove the entire registration branch (including the dynamic configuration
  // listener) in both Node hosts. Keep their IPC, file and logging services.
  for (const name of ['CopilotAgent', 'ClaudeAgent', 'CodexAgent']) {
    text = once(text, new RegExp('^import\\s+\\{\\s*' + name + '\\s*\\}\\s+from\\s+["\'][^"\']+["\'];', 'gm'), '', name);
  }
  return once(text, /^    providerService\.registerProvider\(instantiationService\.createInstance\(CopilotAgent\)\);[\s\S]*?^      disposables\.add\(agentConfigurationService\.onDidRootConfigChange\([^\n]*\n    \}/gm,
    registration => {
      for (const name of ['ClaudeAgent', 'CodexAgent']) {
        if (!registration.includes('providerService.registerProvider(instantiationService.createInstance(' + name + '));')) {
          throw new Error('Review changed provider registration: ' + name);
        }
      }
      return '    ' + changed;
    }, 'agent providers');
}

// Keep the shared host's static imports linkable, including the API service
// used by non-agent code. No external package resolution or network fallback.
const replacements = {
  'shared/copilotApiService.js': [
    /^import\s*\{\s*CAPIClient,\s*RequestType\s*\}\s*from\s*["']@vscode\/copilot-api["'];/gm,
    'class CAPIClient { constructor() { ' + blocked + ' } }\nconst RequestType = Object.freeze({});'],
  'copilot/copilotAgent.js': [
    /^import\s*\{\s*CopilotClient,\s*RuntimeConnection\s*\}\s*from\s*["']@github\/copilot-sdk["'];/gm,
    'class CopilotClient { constructor() { ' + blocked + ' } }\nconst RuntimeConnection = Object.freeze({ forStdio() { ' + blocked + ' } });'],
  'copilot/copilotPermissionAttribution.js': [
    /^import\s*\{\s*createAttributedPermissionResult\s*\}\s*from\s*["']@github\/copilot-sdk["'];/gm,
    'function createAttributedPermissionResult() { ' + blocked + ' }'],
  'copilot/localModelBridge/shim/copilotRequestHandler.js': [
    /^import\s*\{\s*CopilotRequestHandler\s*\}\s*from\s*["']@github\/copilot-sdk["'];/gm,
    'class CopilotRequestHandler { constructor() { ' + blocked + ' } }'],
  'claude/claudeAgentSdkService.js': [
    /^  async _loadSdk\(allowDownload = true\) \{[\s\S]*?^  \}/gm,
    '  async _loadSdk() { ' + blocked + ' }'],
  'codex/codexSdk.js': [
    /^async function defaultResolveCodexPackageJsonPath\(\) \{[\s\S]*?^\}/gm,
    'async function defaultResolveCodexPackageJsonPath() { ' + blocked + ' }'],
};
function disableDownloads(text) {
  for (const [method, body] of [['isAvailable', 'return false;'], ['resolveInstalledSdkRoot', 'return void 0;'], ['loadSdkRoot', blocked]]) {
    text = once(text, new RegExp('^  ((?:async )?' + method + '\\([^\\n)]*\\)) \\{[\\s\\S]*?^  \\}', 'gm'),
      '  $1 { ' + body + ' }', method);
  }
  return text;
}

function stagedFile(root, relative, limit = 8 * 1024 * 1024) {
  let file = root;
  for (const part of relative.split('/')) {
    const parent = fs.lstatSync(file);
    if (!parent.isDirectory() || parent.isSymbolicLink()) throw new Error('Expected a real editor directory');
    file = path.join(file, part);
  }
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.nlink !== 1 || stat.size > limit) {
    throw new Error('Invalid staged editor file: ' + relative);
  }
  return file;
}

// Electron receives an explicit app directory on every platform. The source
// checkout normally drops that argument only in development mode. Match our
// bundled app exactly so a normal file or workspace argument is never lost.
function desktopArguments(text) {
  const before = /^  if \(process\.env\["VSCODE_DEV"\]\) \{\n    args = stripAppPath\(args\) \|\| \[\];\n  \}/gm;
  if ([...text.matchAll(before)].length !== 2) throw new Error('Review Code-OSS main and CLI arguments');
  return 'import { fileURLToPath as autogradeFilePath } from "node:url";\n' +
    'const autogradeApp = resolve(autogradeFilePath(new URL("../../../../../", import.meta.url)));\n' +
    text.replace(before, '  if (args[0] && resolve(args[0]) === autogradeApp) args.shift();');
}

// The shipped editor has plain node_modules on disk. Code-OSS normally uses
// ASAR in its built renderer, including TextMate/Oniguruma and tree-sitter.
function desktopModules(text) {
  for (const suffix of ['.asar', '.asar.unpacked']) {
    const before = JSON.stringify('vs/../../node_modules' + suffix);
    if (text.split(before).length !== 2) throw new Error('Review Code-OSS module location: ' + before);
    text = text.replace(before, '"vs/../../node_modules"');
  }
  return text;
}

export function prepareDesktopRuntime(editor) {
  const writes = new Map();
  const renderer = 'out/vs/workbench/workbench.desktop.main.js';
  for (const [name, transform] of [
    ['out/vs/platform/environment/node/argvHelper.js', desktopArguments],
    ['out/vs/code/node/cli.js', text => once(text, /cliProcessMain = "\.\/vs\/code\/node\/cliProcessMain\.js";/g,
      'cliProcessMain = "./cliProcessMain.js";', 'packaged CLI')],
    ['out/vs/base/common/network.js', desktopModules],
    [renderer, desktopModules],
  ]) {
    const file = stagedFile(editor, name, (name === renderer ? 48 : 8) * 1024 * 1024);
    const text = fs.readFileSync(file, 'utf8').replaceAll('\r\n', '\n').replace(/^\/\/# sourceMappingURL=.*$/gm, '');
    writes.set(file, transform(text));
  }
  // The selected bundle embeds its default messages at every call site.
  // Bootstrap also asks for the index of externalized strings in built mode.
  fs.writeFileSync(path.join(editor, 'out/nls.messages.json'), '[]\n', {flag: 'wx'});
  for (const [file, next] of writes) fs.writeFileSync(file, next);
}

export function prepareClassroomEditor(editor) {
  const writes = new Map();
  function rewrite(relative, transform) {
    const file = stagedFile(editor, relative);
    const next = transform(fs.readFileSync(file, 'utf8').replaceAll('\r\n', '\n'));
    writes.set(file, next);
  }
  rewrite('package.json', text => {
    const manifest = JSON.parse(text);
    for (const group of ['dependencies', 'optionalDependencies', 'peerDependencies', 'devDependencies']) {
      for (const name of Object.keys(manifest[group] ?? {})) if (agentDependency(name)) delete manifest[group][name];
    }
    delete manifest.copilotRuntimeVersion;
    return JSON.stringify(manifest, null, 2) + '\n';
  });
  rewrite('product.json', text => {
    const product = JSON.parse(text);
    // The pinned workbench checks defaultChatAgent at module load, even
    // with chat disabled. It is display metadata, not an installed SDK.
    for (const field of ['agentSdks', 'copilotVersions', 'target', 'appCenter', 'aiConfig', 'updateUrl', 'extensionsGallery']) delete product[field];
    return JSON.stringify(product, null, 2) + '\n';
  });
  const changes = new Map([['agentHostMain.js', disableProviders], ['agentHostServerMain.js', disableProviders],
    ['agentSdkDownloader.js', disableDownloads]]);
  for (const [name, [search, insert]] of Object.entries(replacements)) {
    changes.set(name, text => once(text, search, insert, name));
  }
  for (const [name, transform] of changes) {
    rewrite(host + name, text => {
      const next = transform(text).replace(/^\/\/# sourceMappingURL=.*$/gm, '');
      if (/providerService\.registerProvider\(instantiationService\.createInstance\(|["'](?:@vscode\/copilot-api|@github\/copilot-sdk|@anthropic-ai\/claude-agent-sdk|@openai\/codex\/package\.json)["']/.test(next)) {
        throw new Error('Unexpected remaining agent entry in ' + name);
      }
      return changed + '\n' + next;
    });
  }
  for (const [file, next] of writes) fs.writeFileSync(file, next);
}
