// Shared between the Linux launcher and the standalone classroom checker.
// Keep self-contained and update its digest in check-ubuntu-classroom.mjs.
import * as fs from 'node:fs';
import { isIP } from 'node:net';

const directory = '/etc/autograde';
const file = directory + '/institution-discovery.json';
const limit = 32768;
const ensure = valid => { if (!valid) throw new Error('Invalid institution settings'); };
const trusted = info => info.uid === 0 && !(info.mode & 0o022);
const fields = (value, keys) => value && typeof value === 'object' && !Array.isArray(value)
  && Object.keys(value).sort().join(',') === keys;

function origin(raw) {
  ensure(typeof raw === 'string' && raw.length <= 2048);
  const url = new URL(raw);
  ensure(url.protocol === 'https:' && (raw === url.origin || raw === url.origin + '/') &&
    url.port !== '0' && !isIP(url.hostname) && url.hostname.length <= 253 &&
    /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(url.hostname));
  return url.origin;
}

function settings(profile) {
  // Require an explicit selection so an institution list can never silently
  // leave the public package's API or portal selected for a new student.
  ensure(fields(profile, 'schema,selectedInstitutionId,trustedServers') &&
    profile.schema === 'autograde.ide-discovery.v1' && Array.isArray(profile.trustedServers) &&
    profile.trustedServers.length > 0 && profile.trustedServers.length <= 32);
  const ids = new Set();
  const servers = profile.trustedServers.map(item => {
    ensure(fields(item, 'apiUrl,displayName,institutionId,portalUrl'));
    const { institutionId, displayName } = item;
    ensure(typeof institutionId === 'string' && /^[a-z0-9][a-z0-9-]{0,63}$/.test(institutionId) &&
      !ids.has(institutionId) && typeof displayName === 'string' && displayName.trim() &&
      displayName.length <= 100 && !/[\x00-\x1f\x7f]/.test(displayName));
    ids.add(institutionId);
    const apiUrl = origin(item.apiUrl), portalUrl = origin(item.portalUrl);
    ensure(apiUrl !== portalUrl);
    return { institutionId, displayName, apiUrl, portalUrl };
  });
  const selected = servers.find(server => server.institutionId === profile.selectedInstitutionId);
  ensure(selected);
  return {
    'autograde.serviceBaseUrl': selected.apiUrl,
    'autograde.studentPortalBaseUrl': selected.portalUrl,
    'autograde.discovery.trustedServers': servers,
  };
}

// Only the administrator can select a persistent default. Never consult HOME,
// environment variables or workspace files. No student choices are written.
export function applyLinuxEndpoints(defaults, io = fs) {
  if (io === fs && process.platform !== 'linux') return defaults;
  try {
    for (const parent of ['/etc', directory]) {
      const info = io.lstatSync(parent, { throwIfNoEntry: false });
      if (!info && parent === directory) return defaults;
      ensure(info?.isDirectory() && trusted(info));
    }
    const before = io.lstatSync(file, { throwIfNoEntry: false });
    if (!before) return defaults;
    ensure(before.isFile() && trusted(before) && before.nlink === 1 && before.size <= limit);
    const fd = io.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
    try {
      const opened = io.fstatSync(fd);
      ensure(opened.isFile() && trusted(opened) && opened.nlink === 1 && opened.size <= limit &&
        before.dev === opened.dev && before.ino === opened.ino);
      const bytes = Buffer.alloc(limit + 1);
      const count = io.readSync(fd, bytes, 0, bytes.length, 0);
      const after = io.fstatSync(fd);
      ensure(count === opened.size && count === after.size && opened.ctimeMs === after.ctimeMs);
      const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes.subarray(0, count));
      return { ...defaults, ...settings(JSON.parse(text)) };
    } finally { io.closeSync(fd); }
  } catch {
    throw new Error('기관 서버 설정을 읽을 수 없습니다. 담당자가 /etc/autograde/institution-discovery.json의 내용과 소유권·권한을 확인하세요.');
  }
}
