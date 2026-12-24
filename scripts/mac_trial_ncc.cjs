// Developer-only. Run a pinned compiler in a clean pnpm layout without
// executing the package entry points, npm hooks or the upstream task file.
'use strict'
const path = require('node:path')
const fs = require('node:fs')
const crypto = require('node:crypto')
const { strict: assert } = require('node:assert')

const root = __dirname
assert(process.permission && !process.permission.has('fs.write', root))
assert.equal(fs.realpathSync(root), root)
// webpack checks *all* ancestors with readlink, including /. The parent
// already resolved the scratch path. Its ancestors cannot be symlinks and
// are outside the compiler's read permission. Do not grant extra access.
const readlink = fs.readlink
fs.readlink = function (file, ...args) {
  if (typeof file === 'string' && path.isAbsolute(file) && file !== root &&
      root.startsWith(file.endsWith('/') ? file : file + '/')) {
    const error = Object.assign(new Error('Not a link'), {code: 'EINVAL'})
    return process.nextTick(args.at(-1), error)
  }
  return readlink(file, ...args)
}

const ncc = require('./node_modules/.pnpm/@vercel+ncc@0.38.4/node_modules/@vercel/ncc')
const hash = data => crypto.createHash('sha256').update(data).digest('hex')
const manifest = obj => hash(JSON.stringify(obj) + '\n')

async function compile({directory, name, spec, options}) {
  const dir = path.join(root, 'node_modules/.pnpm', spec, 'node_modules', name)
  if (name === 'constants-browserify') {
    return {'constants.json': hash(fs.readFileSync(path.join(dir, 'constants.json'))),
      'package.json': manifest({name, main: './constants.json'})}
  }
  let main
  if (name === 'web-vitals') {
    const filename = directory === name ? 'web-vitals.js' : 'web-vitals.attribution.js'
    main = path.join(dir, 'dist', filename)
  } else {
    main = require.resolve(['process', 'os-browserify'].includes(name) ? path.join(dir, 'browser') : dir)
  }
  assert(main.startsWith(dir + '/'))
  const filename = path.basename(main)
  const {code, assets} = await ncc(main, {
    filename, minify: true, assetBuilds: true, cache: false, quiet: true, packageName: name, ...options
  })
  // Current targets emit no side assets. Do not silently ignore new output.
  assert.deepEqual(Object.keys(assets), [])
  const {author, license} = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'))
  const files = {
    [filename]: hash(name === 'path-browserify' ? code.replaceAll('process.cwd()', '""') : code),
    'package.json': manifest({name, main: filename, ...(author && {author}), ...(license && {license})})
  }
  for (const key of ['LICENSE', 'license', 'LICENSE.md', 'License.md', 'license.md']) {
    const filename = path.join(dir, key)
    if (!fs.existsSync(filename)) continue
    files.LICENSE = hash(fs.readFileSync(filename, 'utf8'))
    break
  }
  return files
}

async function run() {
  const plan = JSON.parse(fs.readFileSync(path.join(root, 'plan.json'), 'utf8'))
  process.chdir(path.join(root, 'packages/next'))
  const results = {}
  for (const item of plan) results[item.directory] = await compile(item)
  process.stdout.write(JSON.stringify(results))
}

run().catch(err => { console.error(String(err).slice(0, 400)); process.exitCode = 1 })
