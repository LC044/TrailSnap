const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function harness(options = {}) {
  const source = fs.readFileSync(path.join(__dirname, '../../src/stores/desktopDataDirectory.ts'), 'utf8')
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  const calls = []
  const module = { exports: {} }
  const api = {
    getDesktopDataDirectory: async () => ({ root: 'C:/Current/userdata', mode: 'portable' }),
    isDesktopDrainPending: cause => String(cause).startsWith('后台任务仍在结束'),
    prepareDesktopMigration: options.prepareMigration || (async () => { calls.push('prepare') }),
    waitForDesktopDrain: options.waitForDrain || (async () => {}),
    restartDesktop: options.restart || (async () => { calls.push('restart') }),
    previewPortableMigration: options.preview || (async input => ({ source: input || 'C:/Current/userdata', counts: { photos: 23424 } })),
    convertPortableInstance: options.convert || (async (...args) => calls.push(args)),
    safeExitDesktop: options.safeExit || (async () => {}),
    discoverLegacyLibraries: options.discovery || (async () => ({ candidates: [], notices: [], operation: null })),
    checkImportSpace: options.space || (async () => ({ enough: true, requiredBytes: 12, freeBytes: 20 })),
    cleanupDesktopImport: async () => {},
    resumeDesktopImport: options.resume || (async () => {}),
  }
  vm.runInNewContext(`(function(require,module,exports){${code}\n})`)(name => {
    if (name === 'vue') return { ref: value => ({ value }) }
    if (name === 'pinia') return { defineStore: (_name, setup) => setup }
    if (name === '@/api/desktopDataDirectory') return api
    throw Error(name)
  }, module, module.exports)
  return { store: module.exports.useDesktopDataDirectoryStore(), calls }
}

test('conversion requires a successful preview of the same selected source', async () => {
  const { store, calls } = harness()
  await store.convert('D:/New', false, 'C:/Legacy')
  assert.equal(calls.length, 0)
  await store.inspectPortable('C:/Legacy')
  await store.convert('D:/New', false, 'C:/Other')
  assert.equal(calls.length, 0)
  assert.match(store.error.value, /先检查所选图库/)
})

test('conversion uses the root actually returned by the preview', async () => {
  const { store, calls } = harness({ preview: async () => ({ source: 'C:/Canonical/Legacy', counts: { photos: 23424 } }) })
  await store.inspectPortable('C:/Legacy')
  await store.convert(' D:/New ', true, 'C:/Legacy')
  assert.deepEqual(calls, [['D:/New', true, 'C:/Canonical/Legacy']])
})

test('editing a source discards an older in-flight preview', async () => {
  let finish
  const { store } = harness({ preview: () => new Promise(resolve => { finish = resolve }) })
  const pending = store.inspectPortable('C:/Old')
  store.clearPreview()
  finish({ source: 'C:/Old', counts: { photos: 1 } })
  await pending
  assert.equal(store.preview.value, null)
})

test('a preview error asks for correction without requiring a restart', async () => {
  const { store } = harness({ preview: async () => { throw Error('请改选上一级目录') } })
  await store.inspectPortable('C:/Legacy/data')
  assert.match(store.error.value, /改选上一级/)
  assert.equal(store.needsRestart.value, false)
  assert.equal(store.preview.value, null)
  assert.equal(store.loading.value, false)
})


test('a failed safe exit offers restart and releases the busy indicator', async () => {
  const { store } = harness({ safeExit: async () => { throw Error('service drain failed') } })
  await store.safeExit()
  assert.equal(store.needsRestart.value, true)
  assert.equal(store.converting.value, false)
  assert.match(store.error.value, /重启当前程序/)
})

test('copy failure preserves recovery state and prevents further checks until restarted', async () => {
  const { store } = harness({ convert: async () => { throw Error('validation failed') }, discovery: async () => ({ operation: { phase: 'failed', target: 'D:/Copy' } }) })
  await store.inspectPortable('C:/Legacy')
  await store.convert('D:/Copy', false, 'C:/Legacy', true)
  assert.equal(store.needsRestart.value, true)
  assert.equal(store.discovery.value.operation.target, 'D:/Copy')
  await store.inspectPortable('C:/Legacy')
  assert.match(store.error.value, /先重启/)
})

test('changing target options discards a stale space-check response', async () => {
  let finish
  const { store } = harness({ space: () => new Promise(resolve => { finish = resolve }) })
  await store.inspectPortable('C:/Legacy')
  const pending = store.inspectSpace('D:/Copy', false)
  store.clearSpace()
  finish({ enough: true, requiredBytes: 1, freeBytes: 2 })
  await pending
  assert.equal(store.space.value, null)
})

test('backup explicitly keeps the original active library', async () => {
  const { store, calls } = harness()
  await store.inspectPortable()
  await store.convert('D:/Backup', false, undefined, false)
  assert.deepEqual(calls, [['D:/Backup', false, 'C:/Current/userdata', false]])
})

