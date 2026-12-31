/**
 * Offline Mac builder acceptance, independent of any installed app.
 * node tests/isolated/check_mac_static_builder.mjs --esbuild /absolute/path/to/esbuild
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync,
  realpathSync, rmSync, writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const { values: { esbuild } } = parseArgs({options: {esbuild: { type: "string" }}});
assert.ok(esbuild && isAbsolute(esbuild), "Pass --esbuild with an absolute path");
const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const builder = "scripts/build_mac_portal_static.mjs";
const tmp = mkdtempSync(join(realpathSync(tmpdir()), "mac-static-"));
const clean = join(tmp, "minimal inputs");
const first = join(tmp, "first");
const second = join(tmp, "second");
const hash = (data, enc = "hex") => createHash("sha256").update(data).digest(enc);

function build(source, output, reject = false, executable = esbuild) {
  const args = [join(source, builder), "--esbuild", executable, "--output", output];
  const result = spawnSync(process.execPath, args, {cwd: tmp, encoding: "utf8", timeout: 30_000});
  assert.ifError(result.error);
  assert.equal(result.status, reject ? 1 : 0, result.stderr);
  if (!reject) assert.equal(result.stderr, "");
  assert.ok(!readdirSync(tmp).some(x => x.startsWith(".static-build-")));
}

function checkTree(folder) {
  const data = JSON.parse(readFileSync(join(folder, "inventory.json")));
  assert.equal(data.schema, "autograde.mac-static-portal.v1");
  assert.equal(data.production_approved, false);
  assert.equal(data.builder.script_sha256, hash(readFileSync(join(root, builder))));
  const actual = readdirSync(folder, {recursive:true, withFileTypes:true})
    .filter(f => !f.isDirectory())
    .map(f => join(f.parentPath, f.name).slice(folder.length + 1)).sort();
  assert.deepEqual(actual, ["inventory.json", ...Object.keys(data.files)].sort());
  for (const [path, digest] of Object.entries(data.files)) {
    assert.equal(hash(readFileSync(join(folder, path))), digest);
  }
  assert.deepEqual(Object.keys(data.packages).sort(), ["react","react-dom","scheduler"]);
  assert.deepEqual([...new Set(Object.keys(data.inputs).filter(x => x.startsWith("web/node_modules/"))
    .map(x => x.split("/")[2]))].sort(), Object.keys(data.packages).sort());
  for (const [name, manifest] of Object.entries(data.packages)) {
    assert.equal(manifest.spdx, "MIT");
    assert.equal(data.files[manifest.license], data.inputs["web/node_modules/" + name + "/LICENSE"]);
  }
  const shell = ["/app", "/app/student", "/app/classroom", "/app/preview", "/app/preview/portal", "*"];
  const frame = "/app/python-lab/frame", health = "/app/healthz";
  const used = new Set([frame, health]);
  const body = url => readFileSync(join(folder, data.routes[url].file), "utf8");
  for (const url of shell) {
    const {headers,status} = data.routes[url];
    assert.equal(status, url === "*" ? 404 : 200);
    assert.equal(headers["X-Frame-Options"], "DENY");
    assert.match(headers["Cache-Control"], /no-store/);
    const csp = headers["Content-Security-Policy"];
    assert.equal(csp.match(/'nonce-__AUTOGRADE_NONCE__'/g)?.length, 2);
    assert.doesNotMatch(csp, /unsafe-|https?:/);
    const html = body(url);
    assert.equal(html.match(/nonce="__AUTOGRADE_NONCE__"/g)?.length, 2);
    assert.doesNotMatch(html, /<style|\sstyle=|<script[^>]*>[^<]/);
    used.add(url);
    for (const ext of ["js","css"]) {
      const path = html.match(new RegExp('(?:src|href)="(/app/_next/static/[a-z0-9]+\\.' + ext + ')"'))[1];
      assert.equal(data.routes[path].file, "public" + path.slice("/app".length));
      assert.ok(body(path).length > 0);
      used.add(path);
    }
  }
  assert.deepEqual([...used].sort(), Object.keys(data.routes).sort());
  const script = body(frame).match(/<script>([\s\S]+)<\/script>/)[1];
  const policy = data.routes[frame].headers["Content-Security-Policy"];
  assert.ok(policy.includes("'sha256-" + hash(script, "base64") + "'"));
  assert.match(policy, /sandbox allow-scripts;/);
  assert.match(policy, /connect-src 'none'/);
  assert.equal(data.routes[frame].headers["X-Frame-Options"], "SAMEORIGIN");
  assert.deepEqual(JSON.parse(body(health)),
    { ok:true, service:"autograde-instructor-web", contract_version:"1" });
  return data;
}

try {
  build(root, first);
  const manifest = checkTree(first);
  // No Next.js, npm, network, parent repository, or undeclared input in this copy.
  for (const path of [builder, ...Object.keys(manifest.inputs)]) {
    const to = join(clean, path);
    mkdirSync(dirname(to), {recursive:true});
    copyFileSync(join(root, path), to);
  }
  assert.ok(!existsSync(join(clean, "web/node_modules/next")));
  build(clean, second);
  assert.deepEqual(checkTree(second), manifest);
  assert.deepEqual(readFileSync(join(first, "inventory.json")), readFileSync(join(second, "inventory.json")));
  build(clean, second, true);
  assert.deepEqual(checkTree(second), manifest);
  const invalid = join(tmp, "invalid");
  build(clean, invalid, true, process.execPath);
  assert.ok(!existsSync(invalid));
  const rogue = join(clean, "web/node_modules/unreviewed/index.js");
  mkdirSync(dirname(rogue));
  writeFileSync(rogue, "console.log(1)");
  for (const [path, change] of [
    ["web/src/app/page.tsx", 'import "unreviewed";'],
    ["web/src/app/python-lab/frame/route.ts", "// changed sandbox"],
    ["web/src/proxy.ts", "// changed policy"],
    ["web/node_modules/scheduler/LICENSE", "changed terms"],
    ["web/node_modules/react/cjs/react.production.js", "// different package"],
  ]) {
    const file = join(clean, path);
    const old = readFileSync(file);
    writeFileSync(file, old.toString() + "\n" + change);
    build(clean, invalid, true);
    assert.ok(!existsSync(invalid));
    writeFileSync(file, old);
  }
  console.log("Static Mac candidate · exact clean rebuild, route/CSP policy, notices, rejected inputs OK");
} finally {
  rmSync(tmp, {recursive:true, force:true});
}
