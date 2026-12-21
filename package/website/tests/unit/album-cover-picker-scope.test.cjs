const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const compiler = require('vue/compiler-sfc')

const read = file => fs.readFileSync(path.resolve(__dirname, '../../src', file), 'utf8')
const templateOf = file => compiler.parse(read(file)).descriptor.template.content
const scriptOf = file => compiler.parse(read(file)).descriptor.scriptSetup.content

test('album cover picker gets its own store and the album id', () => {
  const template = templateOf('views/album/AlbumDetail.vue')
  const dialog = template.slice(template.indexOf('v-model="showCoverSelector"') - 40, template.indexOf('@select="handleCoverSelected"'))
  assert.match(dialog, /:store="coverPickerStore"/)
  assert.match(dialog, /:album-id="albumId"/)
  assert.ok(read('stores/albumCoverPickerStore.ts').includes("defineStore('albumCoverPicker'"))
})

test('PhotoSelector loads album photos instead of the whole library when albumId is set', () => {
  const script = scriptOf('components/PhotoSelector.vue')
  const start = script.indexOf('const reloadStore')
  const end = script.indexOf('store.value.loadPhotos(reset)', start) + 'store.value.loadPhotos(reset)'.length
  const snippet = script.slice(start, end)
  const calls = []
  const store = { value: {
    loadAlbumPhotos: (id, reset) => calls.push(['album', id, reset]),
    loadPhotos: reset => calls.push(['all', reset]),
  } }
  const make = props => new Function('props', 'store', `${ts.transpileModule(snippet, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText}; return reloadStore`)(props, store)

  make({ albumId: 'album-1' })(true)
  make({ albumId: 'album-1' })(false)
  make({})(true)
  assert.deepEqual(calls, [['album', 'album-1', true], ['album', 'album-1', false], ['all', true]])
})

test('library-wide search is hidden while picking from one album', () => {
  const template = templateOf('components/PhotoSelector.vue')
  assert.match(template, /<button v-if="!albumId"[^>]*aria-label="搜索照片"/)
})
