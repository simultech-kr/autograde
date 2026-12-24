// Windows native and the Linux payload for Windows WSL2 have independent
// engines. Require a positive receipt before publishing either archive.
import {spawnSync} from 'node:child_process';
import path from 'node:path';

export function checkPythonPackage(payload, manifest, env, spawn = spawnSync) {
  const {status, stdout, error} = spawn(path.join(payload, manifest.node),
    [path.join(payload, 'autograde/check-python.mjs')],
    {cwd:payload, env, encoding:'utf8', windowsHide:true, timeout:100_000, killSignal:'SIGKILL', maxBuffer:64 * 1024});
  let check;
  try { check = JSON.parse(stdout); } catch { /* A silent exit or malformed report cannot certify the payload. */ }
  return verifyPythonReceipt(manifest, check, !error && status === 0);
}

export function verifyPythonReceipt(manifest, check, exitedNormally = true) {
  const target = manifest.platform === 'win32' ? 'windows-native' : 'wsl';
  const version = /^(\d+)\.(\d+)\.(\d+)$/.exec(manifest.extensionVersion);
  const legacy = version && +version[1] === 0 && (+version[2] < 5 || (+version[2] === 5 && +version[3] < 34));
  if (!version || !['win32','linux'].includes(manifest.platform) ||
      !exitedNormally || check?.ok !== true || check.check !== 'local-python' || check.package !== target ||
      check.extension !== manifest.extensionVersion || check.arch !== manifest.arch ||
      typeof check.python !== 'string' || !/^3\.12\.\d+$/.test(check.python) ||
      (!legacy && check.practiceExamples !== true) ||
      !['stdin', 'siblingImport', 'unicode', 'freshRun'].every(feature => check[feature] === true)) {
    const stage = ['package','assets','electron','practice','reset','examples'].includes(check?.stage) ? check.stage : 'report';
    throw new Error(`Packaged ${target} Python check failed (${stage}). Run the bundled Node with autograde/check-python.mjs in the staged package.`);
  }
  return check;
}