test('a long drain exposes continued waiting without offering an unsafe restart', async () => {
  const pending = '后台任务仍在结束，尚未开始复制。'
  const { store, calls } = harness({ safeExit: async () => { throw pending }, waitForDrain: async () => { throw pending } })
  await store.safeExit()
  assert.equal(store.waitingForTasks.value, true)
  assert.equal(store.needsRestart.value, false)
  await store.waitAndRestart()
  assert.equal(store.converting.value, false)
  assert.equal(store.waitingForTasks.value, true)
  assert.equal(calls.length, 0)
  await store.inspectPortable()
  assert.match(store.error.value, /继续等待/)
})

test('after the drain completes the explicit recovery action restarts once', async () => {
  const { store, calls } = harness()
  store.waitingForTasks.value = true
  await store.waitAndRestart()
  assert.equal(store.waitingForTasks.value, false)
  assert.deepEqual(calls, ['restart'])
})

test('reopening settings preserves the pending drain recovery action and message', async () => {
  const { store } = harness({ safeExit: async () => { throw '后台任务仍在结束，请继续等待' } })
  await store.safeExit()
  await store.load()
  assert.equal(store.waitingForTasks.value, true)
  assert.match(store.error.value, /继续等待/)
  assert.equal(store.directory.value.mode, 'portable')
})

test('an obsolete space check cannot clear the newer pending indicator', async () => {
  const finish = []
  const { store } = harness({ space: () => new Promise(resolve => finish.push(resolve)) })
  await store.inspectPortable()
  const first = store.inspectSpace('D:/One', true)
  const second = store.inspectSpace('D:/Two', true)
  finish[0]({ enough: true })
  await first
  assert.equal(store.checkingSpace.value, true)
  assert.equal(store.space.value, null)
  finish[1]({ enough: false })
  await second
  assert.equal(store.checkingSpace.value, false)
  assert.equal(store.space.value.enough, false)
})

test('startMigration automatically continues waiting across pending drain windows and restarts once ready', async () => {
  const pending = '后台任务仍在结束或进程尚未退出，请继续等待'
  let waits = 0
  const { store, calls } = harness({
    prepareMigration: async () => { throw pending },
    waitForDrain: async () => {
      waits += 1
      if (waits < 2) throw pending
    },
  })
  await store.startMigration()
  assert.equal(waits, 2)
  assert.equal(store.waitingForTasks.value, false)
  assert.equal(store.needsRestart.value, true)
  assert.deepEqual(calls, ['restart'])
})

test('syncBootMigrationUi renders progress percentage and binds cancellation', async () => {
  const serverSource = fs.readFileSync(path.join(__dirname, '../../src/config/server.ts'), 'utf8')
    .replace(/import\.meta\.env/g, '({})')
  const serverCode = ts.transpileModule(serverSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  const serverModule = { exports: {} }
  vm.runInNewContext(`(function(require,module,exports){${serverCode}\n})`)(name => {
    if (name === '@capacitor/core') return { Capacitor: { isNativePlatform: () => false } }
    if (name === '@capacitor/preferences') return { Preferences: { get: async () => ({ value: null }), set: async () => {} } }
    if (name === './nativeNetworkPolicy') return { withTemporaryServerAccess: fn => fn() }
    throw Error(name)
  }, serverModule, serverModule.exports)

  let cancelled = 0
  const elements = {
    '[data-startup-message]': { textContent: '' },
    '[data-migration-panel]': { hidden: true },
    '[data-migration-bar]': { max: 100, value: 0, removeAttribute() { this.value = null } },
    '[data-migration-detail]': { textContent: '' },
    '[data-migration-cancel]': { hidden: true, disabled: false, dataset: {}, onclick: null },
  }
  const fakeDoc = { querySelector: sel => elements[sel] || null }
  serverModule.exports.syncBootMigrationUi({
    apiUrl: '',
    sessionSecret: '',
    ready: false,
    phase: 'migrating',
    message: '正在复制并校验数据目录，请勿关闭行影集',
    cancellable: true,
    migrationProgress: { stage: 'copying', completed: 15, total: 30, bytesDone: 100 * 1024 * 1024, bytesTotal: 200 * 1024 * 1024 },
  }, async () => { cancelled += 1 }, fakeDoc)

  assert.equal(elements['[data-migration-panel]'].hidden, false)
  assert.equal(elements['[data-migration-bar]'].value, 50)
  assert.match(elements['[data-migration-detail]'].textContent, /50%/)
  assert.match(elements['[data-migration-detail]'].textContent, /15 \/ 30 个文件/)
  assert.equal(elements['[data-migration-cancel]'].hidden, false)
  elements['[data-migration-cancel]'].onclick()
  assert.equal(cancelled, 1)

  serverModule.exports.syncBootMigrationUi({
    apiUrl: 'http://127.0.0.1:8000',
    sessionSecret: 's',
    ready: true,
    phase: 'ready',
  }, async () => {}, fakeDoc)
  assert.equal(elements['[data-migration-panel]'].hidden, true)
})
