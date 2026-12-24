import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as os from 'node:os';
import { generateKeyPairSync } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { authorize, canonical, createRelease, digest, signDocument, verifyDocument, verifyPayload, stageRelease, activateRelease, launchActive, nativeSignatureGate } from './release-channel.mjs';
import { applyInstitutionProfile, distributionInventory, institutionProfile, prepareDistribution } from './distribution-inventory.mjs';
import { parseOptions } from './package-macos.mjs';
import { parseWindowsOptions } from './package-windows.mjs';
import { parseLinuxOptions } from './package-linux.mjs';
import { parseWslOptions } from './package-wsl.mjs';
import { publishUpdate } from './update-transport.mjs';

const pair = () => { const keys = generateKeyPairSync('ed25519'); return {private: keys.privateKey.export({format: 'pem', type: 'pkcs8'}), public: keys.publicKey.export({format: 'pem', type: 'spki'})}; };
function fixture(t) {
  const root = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), 'ag-release-'));
  t.after(() => fs.rmSync(root, {recursive: true, force: true}));
  const publisher = pair(), institution = pair(), payload = path.join(root, 'payload'), store = path.join(root, 'store'), sessions = path.join(root, 'seat');
  fs.mkdirSync(payload); fs.mkdirSync(sessions);
  fs.writeFileSync(path.join(payload, 'run.sh'), '#!/bin/sh\nexit 0\n', {mode: 0o755});
  fs.writeFileSync(path.join(payload, 'LICENSE'), 'Fixture license notice');
  const profile = {schema: 'autograde.ide-institution.v1', institutionId: 'school', apiUrl: 'https://school.invalid:20000', portalUrl: 'https://school.invalid:20010'};
  fs.writeFileSync(path.join(payload, 'institution-profile.json'), JSON.stringify(profile));
  const context = {publisherKeys: {publisher: publisher.public}, institutionKeys: {school: institution.public}, institutionId: 'school', channel: 'pilot',
    platform: 'linux', architecture: 'x64', extensionVersion: '0.5.20', serverRelease: 'server-1', institutionProfileSha256: digest(canonical(profile)), sessionRoots: [sessions]};
  const envelope = (id, sequence) => signDocument(createRelease(payload, {releaseId: id, sequence, platform: 'linux', architecture: 'x64', ideVersion: '1.143.0', extensionVersion: '0.5.20',
    serverReleases: ['server-1'], createdAt: '2026-10-29T00:00:00Z', institutionProfileSha256: context.institutionProfileSha256, institutionProfilePath: 'institution-profile.json', entrypoint: 'run.sh', nativeSigningRoot: 'run.sh'}), publisher.private, 'publisher');
  const approve = (release, overrides = {}) => signDocument({kind: 'autograde.institution-approval.v1', institutionId: 'school', releaseSha256: digest(canonical(release.document)),
    notBefore: '2020-01-01T00:00:00Z', expiresAt: '2099-01-01T00:00:00Z', channel: 'pilot', ...overrides}, institution.private, 'school');
  const stage = (id, sequence) => { const release = envelope(id, sequence), approval = approve(release); stageRelease({store, payload, releaseEnvelope: release, approvalEnvelope: approval, context}); return {release, approval}; };
  return {root, payload, store, sessions, publisher, institution, context, envelope, approve, stage};
}
function production(t) {
  const f = fixture(t), context = {...f.context, channel: 'production'};
  // All evidence, identities and keys are disposable fixtures.
  const evidence = 'internal fixture review, never transmit';
  const sbom = distributionInventory(f.payload, {ideVersion: '1.143.0', extensionVersion: '0.5.20',
    nodeVersion: '26.13.0', upstreamCommit: 'a'.repeat(40)});
  const file = path.join(f.payload, 'sbom.cdx.json');
  fs.writeFileSync(file, JSON.stringify(sbom));
  const envelope = (id = 'r1', sequence = 1) => signDocument({...f.envelope(id, sequence).document,
    createdAt: '2020-01-01T00:00:00Z'}, f.publisher.private, 'publisher');
  const release = envelope();
  const review = {kind: 'autograde.ide-license-review.v1', institutionId: 'school',
    releaseSha256: digest(canonical(release.document)), sbomSha256: digest(fs.readFileSync(file)),
    evidenceSha256: digest(evidence), reviewerRef: 'audit-2020-41', reviewedAt: '2020-01-02T01:02:03Z', decision: 'approved'};
  const approval = f.approve(release, {channel: 'production', licenseReview: review});
  return {...f, context, evidence, sbom, file, envelope, release, review, approval};
}
test('production review is mandatory, institution-signed and bound to the exact payload and SBOM', t => {
  const f = production(t), {release, context, approval, review} = f;
  assert.equal(authorize(release, approval, context).releaseId, 'r1');
  const evaluate = licenseReview => authorize(release, f.approve(release, {channel: 'production', licenseReview}), context);
  assert.throws(() => authorize(release, f.approve(release, {channel: 'production', licenseReviewComplete: true}), context), /license review/);
  for (const invalid of [null, true, {}, {...review, evidenceSha256: null}, {...review, evidenceSha256: '0'.repeat(64)},
    {...review, evidenceSha256: digest('')}, {...review, evidenceSha256: review.sbomSha256}, {...review, evidenceSha256: [review.evidenceSha256]},
    {...review, reviewerRef: ''}, {...review, reviewerRef: 'name@example.invalid'}, {...review, student: 'sensitive'},
    {...review, decision: 'pending'}, {...review, decision: 'denied'}, {...review, institutionId: 'other'},
    {...review, sbomSha256: 'a'.repeat(64)}, {...review, releaseSha256: 'c'.repeat(64)},
    {...review, reviewedAt: '2019-12-31T23:59:59Z'}, {...review, reviewedAt: '2021-02-29T12:00:00Z'},
    {...review, reviewedAt: '2098-01-01T00:00:00Z'}, {...review, reviewedAt: 'not a timestamp'}])
    assert.throws(() => evaluate(invalid), /license review/);
  const tampered = {...approval, document: {...approval.document, licenseReview: {...review, reviewerRef: 'other'}}};
  assert.throws(() => authorize(release, tampered, context), /signature/);
  const next = f.envelope('r2', 2);
  const replay = f.approve(next, {channel: 'production', licenseReview: review});
  assert.throws(() => authorize(next, replay, context), /license review/);
  // Even a new signed approval with the correct release digest cannot reuse the old SBOM.
  fs.writeFileSync(f.file, JSON.stringify(f.sbom, null, 2));
  const changed = f.envelope('r3', 3);
  assert.throws(() => authorize(changed, f.approve(changed, {channel: 'production',
    licenseReview: {...review, releaseSha256: digest(canonical(changed.document))}}), context), /license review/);
});
test('production refuses overlapping Ed25519 trust even under different key IDs and PEM encodings', t => {
  const {publisher, release, approval, context} = production(t);
  const alias = publisher.public.replaceAll('\n', '\r\n');
  const reused = signDocument(approval.document, publisher.private, 'other-key-id');
  const keys = {...context.institutionKeys, 'other-key-id': alias};
  for (const envelope of [approval, reused]) {
    assert.throws(() => authorize(release, envelope, {...context, institutionKeys: keys}), /distinct publisher/);
  }
});
test('production requires a real matching CycloneDX file next to the profile and rechecks it on activation', t => {
  const f = production(t), {context, approval, release, store, payload, file} = f;
  const stage = (releaseEnvelope, approvalEnvelope) => stageRelease({store, payload, releaseEnvelope, approvalEnvelope, context});
  assert.throws(() => verifyPayload(payload, release.document, {...context, institutionId: 'different'}), /institution/);
  const valid = fs.readFileSync(file);
  fs.renameSync(file, path.join(payload, 'other.cdx.json'));
  const missing = f.envelope();
  assert.throws(() => authorize(missing, f.approve(missing, {channel: 'production', licenseReview: f.review}), context), /signed sbom/);
  fs.renameSync(path.join(payload, 'other.cdx.json'), file);
  for (const text of ['not JSON', '{}', JSON.stringify({...f.sbom, components: []}),
    JSON.stringify({...f.sbom, components: [...f.sbom.components, f.sbom.components[0]]}),
    JSON.stringify(f.sbom).replace('0.5.20', '0.5.21')]) {
    fs.writeFileSync(file, text);
    const bad = f.envelope();
    const review = {...f.review, releaseSha256: digest(canonical(bad.document)), sbomSha256: digest(text)};
    assert.throws(() => stage(bad, f.approve(bad, {channel: 'production', licenseReview: review})), /CycloneDX/);
    assert.equal(fs.existsSync(path.join(store, 'releases/r1')), false);
  }
  fs.writeFileSync(file, valid);
  assert.deepEqual(stage(release, approval), {releaseId: 'r1', status: 'staged', restartRequired: true, deploymentReady: false});
  fs.appendFileSync(path.join(store, 'releases/r1/payload/sbom.cdx.json'), ' ');
  assert.throws(() => activateRelease({store, releaseId: 'r1', context}), /digest/);
  assert.equal(fs.existsSync(path.join(store, 'active.json')), false);
});
test('automatic update publication rejects a signed but invalid production inventory before writing a feed', async t => {
  const f = production(t);
  const text = JSON.stringify({...f.sbom, components: []});
  fs.writeFileSync(f.file, text);
  const releaseEnvelope = f.envelope();
  const licenseReview = {...f.review, releaseSha256: digest(canonical(releaseEnvelope.document)), sbomSha256: digest(text)};
  const output = path.join(f.root, 'feed');
  fs.mkdirSync(output);
  await assert.rejects(publishUpdate({payload: f.payload, releaseEnvelope, output, context:f.context,
    approvalEnvelope: f.approve(releaseEnvelope, {channel:'production', licenseReview}),
    institutionKey: f.institution.private, keyId:'school'}), /CycloneDX/);
  assert.deepEqual(fs.readdirSync(output), []);
});
test('production operator creates a pending review and checks external evidence again before signing', t => {
  const f = production(t), tool = fileURLToPath(new URL('./release-channel.mjs', import.meta.url));
  const write = (name, data) => fs.writeFileSync(path.join(f.root, name), typeof data === 'string' ? data : JSON.stringify(data), {mode: 0o600});
  const run = args => JSON.parse(execFileSync(process.execPath, [tool, ...args], {cwd: f.root, encoding: 'utf8', stdio: 'pipe'}));
  write('school.pem', f.institution.private); write('release.json', f.release); write('context.json', f.context); write('internal.txt', f.evidence);
  const target = ['--release', 'release.json', '--context', 'context.json'];
  const evidence = ['--review-evidence', 'internal.txt'];
  const pending = run(['review-request', ...target, '--payload', 'payload', ...evidence]);
  assert.deepEqual(pending, {...f.review, decision: 'pending', reviewedAt: '', reviewerRef: ''});
  const args = ['approval', ...target, '--not-before', '2020-01-01T00:00:00Z', '--expires', '2099-01-01T00:00:00Z'];
  assert.throws(() => run(args), /--license-review/);
  write('review.json', pending);
  args.push('--license-review', 'review.json', ...evidence);
  assert.throws(() => run(args), /license review/);
  write('review.json', f.review);
  write('internal.txt', f.evidence + 'changed');
  assert.throws(() => run(args), /External evidence differs/);
  write('internal.txt', f.evidence);
  const result = run(args);
  assert.deepEqual(result.licenseReview, f.review);
  assert.equal(JSON.stringify(result).includes(f.evidence), false);
  assert.equal(JSON.stringify(result).includes('internal.txt'), false);
  write('approval.unsigned.json', result);
  write('approval.json', run(['sign', '--document', 'approval.unsigned.json', '--key', 'school.pem', '--key-id', 'school']));
  assert.equal(run(['verify', ...target, '--approval', 'approval.json']).releaseId, 'r1');
});
test('real injected Ed25519 keys authenticate canonical release and distinct institution approval', t => {
  const f = fixture(t), release = f.envelope('r1', 1), approval = f.approve(release);
  assert.equal(authorize(release, approval, f.context).releaseId, 'r1');
  const reordered = {...release, document: Object.fromEntries(Object.entries(release.document).reverse())};
  assert.equal(verifyDocument(reordered, f.context.publisherKeys).releaseId, 'r1');
  assert.throws(() => authorize({...release, document: {...release.document, sequence: 99}}, approval, f.context), /signature/);
  assert.throws(() => authorize(release, {...approval, keyId: 'publisher'}, f.context), /key/);
  assert.throws(() => authorize(release, f.approve(release, {institutionId: 'other'}), f.context), /approval/);
  assert.throws(() => authorize(release, f.approve(release, {expiresAt: '2020-01-01T00:00:00Z'}), f.context), /expired/);
  assert.throws(() => authorize(release, f.approve(release, {notBefore: '2099-01-01T00:00:00Z'}), f.context), /approval/);
});
test('wrong platform, architecture, server, extension and institution profile are blocked', t => {
  const f = fixture(t), release = f.envelope('r1', 1), approval = f.approve(release);
  for (const patch of [{platform: 'win32'}, {architecture: 'arm64'}, {serverRelease: 'server-2'}, {extensionVersion: '0.5.19'}, {institutionProfileSha256: 'b'.repeat(64)}]) {
    assert.throws(() => authorize(release, approval, {...f.context, ...patch}), /incompatible/);
  }
  assert.throws(() => authorize(release, approval, {...f.context, channel: 'production'}), /approval/);
  assert.throws(() => createRelease(f.payload, {...release.document, institutionProfileSha256: '0'.repeat(64)}), /profile digest/);
});
test('all files, executable bits, extra files and internal links are verified', t => {
  const f = fixture(t); fs.symlinkSync('LICENSE', path.join(f.payload, 'notice-link'));
  const release = f.envelope('r1', 1); verifyPayload(f.payload, release.document);
  fs.writeFileSync(path.join(f.payload, 'extra'), 'extra'); assert.throws(() => verifyPayload(f.payload, release.document), /inventory/); fs.unlinkSync(path.join(f.payload, 'extra'));
  fs.chmodSync(path.join(f.payload, 'run.sh'), 0o644); assert.throws(() => verifyPayload(f.payload, release.document), /mode/); fs.chmodSync(path.join(f.payload, 'run.sh'), 0o755);
  fs.writeFileSync(path.join(f.payload, 'LICENSE'), 'tampered'); assert.throws(() => verifyPayload(f.payload, release.document), /digest/);
  fs.unlinkSync(path.join(f.payload, 'notice-link')); fs.symlinkSync('../outside', path.join(f.payload, 'notice-link'));
  assert.throws(() => f.envelope('r2', 2), /link/);
});
test('staging is immutable and allowed during teaching; activation defers until cleanup completes', t => {
  const f = fixture(t); fs.mkdirSync(path.join(f.sessions, 'current'));
  f.stage('r1', 1); assert.throws(() => f.stage('r1', 1), /immutable/);
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r1', context: f.context}), /deferred/);
  assert.equal(fs.existsSync(path.join(f.store, 'active.json')), false);
  fs.rmdirSync(path.join(f.sessions, 'current'));
  assert.equal(activateRelease({store: f.store, releaseId: 'r1', context: f.context}).status, 'ready-for-next-launch');
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r1', context: f.context}), /sequence/);
});
test('failed post-switch verification restores previous selection; explicit rollback re-verifies previous payload', t => {
  const f = fixture(t); f.stage('r1', 1); f.stage('r2', 2);
  activateRelease({store: f.store, releaseId: 'r1', context: f.context});
  const active = () => JSON.parse(fs.readFileSync(path.join(f.store, 'active.json')));
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r2', context: f.context, afterSwitch: () => {throw new Error('synthetic post-switch failure');}}), /previous selection restored/);
  assert.equal(active().releaseId, 'r1');
  activateRelease({store: f.store, releaseId: 'r2', context: f.context});
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r1', context: f.context}), /sequence/);
  assert.equal(activateRelease({store: f.store, releaseId: 'r1', context: f.context, rollback: true}).status, 'rolled-back');
  fs.writeFileSync(path.join(f.store, 'releases/r2/payload/LICENSE'), 'corrupt rollback');
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r2', context: f.context, rollback: true}), /digest/);
  assert.equal(active().releaseId, 'r1');
});
test('missing real OS signing identity blocks production activation without changing current release', t => {
  const f = fixture(t), platform = process.platform;
  if (!['darwin', 'win32'].includes(platform)) { t.skip('Apple/Windows signing gate is exercised on the matching OS'); return; }
  assert.throws(() => nativeSignatureGate(f.payload, {...f.envelope('r1', 1).document, platform}, {...f.context, channel: 'production'}), /requires/);
});
test('production-sized signed metadata can be read back after stage and activated', t => {
  const f = fixture(t);
  // The actual 71k-entry Mac inventory exceeds the old 16 MiB JSON limit.
  // Padding signed metadata exercises that read boundary without 71k test files.
  const document = {...f.envelope('large-mac-manifest', 1).document, releaseNotes: 'x'.repeat(17 * 1024 * 1024)};
  const release = signDocument(document, f.publisher.private, 'publisher'), approval = f.approve(release);
  stageRelease({store: f.store, payload: f.payload, releaseEnvelope: release, approvalEnvelope: approval, context: f.context});
  assert.ok(fs.statSync(path.join(f.store, 'releases/large-mac-manifest/release.json')).size > 16 * 1024 * 1024);
  assert.equal(activateRelease({store: f.store, releaseId: 'large-mac-manifest', context: f.context}).status, 'ready-for-next-launch');
});
test('stale update and launch locks fail closed; managed launch runs the actual signed entrypoint', async t => {
  const f = fixture(t); f.stage('r1', 1);
  fs.writeFileSync(path.join(f.store, '.launch-lock.json'), '{}');
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r1', context: f.context}), /active/);
  fs.unlinkSync(path.join(f.store, '.launch-lock.json'));
  activateRelease({store: f.store, releaseId: 'r1', context: f.context});
  if (process.platform !== 'win32') assert.equal((await launchActive({store: f.store, context: f.context})).code, 0);
  assert.equal(fs.existsSync(path.join(f.store, '.launch-lock.json')), false);
  fs.writeFileSync(path.join(f.store, '.update-lock.json'), '{}');
  assert.throws(() => activateRelease({store: f.store, releaseId: 'r1', context: f.context}), /EEXIST|Unsafe interrupted launcher lock/);
});
test('inventory hashes vendor, Chromium and local Python notices without approving them', t => {
  const {payload} = fixture(t);
  const python = 'editor/app/extensions/autograde/resources/local-python/notices/';
  const names = ['licenses/Electron-LICENSE', 'editor/electron/LICENSES.chromium.html', 'runtime/LICENSE',
    python + 'CPython-LICENSE.txt', python + 'musl-COPYRIGHT.txt', python + 'wasi-libc-LICENSE-APACHE.txt',
    python + 'CPython-licenses.rst', python + 'NOTICE.txt', python + 'other-attribution.txt'];
  for (const name of [...names, 'licenses.js', 'licenses.d.ts', 'LICENSES.ts']) {
    const file = path.join(payload, name);
    fs.mkdirSync(path.dirname(file), {recursive: true});
    fs.writeFileSync(file, name);
  }
  const sbom = distributionInventory(payload, {ideVersion: '1', extensionVersion: '2', nodeVersion: '3', upstreamCommit: 'a'.repeat(40)});
  const refs = new Map(sbom.properties.map(item => [item.name, item.value]));
  assert.equal(refs.size, names.length + 1); // Plus the fixture's top-level LICENSE.
  for (const name of names) assert.equal(refs.get('autograde:notice:' + name), digest(Buffer.from(name)));
  assert.ok(sbom.metadata.properties.some(item => item.name === 'autograde:license-review-complete' && item.value === 'false'));
  assert.ok(sbom.metadata.properties.some(item => item.name === 'autograde:legacy-license-format' && item.value === 'npm-types-v1'));
});
test('legacy npm licenses retain only type evidence in source order without changing the license decision', t => {
  const {payload} = fixture(t);
  const declarations = [
    {type: 'MIT', url: 'https://private.invalid/license', author: 'private-author'},
    'ignored', null, [{type: 'ignored'}], {name: 'ignored'}, {url: 'private-url'},
    {type: 'Apache License, Version 2.0'}, {type: 'MIT'},
  ];
  const cases = [
    ['legacy-only', undefined, declarations, 'NOASSERTION'],
    ['also-current', 'BSD-2-Clause', declarations, 'BSD-2-Clause'],
    ['current-object', {type: 'ISC'}, declarations, 'ISC'],
    ['not-an-array', undefined, {type: 'MIT'}, 'NOASSERTION'],
  ];
  for (const [name, license, licenses] of cases) {
    const folder = path.join(payload, name);
    fs.mkdirSync(folder);
    fs.writeFileSync(path.join(folder, 'package.json'), JSON.stringify({name, version: '1', license, licenses}));
  }
  const sbom = distributionInventory(payload, {ideVersion: '1', extensionVersion: '2', nodeVersion: '3', upstreamCommit: 'a'.repeat(40)});
  for (const [name, , licenses, expected] of cases) {
    const component = sbom.components.find(item => item.name === name);
    assert.deepEqual(component.licenses, [{license: {name: expected}}]);
    const labels = Array.isArray(licenses) ? ['MIT', 'Apache License, Version 2.0', 'MIT'] : [];
    assert.deepEqual(component.properties, [
      {name: 'autograde:manifest', value: name + '/package.json'},
      {name: 'autograde:license-reviewed', value: 'false'},
      ...labels.map(value => ({name: 'autograde:legacy-license', value})),
    ]);
  }
  assert.doesNotMatch(JSON.stringify(sbom), /private[.-]|ignored/);
  assert.ok(sbom.metadata.properties.some(item => item.name === 'autograde:license-review-complete' && item.value === 'false'));
});

