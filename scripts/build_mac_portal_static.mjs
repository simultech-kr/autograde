#!/usr/bin/env node
/**
 * Build an opt-in Mac classroom candidate. Never modify the server build,
 * an existing app or an existing output. No npm downloads or lifecycle hooks.
 * Usage: node scripts/build_mac_portal_static.mjs --esbuild /path/to/esbuild --output NEW_DIR
 */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  lstatSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync,
} from "node:fs";
import { dirname, isAbsolute, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const script = fileURLToPath(import.meta.url);
const root = dirname(dirname(script));
const web = join(root, "web");
const sha256 = data => createHash("sha256").update(data).digest("hex");
const sorted = obj => Object.fromEntries(Object.keys(obj).sort().map(k => [k, obj[k]]));
const nonce = "__AUTOGRADE_NONCE__";
const tool = {
  version: "0.27.2", platform: "darwin-arm64",
  sha256: "796e1017a10d3e853f24116af980df30d87dbd93c6b996e7af7021616eb6723d",
};
// SHA-256 of sorted {relativePath: SHA256}, including both package.json
// and LICENSE, for exactly the production inputs used by these pages.
const reviewed = {
  react: ["19.3.0", "8762744d115dac22c3aaf6ce5d14ca19c0b9248cc97bd01203aacc128a5bf638"],
  "react-dom": ["19.3.0", "73827711e314088b1d17276cc95dd175946a0d4d2fc18d00acba035e68ccf7ba"],
  scheduler: ["0.28.0", "08766d64452ad935e25d535aa67591d4fd34e923796c5f91360a5a6d2b24baa6"],
};
const pages = [
  ["/app", "instructor", "page", "교수자 포털"],
  ["/app/student", "student", "student/page", "학생 포털"],
  ["/app/classroom", "classroom", "classroom/page", "교수자 포털"],
  ["/app/preview", "preview", "preview/page", "교수자 포털"],
  ["/app/preview/portal", "portal", "preview/portal/page", "포털 디자인 미리보기"],
  ["*", "404", "not-found", "화면을 찾을 수 없습니다"],
];

function check(value, message) {
  if (!value) throw Error(message);
}
function read(file) {
  check(realpathSync(file) === file && lstatSync(file).isFile(), "원본 파일 경로를 확인하세요.");
  return readFileSync(file);
}

const assetHeaders = {
  "Cache-Control": "private, no-store, max-age=0",
  "X-Content-Type-Options": "nosniff",
};
// Same production policy as web/src/proxy.ts. Its digest is checked below.
// The loopback server replaces both script/style nonces per HTML response.
const htmlHeaders = {
  ...assetHeaders,
  "Content-Type": "text/html; charset=utf-8",
  "Content-Security-Policy": [
    "default-src 'self'", `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`,
    `style-src 'self' 'nonce-${nonce}'`, "connect-src 'self'", "img-src 'self' data:",
    "font-src 'self'", "object-src 'none'", "base-uri 'none'", "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; "),
  "Referrer-Policy": "same-origin",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
};

function shell(name, title) {
  const prefix = `/app/_next/static/${name}`;
  return `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${title} | Autograde</title>
<link rel="stylesheet" href="${prefix}.css" nonce="${nonce}">
<script defer src="${prefix}.js" nonce="${nonce}"></script></head>
<body><a class="skip-link" href="#main">본문으로 이동</a><div id="root"></div>
<noscript>이 수업 화면을 열려면 브라우저에서 JavaScript를 켜세요.</noscript></body></html>
`;
}

function entry(page) {
  return `import "./src/styles/globals.css";
import { Component } from "react";
import { createRoot } from "react-dom/client";
import Page from "./src/app/${page}";
import ErrorPage from "./src/app/error";
class Boundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? <ErrorPage reset={() => this.setState({failed:false})}/> : <Page/>;
  }
}
createRoot(document.getElementById("root")).render(<Boundary/>);
`;
}

async function build(binary, work) {
  const files = new Map(), routes = {}, inputs = {}, packages = {};
  const compiler = join(work, "compiler");
  mkdirSync(compiler);
  function input(path, pin) {
    const data = read(join(root, path));
    const hash = sha256(data);
    check((!pin || hash === pin) && (!inputs[path] || inputs[path] === hash),
          `검토 기준과 다른 파일입니다. ${path}`);
    inputs[path] = hash;
    return data;
  }
  function route(url, name, data, headers) {
    const file = "public/" + name;
    check(!routes[url] && !files.has(file), "중복 경로입니다.");
    files.set(file, data);
    routes[url] = { file, status: url === "*" ? 404 : 200, headers };
  }

  input("web/src/proxy.ts", "09b694e9a433545b73f4b90097700c02f7cea90933002cc33542d11c0e2bcf14");
  input("web/src/app/layout.tsx", "1801edb59eda23ef05ba1bce42b2319378725405f91f6951ef4131f742b71823");
  // The nearest package's module type affects code generation but is
  // implicit in esbuild's metafile, as is the JSX/TypeScript configuration.
  input("web/package.json");
  input("web/tsconfig.json");
  const lock = JSON.parse(input("web/package-lock.json"));
  for (const [url, name, page, title] of pages) {
    // stdin is a fixed entry synthesized here. Resolve local-css using
    // esbuild's built-in CSS module support, including the shared token sheet.
    const meta = join(compiler, "meta.json");
    execFileSync(binary, [
      "--bundle", "--loader=tsx", "--platform=browser", "--jsx=automatic", "--minify",
      "--target=es2022", "--legal-comments=inline", '--define:process.env.NODE_ENV="production"',
      "--log-level=warning", "--log-override:undefined-import=error",
      `--outfile=${join(compiler, name)}.js`, `--metafile=${meta}`,
    ], { cwd: web, input: entry(page), timeout: 60_000, env: { PATH: "/usr/bin:/bin" } });
    const result = JSON.parse(read(meta));
    check(Object.keys(result.outputs).length === 2 &&
          Object.values(result.outputs).every(out => !out.imports.length), "실행 파일의 외부 참조를 확인하세요.");
    for (const file of Object.keys(result.inputs)) {
      if (file === "<stdin>") continue;
      const path = relative(root, resolve(web, file));
      check(/^web\/src\/[\w./-]+\.(?:css|tsx?)$/.test(path)
         || path === "web/tests/fixtures.ts" || path === "src/autograde/web_tokens.css"
         || path === "src/autograde/maintenance_notice.js"
         || /^web\/node_modules\/(?:react|react-dom|scheduler)\/[\w./-]+\.js$/.test(path),
         `허용되지 않은 입력입니다. ${path}`);
      input(path);
    }
    for (const [ext, mime] of [["js", "text/javascript"], ["css", "text/css"]]) {
      const path = `_next/static/${name}.${ext}`;
      const data = read(join(compiler, name + "." + ext));
      check(data.length && data.length <= 2 * 1024 * 1024 && !data.includes(root)
        && !data.includes(nonce), "정적 파일의 크기와 내용을 확인하세요.");
      route("/app/" + path, path, data, { ...assetHeaders, "Content-Type": mime + "; charset=utf-8" });
    }
    route(url, name + ".html", shell(name, title), htmlHeaders);
  }
  for (const [name, [version, tree]] of Object.entries(reviewed)) {
    const prefix = `web/node_modules/${name}/`;
    const manifest = JSON.parse(input(prefix + "package.json"));
    const locked = lock.packages["node_modules/" + name];
    const license = `licenses/${name}/LICENSE`;
    files.set(license, input(prefix + "LICENSE"));
    const members = Object.fromEntries(Object.entries(inputs)
      .filter(([key]) => key.startsWith(prefix)).map(([key, value]) => [key.slice(prefix.length), value]));
    check(manifest.name === name && manifest.version === version && locked.version === version
       && manifest.license === "MIT" && locked.license === "MIT"
       && sha256(JSON.stringify(sorted(members))) === tree, `${name} 버전과 원본 코드를 확인하세요.`);
    packages[name] = { version, license, spdx: "MIT", tree_sha256: tree, integrity: locked.integrity };
  }

  // Both handlers have static output and contain only ECMAScript. Refuse
  // source changes before evaluating either, including a changed frame CSP.
  for (const [path, file, pin] of [
    ["healthz", "healthz.json", "5dd5ac85b3846bd4fce1344fc137a42d60f5503ec37f61d17a25fe57713ff62e"],
    ["python-lab/frame", "frame.html", "4594aaad0ab8b90a4050168ef1d02996f51ca26f371f38c3cc83d3a9e638a404"],
  ]) {
    const source = input(`web/src/app/${path}/route.ts`, pin);
    const { GET } = await import("data:text/javascript;base64," + source.toString("base64"));
    const response = GET();
    const headers = Object.fromEntries([...response.headers].map(([k,v]) =>
      [k.replace(/(^|-)[a-z]/g, part => part.toUpperCase()), v]));
    route("/app/" + path, file, Buffer.from(await response.arrayBuffer()), headers);
  }
  const inventory = {
    schema: "autograde.mac-static-portal.v1", production_approved: false,
    builder: { esbuild: tool, script_sha256: sha256(read(script)) },
    packages, inputs: sorted(inputs), routes: sorted(routes),
    files: sorted(Object.fromEntries([...files].map(([path, data]) => [path, sha256(data)]))),
  };
  files.set("inventory.json", JSON.stringify(inventory, null, 2) + "\n");
  return files;
}

async function main() {
  const { values } = parseArgs({options: {esbuild: {type:"string"}, output: {type:"string"}}});
  check(values.esbuild && isAbsolute(values.esbuild) && values.output,
        "Usage: node scripts/build_mac_portal_static.mjs --esbuild /path/to/esbuild --output NEW_DIR");
  const executable = resolve(values.esbuild);
  const binary = lstatSync(executable).isDirectory() ? join(executable, "bin/esbuild") : executable;
  check(sha256(read(binary)) === tool.sha256, "검토한 Mac arm64 esbuild 0.27.2 원본을 지정하세요.");
  const output = resolve(values.output);
  const parent = realpathSync(dirname(output));
  check(parent === dirname(output) && !lstatSync(output, {throwIfNoEntry:false}),
        "실제 경로에서 새 출력 폴더를 지정하세요.");
  const work = mkdtempSync(join(parent, ".static-build-"));
  try {
    const files = await build(binary, work);
    mkdirSync(output, {mode:0o700});
    try {
      for (const [name, data] of files) {
        const file = join(output, name);
        mkdirSync(dirname(file), {recursive:true, mode:0o700});
        writeFileSync(file, data, {flag:"wx", mode:0o600});
      }
    } catch (error) {
      rmSync(output, {recursive:true, force:true});
      throw error;
    }
    console.log(sha256(files.get("inventory.json")), "inventory.json");
  } finally {
    rmSync(work, {recursive:true, force:true});
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
