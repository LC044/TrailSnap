const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed, onMounted, onUnmounted } = require('vue')

function loadHelper(name) {
  const source = fs.readFileSync(path.resolve(__dirname, `../../src/utils/${name}.ts`), 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  vm.runInThisContext(`(function(module,exports){${code}\n})`)(module, module.exports)
  return module.exports
}

function harness(options = {}) {
  const calls = { photos: [], albums: [], lock: 0, invalidated: [], warnings: [], errors: [], successes: [] }
  const api = {
    status: async () => options.status ?? { exists: true, password_required: true },
    setup: async () => ({ code: 0 }),
    unlock: async () => options.grant ?? 'grant-token',
    lock: async () => { calls.lock += 1; return { code: 0 } },
    albums: async (...args) => { calls.albums.push(args); return options.albums ?? [] },
    createAlbum: async () => ({ data: 'album-1' }),
    deleteAlbum: async () => ({ code: 0 }),
    photos: async (...args) => { calls.photos.push(args); return options.photos ?? [] },
    moveIntoAlbum: async () => ({ code: 0 }),
    restore: options.restore ?? (async () => ({ code: 0 })),
    removeFromAlbum: async () => ({ code: 0 }),
    preview: async () => new Blob(),
    original: async () => new Blob(),
    liveVideo: async () => new Blob(),
    metadata: async () => ({}),
    changePassword: async () => ({ code: 0 }),
    recoverPassword: async () => ({ code: 0 }),
  }
  if (Array.isArray(options.photoPages)) {
    let index = 0
    api.photos = async (...args) => {
      calls.photos.push(args)
      return options.photoPages[index++] ?? []
    }
  }
  if (options.photoHandler) {
    api.photos = async (...args) => { calls.photos.push(args); return options.photoHandler(...args) }
  }

  const source = fs.readFileSync(path.resolve(__dirname, '../../src/views/PrivacyPage.vue'), 'utf8')
  const script = source.split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*$/gm, '')
  const context = {
    ref, computed, onMounted() {}, onUnmounted() {},
    useIntersectionObserver() {},
    formatVideoDuration: loadHelper('videoDuration').formatVideoDuration,
    timelineParts: loadHelper('photoTimeline').timelineParts,
    privacyApi: api,
    usePrivacyStore: () => ({ invalidatePhotos: ids => calls.invalidated.push(ids ?? []) }),
    ElMessage: {
      success: msg => calls.successes.push(msg),
      error: msg => calls.errors.push(msg),
      warning: msg => calls.warnings.push(msg),
    },
    ElMessageBox: { confirm: async () => true },
    window: { setTimeout: () => 1, clearTimeout() {}, getComputedStyle: () => ({ overflowY: 'auto' }) },
    URL: { createObjectURL: () => 'blob:x', revokeObjectURL() {} },
    AbortController,
    setTimeout: () => 1,
    clearTimeout() {},
  }
  vm.createContext(context)
  vm.runInContext(ts.transpileModule(script + `
\nglobalThis.page = { initialize, unlock, lock, refresh, loadNextPage, selectAlbum, restorePhotos,
  removePhotos, addToAlbum, applySelection, grant, password, passwordRequired, items, hasMore,
  selectedIds, error, busy, nextPageError, galleryImages, timelineStats, canBrowse };
`, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText, context)
  return { page: context.page, calls, api }
}

test('unlocking stores the grant, loads the private space and locking drops the session', async () => {
  const h = harness({ status: { exists: true, password_required: true }, grant: 'grant-1', albums: [{ id: 'a1', name: '私密' }] })
  await h.page.initialize()
  assert.equal(h.page.passwordRequired.value, true)
  assert.equal(h.page.canBrowse.value, false)
  assert.deepEqual(h.calls.albums, [])

  h.page.password.value = 'secret'
  await h.page.unlock()
  assert.equal(h.page.grant.value, 'grant-1')
  assert.deepEqual(h.calls.albums, [['grant-1']])
  assert.equal(h.page.canBrowse.value, true)

  await h.page.lock()
  assert.equal(h.page.grant.value, '')
  assert.equal(h.calls.lock, 1)
  assert.equal(h.page.canBrowse.value, false)
})

test('the private timeline pages with a cursor and only reports more pages on a full page', async () => {
  const photo = id => ({ id, filename: null, photo_time: null, upload_time: null, width: 1, height: 1, size: 1, duration: null, file_type: 'image' })
  const first = Array.from({ length: 50 }, (_, index) => photo(`p${index}`))
  const second = [photo('last')]
  const h = harness({
    status: { exists: true, password_required: true },
    grant: 'grant-1',
    photoPages: [first, second],
  })
  await h.page.initialize()
  h.page.password.value = 'secret'
  await h.page.unlock()
  assert.equal(h.page.items.value.length, 50)
  assert.equal(h.page.hasMore.value, true)
  assert.deepEqual(h.calls.photos[0], ['grant-1', undefined, undefined])

  await h.page.loadNextPage()
  assert.equal(h.page.items.value.length, 51)
  assert.equal(h.page.hasMore.value, false)
  assert.deepEqual(h.calls.photos[1], ['grant-1', photo('p49'), undefined])
})

test('a late page response is discarded once the grant changed', async () => {
  let release
  const h = harness({
    status: { exists: true, password_required: false },
    photoHandler: () => new Promise(resolve => { release = resolve }),
  })
  const pending = h.page.refresh(true)
  h.page.grant.value = 'other-grant'
  release([{ id: 'x', filename: null, photo_time: null, upload_time: null, width: 1, height: 1, size: 1, duration: null, file_type: 'image' }])
  await pending
  assert.equal(h.page.items.value.length, 0)
})

test('restoring photos invalidates the ordinary gallery and reloads the private list', async () => {
  const h = harness({ status: { exists: true, password_required: false } })
  await h.page.initialize()
  h.page.selectedIds.value = ['a', 'b']
  await h.page.restorePhotos()
  assert.equal(h.calls.invalidated.length, 1)
  assert.deepEqual(h.calls.invalidated[0], [])
  assert.equal(h.page.items.value.length, 0)
})

test('a failing batch reports only the completed part instead of claiming a full success', async () => {
  const seen = []
  const h = harness({
    status: { exists: true, password_required: false },
    restore: async (_grant, ids) => {
      seen.push(ids.length)
      if (seen.length === 2) throw new Error('batch failed')
      return { code: 0 }
    },
  })
  await h.page.initialize()
  h.page.selectedIds.value = Array.from({ length: 501 }, (_, index) => `p${index}`)
  await h.page.restorePhotos()
  assert.deepEqual(seen, [500, 1])
  assert.equal(h.calls.warnings.length, 1)
  assert.match(h.calls.warnings[0], /已处理 500 项/)
  assert.match(h.page.error.value, /操作失败/)
})

