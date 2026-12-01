import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

// Both Code-OSS and VSIX builds verify the same offline payload before distribution.
export function practiceAssets(extensionRoot, manifestDigest) {
  const files = new Map();
  function add(relative, expectedDigest) {
    let directory = extensionRoot;
    const parts = relative.split('/');
    for (const part of parts.slice(0, -1)) {
      directory = path.join(directory, part);
      if (!fs.lstatSync(directory).isDirectory()) throw new Error('Invalid practice runtime directory: ' + relative);
    }
    const file = path.join(directory, parts.at(-1));
    if (!fs.lstatSync(file).isFile()) throw new Error('Invalid practice runtime file: ' + relative);
    const bytes = fs.readFileSync(file);
    if (expectedDigest !== undefined && sha256(bytes) !== expectedDigest) {
      throw new Error('Practice runtime checksum mismatch: ' + relative);
    }
    files.set(relative, bytes);
    return bytes;
  }
  const prefix = 'resources/local-python/';
  if (!/^[0-9a-f]{64}$/.test(manifestDigest)) throw new Error('Missing pinned practice runtime manifest');
  const lock = JSON.parse(add(prefix + 'runtime.json', manifestDigest));
  for (const [name, expected] of Object.entries(lock.files)) {
    if (!name.split('/').every(part => /^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/.test(part)) || !/^[0-9a-f]{64}$/.test(expected)) {
      throw new Error('Invalid practice runtime manifest entry');
    }
    add(prefix + name, expected);
  }
  for (const name of ['NOTICE.txt', 'CPython-LICENSE.txt', 'CPython-licenses.rst', 'musl-COPYRIGHT.txt', 'cloudlibc-LICENSE.txt',
    'wasi-libc-LICENSE.txt', 'wasi-libc-LICENSE-APACHE-LLVM.txt', 'wasi-libc-LICENSE-APACHE.txt', 'wasi-libc-LICENSE-MIT.txt']) {
    add(prefix + 'notices/' + name);
  }
  add('resources/local-practice-worker.mjs');
  return files;
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const root = fileURLToPath(new URL('../', import.meta.url));
  practiceAssets(root, JSON.parse(fs.readFileSync(path.join(root, 'package.json'))).autogradePythonManifestSha256);
}
