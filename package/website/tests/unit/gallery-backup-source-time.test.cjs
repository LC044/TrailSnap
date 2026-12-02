const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const IMAGE_TAKEN = new Date(2026, 0, 2, 3, 4, 5).getTime()
const VIDEO_TAKEN = new Date(2026, 5, 7, 8, 9, 10).getTime()
const IMAGE_SOURCE_TIME = '2026-01-02T03:04:05'
const VIDEO_SOURCE_TIME = '2026-06-07T08:09:10'

function loadBackup() {
  const saved = new Map()
  const transferModule = { exports: {} }
  const transferSource = fs.readFileSync(path.resolve(__dirname, '../../src/utils/backupTransfer.ts'), 'utf8')
  const transferCode = ts.transpileModule(transferSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  vm.runInThisContext(`(function(module,exports){${transferCode}\n})`)(transferModule, transferModule.exports)
  const chunkModule = { exports: {} }
  const chunkCode = ts.transpileModule(fs.readFileSync(path.resolve(__dirname, '../../src/utils/uploadTransfer.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  vm.runInThisContext(`(function(module,exports){${chunkCode}\n})`)(chunkModule, chunkModule.exports)
  const native = {
    addListener: async () => {}, consumeNotificationAction: async () => ({ action: '' }),
    getNetworkStatus: async () => ({ connected: true, unmetered: true }),
    requestGalleryPermission: async () => ({ granted: true }), requestNotificationPermission: async () => {},
    countAssets: async () => ({ count: 1, bytes: 10 }),
    listAssets: async () => ({ assets: [], imageModified: 0, imageId: 0, videoModified: 0, videoId: 0, companionVideoId: 0, hasMore: false }),
    updateBackupNotification: async () => {}, cancelBackupNotification: async () => {},
  }
  const deps = {
    '@capacitor/core': { Capacitor: { convertFileSrc: value => value } },
    '@capacitor/preferences': { Preferences: {
      get: async ({ key }) => ({ value: saved.get(key) || null }),
      set: async ({ key, value }) => { saved.set(key, value) },
      remove: async ({ key }) => { saved.delete(key) },
    } },
    '@/api/album': { albumService: {} }, '@/utils/uploadTransfer': chunkModule.exports,
    '@/config/server': { getServerUrl: () => 'http://test' },
    '@/stores/user': { useUserStore: () => ({ token: 'test', userInfo: { id: 'user' } }) },
    '@/router': { default: { push: async () => {} } },
    '@/native/galleryBackup': { galleryBackupNative: native, supportsGalleryBackup: () => true },
    '@/utils/backupTransfer': transferModule.exports,
  }
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/composables/useGalleryBackup.ts'), 'utf8')
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
  const module = { exports: {} }
  vm.runInThisContext(`(function(require,module,exports){${code}\n})`)(
    name => deps[name] || require(name), module, module.exports,
  )
  return { backup: module.exports.useGalleryBackup(), saved, native, album: deps['@/api/album'].albumService }
}

function prepareSinglePage(native, assets) {
  native.countAssets = async () => ({ count: assets.length, bytes: assets.reduce((sum, asset) => sum + asset.size, 0) })
  native.listAssets = async () => ({ assets, imageModified: 1, imageId: 1, videoModified: 0, videoId: 0, companionVideoId: 0, hasMore: false })
  native.calculateAssetMd5 = async ({ uri }) => ({ md5: String(uri).replace(/[^a-z]/g, 'a').repeat(32).slice(0, 32) })
  native.exportAsset = async () => ({ path: 'data:application/octet-stream;base64,YWJjZGU=' })
  native.releaseAsset = async () => {}
}

const emptyPresence = () => ({ existing: new Set(), complete: new Set(), livePhotos: new Set(), hashes: new Set() })

test('the presence check carries the source photo time of the scanned assets', async () => {
  const { backup, native, album } = loadBackup()
  const asset = { kind: 'image', name: 'a.jpg', uri: 'image', backupKey: 'key-1', size: 5, modifiedMs: 1, takenMs: IMAGE_TAKEN, relativePath: '' }
  prepareSinglePage(native, [asset])
  const calls = []
  album.checkBackupKeys = async (...args) => { calls.push(args); return emptyPresence() }
  album.uploadPhoto = async () => {}
  await backup.runBackup({ manual: true })
  assert.equal(backup.status.value, 'idle')
  const presenceCall = calls.find(args => args[0].length)
  assert.ok(presenceCall, 'the backup should query the server for the scanned keys')
  assert.deepEqual(presenceCall[0], ['key-1'])
  assert.deepEqual(presenceCall[2], { 'key-1': IMAGE_SOURCE_TIME })
})

test('an asset without a shooting time sends no source photo time', async () => {
  const { backup, native, album } = loadBackup()
  const asset = { kind: 'image', name: 'a.jpg', uri: 'image', backupKey: 'key-1', size: 5, modifiedMs: 1, takenMs: 0, relativePath: '' }
  prepareSinglePage(native, [asset])
  const calls = []
  album.checkBackupKeys = async (...args) => { calls.push(args); return emptyPresence() }
  album.uploadPhoto = async () => {}
  await backup.runBackup({ manual: true })
  assert.equal(backup.status.value, 'idle')
  const presenceCall = calls.find(args => args[0].length)
  assert.ok(presenceCall)
  assert.deepEqual(presenceCall[2], {})
})

test('a photo that exists on the server but lost its file is uploaded again with replace_existing', async () => {
  const { backup, native, album } = loadBackup()
  const asset = { kind: 'image', name: 'a.jpg', uri: 'image', backupKey: 'key-1', size: 5, modifiedMs: 1, takenMs: IMAGE_TAKEN, relativePath: '' }
  prepareSinglePage(native, [asset])
  album.checkBackupKeys = async keys => keys.length
    ? { existing: new Set(['key-1']), complete: new Set(), livePhotos: new Set(), hashes: new Set() }
    : emptyPresence()
  const uploads = []
  album.uploadPhoto = async (...args) => { uploads.push(args) }
  await backup.runBackup({ manual: true })
  assert.equal(backup.status.value, 'idle')
  assert.equal(uploads.length, 1)
  assert.equal(uploads[0][3], 'key-1')
  assert.equal(uploads[0][5], true)
  assert.equal(uploads[0][6], IMAGE_SOURCE_TIME)
  assert.equal(backup.backedUp.value, 1)
})

test('a late live-photo companion sends the shooting time of both the video and its image', async () => {
  const { backup, native, album } = loadBackup()
  const image = { kind: 'image', name: 'a.jpg', uri: 'image', backupKey: 'image-key', size: 5, modifiedMs: 1, takenMs: IMAGE_TAKEN, relativePath: '' }
  const video = { kind: 'video', name: 'a.mp4', uri: 'video', backupKey: 'video-key', size: 5, modifiedMs: 1, takenMs: VIDEO_TAKEN, relativePath: '' }
  video.liveCompanion = image
  prepareSinglePage(native, [video])
  const calls = []
  album.checkBackupKeys = async (...args) => { calls.push(args); return emptyPresence() }
  album.checkLiveBackupContent = async () => ({ 'image-key': { image_exists: true, video_exists: true, complete: true } })
  album.uploadMissingLiveContent = async () => ({ file_type: 'live_photo' })
  await backup.runBackup({ manual: true })
  assert.equal(backup.status.value, 'idle')
  const presenceCall = calls.find(args => args[0].length)
  assert.ok(presenceCall)
  assert.deepEqual(presenceCall[0].sort(), ['image-key', 'video-key'])
  assert.deepEqual(presenceCall[2], { 'video-key': VIDEO_SOURCE_TIME, 'image-key': IMAGE_SOURCE_TIME })
  assert.equal(backup.skipped.value, 1)
})