test('invalid legacy type labels fail without exposing metadata in errors', t => {
  const {payload} = fixture(t);
  const metadata = {ideVersion: '1', extensionVersion: '2', nodeVersion: '3', upstreamCommit: 'a'.repeat(40)};
  const write = type => fs.writeFileSync(path.join(payload, 'package.json'),
    JSON.stringify({name: 'example', version: '1', licenses: [{type}]}));
  for (const value of [null, true, 13, [], {type: 'MIT'}, '', ' ', 'private\ntext', 'MIT\u200b', 'x'.repeat(1025),
    'https://private.invalid/MIT', 'www.private.invalid', '<b>MIT</b>']) {
    write(value);
    assert.throws(() => distributionInventory(payload, metadata), {message: 'Invalid legacy license type in package manifest'});
  }
  write('x'.repeat(1024));
  assert.doesNotThrow(() => distributionInventory(payload, metadata));
});

test('profile injection changes packaged defaults without secrets and inventory records license evidence', t => {
  const f = fixture(t), runtime = path.join(f.payload, 'autograde'); fs.mkdirSync(runtime);
  fs.writeFileSync(path.join(runtime, 'runtime-settings.json'), JSON.stringify({'autograde.serviceBaseUrl': 'https://old.invalid', 'update.mode': 'none'}));
  fs.writeFileSync(path.join(f.payload, 'package.json'), JSON.stringify({name: 'fixture-editor', version: '1.0.0', license: 'MIT'}));
  const profile = {schema: 'autograde.ide-institution.v1', institutionId: 'school', apiUrl: 'https://school.invalid:20000', portalUrl: 'https://school.invalid:20010'};
  const profileFile = path.join(f.root, 'institution.json'); fs.writeFileSync(profileFile, JSON.stringify(profile));
  const result = prepareDistribution(f.payload, runtime, {ideVersion: '1.143.0', extensionVersion: '0.5.20', nodeVersion: '26.13.0', upstreamCommit: 'a'.repeat(40)}, profileFile);
  assert.equal(result.institutionProfileSha256, digest(canonical(profile)));
  assert.equal(JSON.parse(fs.readFileSync(path.join(runtime, 'runtime-settings.json')))['autograde.serviceBaseUrl'], profile.apiUrl);
  const runtimeSettings = JSON.parse(fs.readFileSync(path.join(runtime, 'runtime-settings.json')));
  assert.equal(runtimeSettings['autograde.discovery.enabled'], true);
  assert.deepEqual(runtimeSettings['autograde.discovery.trustedServers'], [{institutionId: profile.institutionId,
    displayName: profile.institutionId, apiUrl: profile.apiUrl, portalUrl: profile.portalUrl}]);
  const sbom = JSON.parse(fs.readFileSync(path.join(runtime, 'sbom.cdx.json')));
  assert.equal(sbom.bomFormat, 'CycloneDX'); assert.ok(sbom.components.some(item => item.name === 'fixture-editor' && item.licenses[0].license.name === 'MIT'));
  assert.ok(sbom.properties.some(item => item.name === 'autograde:notice:LICENSE'));
  assert.equal(result.licenseReviewComplete, false);
  assert.throws(() => institutionProfile({...profile, reportToken: 'secret'}), /public/);
  assert.throws(() => institutionProfile({...profile, apiUrl: 'http://school.invalid'}), /HTTPS/);
  assert.throws(() => institutionProfile({...profile, apiUrl: 'https://user:secret@school.invalid'}), /credentials/);
  assert.throws(() => applyInstitutionProfile(runtime, profileFile), /EEXIST/);
  assert.equal(distributionInventory(f.payload, {ideVersion:'1.0.0',extensionVersion:'1.0.0',nodeVersion:'26.13.0',upstreamCommit:'a'.repeat(40)}).specVersion, '1.6');
});
test('all target package builders accept the same public institution profile option', () => {
  for (const parse of [parseOptions, parseWindowsOptions, parseLinuxOptions, parseWslOptions]) assert.equal(parse(['--institution-profile', '/operator/profile.json']).institutionProfile, '/operator/profile.json');
});
test('operator CLI signs with an injected private key and creates a verifiable distinct approval', t => {
  const f = fixture(t), tool = fileURLToPath(new URL('./release-channel.mjs', import.meta.url));
  const document = f.envelope('cli-1', 1).document;
  fs.writeFileSync(path.join(f.root, 'document.json'), JSON.stringify(document));
  fs.writeFileSync(path.join(f.root, 'publisher.pem'), f.publisher.private, {mode: 0o600});
  fs.writeFileSync(path.join(f.root, 'school.pem'), f.institution.private, {mode: 0o600});
  fs.writeFileSync(path.join(f.root, 'context.json'), JSON.stringify(f.context));
  const run = args => JSON.parse(execFileSync(process.execPath, [tool, ...args], {encoding: 'utf8', cwd: f.root}));
  const release = run(['sign', '--document', 'document.json', '--key', 'publisher.pem', '--key-id', 'publisher']);
  fs.writeFileSync(path.join(f.root, 'release.json'), JSON.stringify(release));
  const unsignedApproval = run(['approval', '--release', 'release.json', '--context', 'context.json', '--not-before', '2020-01-01T00:00:00Z', '--expires', '2099-01-01T00:00:00Z']);
  fs.writeFileSync(path.join(f.root, 'approval.unsigned.json'), JSON.stringify(unsignedApproval));
  const approval = run(['sign', '--document', 'approval.unsigned.json', '--key', 'school.pem', '--key-id', 'school']);
  assert.equal(authorize(release, approval, f.context).releaseId, 'cli-1');
  fs.writeFileSync(path.join(f.root, 'approval.json'), JSON.stringify(approval));
  assert.equal(run(['verify', '--release', 'release.json', '--approval', 'approval.json', '--context', 'context.json']).releaseId, 'cli-1');
});
