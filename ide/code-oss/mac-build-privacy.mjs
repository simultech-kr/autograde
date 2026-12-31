// Run on the private staging tree only, before signing or publishing an archive.
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import {pathToFileURL} from 'node:url';
import {execFileSync, spawnSync} from 'node:child_process';

const nativeOutput = /(?:^|\/)node_modules\/(?:@[^/]+\/)?[^/]+\/build\/Release\/(?:[^/]+\.node|spawn-helper)$/;
const sourceMarker = /\n\/\/# sourceURL=file:\/\/\/[^\r\n]+(?=\r?\n?$)/;
const inlineMap = Buffer.from('\n//# sourceMappingURL=data:application/json;base64,');

// A plaintext path scan cannot see build paths or embedded TypeScript inside
// inline maps. Only remove a terminal Code-OSS map for this precise module.
function compactModule(bytes, relative) {
  const offset = bytes.indexOf(inlineMap);
  if (offset === -1) return bytes;
  const encoded = bytes.subarray(offset + inlineMap.length).toString('utf8').replace(/\r?\n$/, '');
  const decoded = Buffer.from(encoded, 'base64');
  if (!offset || encoded !== decoded.toString('base64')) throw new Error('Invalid terminal source map');
  let map;
  try { map = JSON.parse(decoded); } catch { throw new Error('Invalid compiler source map'); }
  if (map?.version !== 3 || !Array.isArray(map.sources) || map.sources.length !== 1 ||
      typeof map.sources[0] !== 'string' || !map.sources[0].endsWith('/src/' + relative.slice(4, -3) + '.ts') ||
      typeof map.mappings !== 'string') throw new Error('Unexpected compiler source map');
  return bytes.subarray(0, offset + 1);
}

function stripCompilerSymbols(file) {
  // Do not modify vendor-signed binaries. Apple's linker emits ad-hoc signatures on arm64.
  const {status, stderr: summary} = spawnSync('/usr/bin/codesign', ['-d', '--verbose=2', file],
    {encoding: 'utf8'});
  if (status !== 0 || !/^Signature=adhoc$/m.test(summary)
      || !/flags=0x[0-9a-f]+\(adhoc,linker-signed\)/.test(summary)) {
    throw new Error('Expected a linker-signed local Mac build product');
  }
  execFileSync('/usr/bin/strip', ['-S', file]);
  // strip can remove the ad-hoc linker signature. Seal the copied bytes again.
  execFileSync('/usr/bin/codesign', ['--force', '--sign', '-', file], {stdio: 'pipe'});
  execFileSync('/usr/bin/codesign', ['--verify', '--strict', file]);
}

export function protectMacBuild(editor, source) {
  // Look for both path encodings. Never write the matched private paths to a report.
  const roots = [os.homedir(), source].filter(r => path.isAbsolute(r) && r !== path.parse(r).root);
  const needles = [...new Set(roots.flatMap(r => [r + '/', pathToFileURL(r).pathname + '/']))];
  const containsPath = bytes => needles.some(needle => bytes.includes(needle));
  const counts = {removedSourceUrls: 0, strippedNativeFiles: 0, removedInlineMaps: 0, removedMapBytes: 0};
  const root = fs.realpathSync(editor);
  if (root === fs.realpathSync(source) || !fs.lstatSync(editor).isDirectory()
      || !root.endsWith('/Contents/Resources/editor/app')) throw new Error('Expected staged Mac editor');
  function scan(folder) {
    for (const name of fs.readdirSync(folder)) {
      const file = path.join(folder, name);
      const stat = fs.lstatSync(file);
      if (stat.isSymbolicLink()) continue; // Origin and target already checked in runtimePlan.
      if (stat.isDirectory()) { scan(file); continue; }
      if (!stat.isFile() || stat.nlink !== 1 || stat.size > 256 * 1024 * 1024) {
        throw new Error('Expected an independent staged editor file');
      }
      let data = fs.readFileSync(file);
      const relative = path.relative(root, file);
      if (relative.startsWith('out/') && relative.endsWith('.js')) {
        const compact = compactModule(data, relative);
        if (compact !== data) {
          fs.writeFileSync(file, compact);
          counts.removedInlineMaps++;
          counts.removedMapBytes += data.length - compact.length;
          data = compact;
        }
      }
      if (!containsPath(data)) continue;
      if (relative.startsWith('out/') && relative.endsWith('.js')) {
        const text = data.toString('utf8');
        const marker = text.match(sourceMarker);
        if (marker && marker[0].endsWith('/src/' + relative.slice(4)) && Buffer.from(text).equals(data)) {
          fs.writeFileSync(file, text.replace(sourceMarker, '\n'));
          counts.removedSourceUrls++;
        }
      } else if (nativeOutput.test(relative)) {
        stripCompilerSymbols(file);
        counts.strippedNativeFiles++;
      }
      if (containsPath(fs.readFileSync(file))) {
        throw new Error('Local build path in staged editor file: ' + relative);
      }
    }
  }
  scan(root);
  return counts;
}
