// Public, per-institution inputs. Store the normalized digest in build records,
// never the operator's local file name or the contents of rejected input.
import path from 'node:path';
import { readInstitutionProfile, institutionProfileSha256, loadInstitutionDefaults } from '../../ide/code-oss/institution-endpoint.mjs';

export function readBuildInstitution(file) {
  if (file === undefined) return null;
  if (typeof file !== 'string' || !file.trim()) throw new Error('Specify an institution profile file');
  const absolute = path.resolve(file);
  try {
    const profile = readInstitutionProfile(absolute);
    return { file: absolute, sha256: institutionProfileSha256(profile), profile };
  } catch {
    throw new Error('Invalid institution profile. Use a regular UTF-8 JSON file with a public institution ID and two distinct HTTPS origins.');
  }
}

export function assertBuildInstitution(institution) {
  if (institution && readBuildInstitution(institution.file).sha256 !== institution.sha256) {
    throw new Error('Institution profile changed during the build. Verify the input before retrying.');
  }
}

export function verifyBuiltInstitution(directory, institution) {
  if (!institution) return;
  assertBuildInstitution(institution);
  loadInstitutionDefaults(path.join(directory, 'runtime-settings.json'), institution.sha256);
}
