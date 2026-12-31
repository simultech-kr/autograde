// Build just the platform-specific files for a verified, already compiled Linux
// classroom evaluation. Keep the same seat check and policy as a full WSL build.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { wslManifest, writeWslRuntime } from '../../ide/code-oss/package-wsl.mjs';
import { windowsWslInstallerFiles } from '../../ide/code-oss/package-windows.mjs';
import { applyInstitutionProfile } from '../../ide/code-oss/distribution-inventory.mjs';
import { readBuildInstitution, verifyBuiltInstitution } from './build-institution.mjs';
import { build } from './package-windows-classroom-check.mjs';

const home = fileURLToPath(new URL('../../', import.meta.url));
export function writeTools(output, linux, profileFile) {
  const pin = JSON.parse(fs.readFileSync(path.join(home, 'ide/code-oss/upstream.json')));
  if (linux?.schema !== 1 || linux.platform !== 'linux' || linux.arch !== 'x64' ||
      linux.extensionVersion !== '0.5.41' || linux.version !== pin.tag || linux.nodeVersion !== pin.node ||
      linux.upstreamCommit !== pin.commit || process.versions.node !== pin.node ||
      linux.executable !== 'editor/electron/autograde-ide' || linux.lifecycle !== 'shared' ||
      linux.policy !== 'standard' || linux.distribution !== 'linux-desktop-shared-lab') {
    throw new Error('Expected the checked Linux desktop evaluation');
  }
  const institution = readBuildInstitution(profileFile);
  const manifest = wslManifest({...linux, binaryName: 'autograde-ide'});
  const version = {schema:1, extensionVersion:manifest.extensionVersion, assemblyVersion:manifest.extensionVersion + '.0'};
  if (institution) version.institutionProfileSha256 = manifest.institutionProfileSha256 = institution.sha256;
  fs.mkdirSync(output, {mode:0o700});
  writeWslRuntime(output, manifest);
  const runtime = path.join(output, 'autograde');
  if (institution) {
    applyInstitutionProfile(runtime, institution.file);
    verifyBuiltInstitution(runtime, institution);
  }
  const kit = build(path.join(output, 'windows-check'), home,
    {embedded: true, expectedVersion: manifest.extensionVersion, archive0541: true});
  return { version, kit, launcher:windowsWslInstallerFiles };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [output, profile] = process.argv.slice(2);
  console.log(JSON.stringify(writeTools(output, JSON.parse(fs.readFileSync(0, 'utf8')), profile)));
}
