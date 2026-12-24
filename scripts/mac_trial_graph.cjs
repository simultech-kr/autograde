// Developer-only follow-up to mac_trial_ncc.cjs. Load only the checked ncc
// compiler. The taskfile, packages and stubs under review are input data.
'use strict'
const path = require('node:path')
const fs = require('node:fs')
const crypto = require('node:crypto')
const { strict: assert } = require('node:assert')

const root = __dirname
assert(process.permission && !process.permission.has('fs.write', root))
assert.equal(fs.realpathSync(root), root)
// webpack readlinks each ancestor up to /. The resolved scratch path
// cannot have aliased parents. Never request read access to those parents.
const readlink = fs.readlink
fs.readlink = function (file, ...args) {
  if (typeof file === 'string' && path.isAbsolute(file) && file !== root &&
      root.startsWith(file.endsWith('/') ? file : file + '/')) {
    return process.nextTick(args.at(-1), Object.assign(new Error('Not a link'), { code: 'EINVAL' }))
  }
  return readlink(file, ...args)
}

const ncc = require('./node_modules/.pnpm/@vercel+ncc@0.38.4/node_modules/@vercel/ncc')
const hash = data => crypto.createHash('sha256').update(data).digest('hex')
const checkedRead = file => {
  assert(fs.realpathSync(file).startsWith(root + '/'))
  return fs.readFileSync(file)
}
const entrypoints = new Map([
  ['hash.js/sha256', 'lib/hash/sha/256'],
  ['@vercel/routing-utils', 'dist/superstatic']
])

async function build(main, options) {
  assert(fs.realpathSync(main).startsWith(root + '/'))
  return ncc(main, {
    filename: path.basename(main), minify: true, assetBuilds: true,
    cache: false, quiet: true, ...options
  })
}

async function compile({ directory, name, spec, options, entry }) {
  const dir = path.join(root, 'node_modules/.pnpm', spec, 'node_modules', name)
  const main = entry ? path.resolve(entry) : require.resolve(path.join(dir, entrypoints.get(directory) || ''))
  const filename = path.basename(main)
  let { code, assets } = await build(main, options)
  const files = {}
  function add(file, bytes) {
    assert(!Object.hasOwn(files, file) && !file.split('/').includes('..'), directory + '/' + file)
    files[file] = hash(bytes)
  }
  for (const [file, data] of Object.entries(assets)) add(file, data.source)
  // These are the upstream taskfile rewrites. Never rewrite module IDs
  // or minifier output to approximate an installed byte sequence.
  if (directory === 'edge-runtime') code = code.replaceAll('eval("require")', 'require')
  if (directory === 'browserslist') code = code.replaceAll('process.env.BROWSERSLIST_IGNORE_OLD_DATA', 'true')
  if (directory === 'stream-browserify') code = code.replace('require("stream")', 'require("events").EventEmitter')
  add(filename, code)
  const { author, license } = JSON.parse(checkedRead(path.join(dir, 'package.json')))
  const pkg = { name: directory === 'source-map08' ? directory : name, main: filename,
    ...(author && { author }), ...(license && { license }) }
  add('package.json', JSON.stringify(pkg) + '\n')
  for (const key of ['LICENSE', 'license', 'LICENSE.md', 'License.md', 'license.md']) {
    const file = path.join(dir, key)
    if (fs.existsSync(file)) {
      add('LICENSE', checkedRead(file).toString('utf8'))
      break
    }
  }
  if (directory === 'hash.js/sha256') {
    // The npm source has no LICENSE file. Verify Next's separate notice.
    add('LICENSE', checkedRead(path.resolve('src/compiled/hash.js/sha256/LICENSE')))
  }
  if (directory === '@mswjs/interceptors/ClientRequest') {
    const file = require.resolve(directory, { paths: [process.cwd()] })
    add('llhttp/llhttp.wasm', checkedRead(path.resolve(path.dirname(file), '../../llhttp/llhttp.wasm')))
  }
  if (directory === 'jest-worker') {
    // ncc emits one worker with the main pass. The pinned task replaces
    // it and adds the other worker from two separate compilations.
    assert.deepEqual(Object.keys(assets), ['processChild.js'])
    delete files['processChild.js']
    for (const worker of ['processChild.js', 'threadChild.js']) {
      const child = path.join(dir, 'build/workers', worker + '.tmp.js')
      const result = await build(child, { externals: { ...options.externals, 'jest-worker': 'jest-worker' } })
      assert.deepEqual(Object.keys(result.assets), [])
      add(worker, result.code)
    }
  }
  return files
}

async function run() {
  const jobs = JSON.parse(checkedRead(path.join(root, 'plan.json')))
  process.chdir(path.join(root, 'packages/next'))
  const results = {}
  for (const job of jobs) results[job.directory] = await compile(job)
  process.stdout.write(JSON.stringify(results))
}
run().catch(error => { console.error(String(error).slice(0, 300)); process.exitCode = 1 })
