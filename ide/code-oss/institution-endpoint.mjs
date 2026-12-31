// This module also ships in the read-only seat checker. Keep it independent
// of builder modules, machine settings, environment variables and the network.
import { createHash } from 'node:crypto';
import * as fs from 'node:fs';
import { isIP } from 'node:net';
import * as path from 'node:path';

const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const exact = (value, fields) => object(value) && Object.keys(value).length === fields.length &&
  fields.every(key => Object.hasOwn(value, key));
const domain = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const invalidOrigin = () => { throw new Error('Institution endpoints must be HTTPS DNS origins without credentials or paths'); };

function origin(raw) {
  // Check the spelling before URL parsing can remove path components, empty
  // credentials or query delimiters, or translate a numeric alias into an IP.
  const match = typeof raw === 'string' && raw.length <= 2048 &&
    /^https:\/\/([a-z0-9.-]+)(?::[1-9][0-9]{0,4})?\/?$/i.exec(raw);
  if (!match || match[1].length > 253 || !domain.test(match[1].toLowerCase())) invalidOrigin();
  let parsed;
  try { parsed = new URL(raw); } catch { invalidOrigin(); }
  if (parsed.hostname !== match[1].toLowerCase() || isIP(parsed.hostname)) invalidOrigin();
  return parsed.origin;
}

export function institutionProfile(value) {
  if (!exact(value, ['schema', 'institutionId', 'apiUrl', 'portalUrl']) ||
      value.schema !== 'autograde.ide-institution.v1' || typeof value.institutionId !== 'string' ||
      !/^[a-z0-9][a-z0-9-]{0,63}$/.test(value.institutionId)) {
    throw new Error('Institution profile must contain only public institution and endpoint fields');
  }
  const apiUrl = origin(value.apiUrl), portalUrl = origin(value.portalUrl);
  if (apiUrl === portalUrl) throw new Error('Institution API and portal must have different HTTPS origins');
  return { schema: value.schema, institutionId: value.institutionId, apiUrl, portalUrl };
}

export function institutionProfileSha256(value) {
  // The release manifest uses lexicographically sorted keys. Every value in
  // this closed schema is a string, so no nested canonicalizer is necessary.
  const profile = institutionProfile(value);
  return createHash('sha256').update(JSON.stringify(profile, Object.keys(profile).sort())).digest('hex');
}

export function verifyInstitutionDefaults(profile, defaults) {
  const { institutionId, apiUrl, portalUrl } = institutionProfile(profile);
  const servers = defaults?.['autograde.discovery.trustedServers'];
  if (!object(defaults) || defaults['autograde.serviceBaseUrl'] !== apiUrl ||
      defaults['autograde.studentPortalBaseUrl'] !== portalUrl || defaults['autograde.discovery.enabled'] !== true ||
      !Array.isArray(servers) || servers.length !== 1 ||
      !exact(servers[0], ['institutionId', 'displayName', 'apiUrl', 'portalUrl']) ||
      servers[0].institutionId !== institutionId || servers[0].displayName !== institutionId ||
      servers[0].apiUrl !== apiUrl || servers[0].portalUrl !== portalUrl) {
    throw new Error('Institution profile and packaged runtime settings differ');
  }
}

function readJson(file, limit, before = fs.lstatSync(file)) {
  const valid = info => info.isFile() && info.nlink === 1 && info.size > 0 && info.size <= limit;
  if (!valid(before)) throw new Error('Invalid settings file');
  const fd = fs.openSync(file, fs.constants.O_RDONLY | (process.platform === 'win32' ? 0 :
    fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK));
  try {
    const info = fs.fstatSync(fd);
    if (!valid(info) || info.dev !== before.dev || info.ino !== before.ino) throw new Error('Settings file changed');
    const buffer = Buffer.alloc(info.size + 1);
    const count = fs.readSync(fd, buffer, 0, buffer.length, 0);
    const after = fs.fstatSync(fd);
    if (count !== info.size || after.size !== count || info.ctimeMs !== after.ctimeMs) throw new Error('Settings file changed');
    return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, count)));
  } finally { fs.closeSync(fd); }
}

export function readInstitutionProfile(file) {
  return institutionProfile(readJson(file, 16 * 1024));
}

// Windows shortcuts compare the actual built-in extension release, not the
// Code-OSS product version or a manifest copied from a different payload.
export function verifyPackagedExtension(file, version) {
  const extension = readJson(file, 256 * 1024);
  if (!object(extension) || typeof version !== 'string' || !/^\d+\.\d+\.\d+$/.test(version) ||
      extension.version !== version || extension.name !== 'autograde-vscode' || extension.publisher !== 'autograde') {
    const error = new Error('설치된 확장 버전이 IDE와 맞지 않습니다. 같은 버전의 전체 설치본을 다시 준비하세요.');
    error.code = 'extension_mismatch';
    throw error;
  }
}

// Callers validate the directory chain before handing us runtime-settings.json.
// A profile must have a matching pin and vice versa. Never substitute another
// server if an institution package is incomplete or was mixed with a public kit.
export function loadInstitutionDefaults(settingsFile, pin) {
  try {
    const defaults = readJson(settingsFile, 64 * 1024);
    if (!object(defaults)) throw new Error('Invalid settings');
    const file = path.join(path.dirname(settingsFile), 'institution-profile.json');
    const info = fs.lstatSync(file, { throwIfNoEntry: false });
    if (!info && (pin === undefined || pin === null)) return defaults;
    if (!info || typeof pin !== 'string' || !/^[a-f0-9]{64}$/.test(pin)) throw new Error('Missing profile or pin');
    const profile = readJson(file, 16 * 1024, info);
    if (institutionProfileSha256(profile) !== pin) throw new Error('Profile changed');
    verifyInstitutionDefaults(profile, defaults);
    return defaults;
  } catch {
    const error = new Error('기관 서버 설정을 확인할 수 없습니다. 같은 기관의 승인된 설치본을 새 폴더에 다시 설치하세요.');
    error.code = 'institution_settings_invalid';
    throw error;
  }
}
