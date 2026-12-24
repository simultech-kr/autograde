// Private Python rehearsal. Only local public origins are passed on the command line.
// The installed app's own supervisor still enforces workspace ownership and cleanup.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

function loopback(value) {
  if (!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{3,4}$/.test(value) ||
      new URL(value).origin !== value || Number(new URL(value).port) < 1024) {
    throw new Error('Expected a local demo port');
  }
  return value;
}

export async function demoSeat(resources, web, api) {
  if (process.platform !== 'darwin' || web === api) throw new Error('Invalid demo');
  const origins = [loopback(web), loopback(api)];
  const launcher = await import(pathToFileURL(path.join(resources, 'autograde/mac-launcher.mjs')));
  const bundle = launcher.loadMacBundle(resources);
  if (fs.realpathSync(process.execPath) !== path.join(bundle.resources, bundle.manifest.node)) {
    throw new Error('Use the installed app runtime');
  }
  bundle.defaults = {...bundle.defaults, 'autograde.serviceBaseUrl': origins[1],
    'autograde.studentPortalBaseUrl': origins[0]};
  const options = {runtimeBase: '/private/tmp/ag-demo-' + process.getuid(), discoveryProfilePath: null};
  return {launcher, bundle, options};
}

// The child may crash even when the supervisor successfully removes the seat.
// Code 32 is reserved for a confirmed cleanup after an unexpected IDE exit.
export async function superviseDemo({launcher, bundle, options}, owner = process) {
  let started = false, cleaned = false, requested = false;
  const onStop = () => { requested = true; };
  try {
    const result = await launcher.runMacSession(bundle, {...options, report({event}) {
      if (event === 'ide-started' && !started) {
        started = true;
        owner.on('SIGTERM', onStop);
        owner.stdout.write('started\n');
      }
      if (event === 'session-cleaned') cleaned = true;
    }});
    if (!started || !cleaned) return 1;
    if ((!result.signal && result.code === 0) || (requested && result.signal === 'SIGTERM')) return 0;
    owner.stdout.write('interrupted-cleaned\n');
    return 32;
  } finally {
    owner.removeListener('SIGTERM', onStop);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  try {
    process.exitCode = await superviseDemo(await demoSeat(...process.argv.slice(2)));
  } catch {
    process.exitCode = 1;
  }
}
