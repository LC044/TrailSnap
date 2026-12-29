const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const compiler = require('vue/compiler-sfc')

const file = path.resolve(__dirname, '../../src/components/UnifiedPhotoPage.vue')
const script = compiler.parse(fs.readFileSync(file, 'utf8')).descriptor.scriptSetup.content
const between = (from, to) => script.slice(script.indexOf(from), script.indexOf(to, script.indexOf(from)))
const open = between('let openedLightboxId', 'const closeLightbox')
const onClose = between('watch(lightboxImage, (image, previous)', 'const preferenceKey')

const photos = ['a', 'b', 'c', 'd'].map(id => ({ id }))

function fixture({ visible = [] } = {}) {
  const scrolled = []
  let watcher
  const context = vm.createContext({
    props: { photos }, lightboxImage: { value: null }, viewer: { open() {} }, lightboxInitialDetails: { value: false },
    watch: (_, callback) => { watcher = callback }, emit() {}, nextTick: async () => {},
    galleryRef: { value: { scrollToPhoto: async (photo, top) => scrolled.push([photo.id, top]) } },
    layoutMode: { value: 'grid' }, headerHeight: { value: 64 },
    window: { innerHeight: 900 }, CSS: { escape: s => s },
    document: { querySelector: selector => {
      const id = selector.match(/"(.+)"/)[1]
      return { getBoundingClientRect: () => (visible.includes(id) ? { height: 100, top: 200, bottom: 300 } : { height: 100, top: 2000, bottom: 2100 }) }
    } },
    console,
  })
  const code = ts.transpileModule(`let pendingLightboxMove = null; let lastViewedId = '';\n${open}\n${onClose}\nthis.openLightbox = openLightbox`, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText
  vm.runInContext(code, context)
  const close = async photo => { watcher(null, photo); await new Promise(r => setImmediate(r)) }
  return { context, scrolled, close }
}

test('closing after browsing to another photo scrolls the wall to the last viewed photo', async () => {
  const f = fixture()
  f.context.openLightbox(photos[0])
  await f.close(photos[3])
  assert.deepEqual(f.scrolled, [['d', 300]])
})

test('opening by index works the same way', async () => {
  const f = fixture()
  f.context.openLightbox(1)
  await f.close(photos[2])
  assert.deepEqual(f.scrolled.map(([id]) => id), ['c'])
})

test('closing on the photo that was opened leaves the wall where it is', async () => {
  const f = fixture()
  f.context.openLightbox(photos[1])
  await f.close(photos[1])
  assert.deepEqual(f.scrolled, [])
})

test('no scroll when the last viewed photo is already on screen', async () => {
  const f = fixture({ visible: ['c'] })
  f.context.openLightbox(photos[0])
  await f.close(photos[2])
  assert.deepEqual(f.scrolled, [])
})
