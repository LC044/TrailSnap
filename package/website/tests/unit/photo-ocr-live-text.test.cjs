const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed, reactive } = require('vue')

const root = path.resolve(__dirname, '../../src')
const transpile = source => ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText

const ocrUtilsModule = { exports: {} }
vm.runInNewContext(
  transpile(fs.readFileSync(path.join(root, 'utils/photoOCR.ts'), 'utf8')),
  { exports: ocrUtilsModule.exports, module: ocrUtilsModule },
)
const {
  containImageRect,
  containOCRBox,
  layoutOCRRecords,
  formatOCRRecordsText,
  normalizeSelectedOCRText,
} = ocrUtilsModule.exports

const record = (id, text, polygon, text_score = 0.98) => ({
  id,
  photo_id: 'photo-1',
  text,
  text_score,
  polygon,
})

test('containOCRBox excludes object-contain margins for portrait screenshots and landscape photos', () => {
  const imageRect = containImageRect(1000, 800, 400, 800)
  assert.deepEqual({ ...imageRect }, { x: 300, y: 0, width: 400, height: 800 })

  // Normalized [0.1, 0.2] -> [0.6, 0.25] on 400x800 portrait inside 1000x800 stage
  const portraitBox = containOCRBox(
    record(1, 'vivo WATCH 3', [[0.1, 0.2], [0.6, 0.2], [0.6, 0.25], [0.1, 0.25]]),
    1000,
    800,
    400,
    800,
  )
  assert.ok(portraitBox)
  assert.ok(Math.abs(portraitBox.x - 340) < 1e-6)
  assert.ok(Math.abs(portraitBox.y - 160) < 1e-6)
  assert.ok(Math.abs(portraitBox.width - 200) < 1e-6)
  assert.ok(Math.abs(portraitBox.height - 40) < 1e-6)
  assert.equal(portraitBox.angleDeg, 0)
  assert.equal(portraitBox.vertical, false)
  // Effective rendered width after scaleFactor matches box width
  assert.ok(Math.abs(portraitBox.rawSize * portraitBox.scaleFactor - portraitBox.width) < 1e-6)

  // Landscape 800x400 inside 400x400 container -> 100px top/bottom letterbox
  const landscapeBox = containOCRBox(
    record(2, '维修价格', [[0.25, 0.5], [0.75, 0.5], [0.75, 0.6], [0.25, 0.6]]),
    400,
    400,
    800,
    400,
  )
  assert.ok(landscapeBox)
  assert.ok(Math.abs(landscapeBox.x - 100) < 1e-6)
  assert.ok(Math.abs(landscapeBox.y - 200) < 1e-6)
  assert.ok(Math.abs(landscapeBox.width - 200) < 1e-6)
  assert.ok(Math.abs(landscapeBox.height - 20) < 1e-6)
})

test('containOCRBox handles tilted baselines, vertical CJK columns, border overhang, and rejects invalid polygons', () => {
  // 30-degree tilted quad in a 1000x1000 image & container
  const cos30 = Math.cos(Math.PI / 6)
  const sin30 = Math.sin(Math.PI / 6)
  const w = 0.2
  const h = 0.04
  const p0 = [0.2, 0.3]
  const p1 = [p0[0] + w * cos30, p0[1] + w * sin30]
  const p3 = [p0[0] - h * sin30, p0[1] + h * cos30]
  const p2 = [p1[0] - h * sin30, p1[1] + h * cos30]

  const tilted = containOCRBox(record(3, '倾斜路牌', [p0, p1, p2, p3]), 1000, 1000, 1000, 1000)
  assert.ok(tilted)
  assert.ok(Math.abs(tilted.angleDeg - 30) < 0.05)
  assert.ok(Math.abs(tilted.width - 200) < 0.05)
  assert.ok(Math.abs(tilted.height - 40) < 0.05)

  // Upright vertical text column
  const vertical = containOCRBox(
    record(4, '竖排文字', [[0.8, 0.1], [0.84, 0.1], [0.84, 0.4], [0.8, 0.4]]),
    500,
    500,
    500,
    500,
  )
  assert.ok(vertical)
  assert.equal(vertical.vertical, true)

  // Minor detector overhang near border is clamped rather than dropped
  const overhang = containOCRBox(
    record(5, '边缘字', [[-0.02, 0.1], [0.2, 0.1], [0.2, 0.18], [-0.02, 0.18]]),
    500,
    500,
    500,
    500,
  )
  assert.ok(overhang)
  assert.equal(overhang.x, 0)

  // Blank text and corrupt polygons return null
  assert.equal(containOCRBox(record(6, '   ', [[0, 0], [1, 0], [1, 1], [0, 1]]), 500, 500, 500, 500), null)
  assert.equal(containOCRBox(record(7, 'bad', [[0, 0], [2, 0], [2, 1], [0, 1]]), 500, 500, 500, 500), null)
  assert.equal(containOCRBox(record(8, 'bad', [[0, 0], [0.5, NaN], [0.5, 0.5]]), 500, 500, 500, 500), null)
  assert.equal(containOCRBox(record(9, 'bad', [[0.1, 0.1], [0.5, 0.1], [0.5, 0.2], [0.1, 0.2]]), 0, 500, 500, 500), null)
})

test('layoutOCRRecords sorts multi-column lines in reading order and separates same-row vs cross-row text', () => {
  // Out-of-order records simulating a price table screenshot
  const records = [
    record(10, '¥290', [[0.75, 0.502], [0.88, 0.502], [0.88, 0.542], [0.75, 0.542]]),
    record(11, '¥566', [[0.75, 0.302], [0.88, 0.302], [0.88, 0.342], [0.75, 0.342]]),
    record(12, '设备信息', [[0.1, 0.1], [0.3, 0.1], [0.3, 0.14], [0.1, 0.14]]),
    record(13, '后盖', [[0.12, 0.5], [0.24, 0.5], [0.24, 0.54], [0.12, 0.54]]),
    record(14, '屏幕', [[0.12, 0.3], [0.24, 0.3], [0.24, 0.34], [0.12, 0.34]]),
  ]

  const ordered = Array.from(layoutOCRRecords(records, 600, 1000, 600, 1000))
  assert.deepEqual(
    ordered.map(item => item.text),
    ['设备信息', '屏幕', '¥566', '后盖', '¥290'],
  )
  assert.deepEqual(
    ordered.map(item => item.sameLineNext),
    [false, true, false, true, false],
  )
  assert.equal(
    formatOCRRecordsText(ordered),
    '设备信息\n屏幕 ¥566\n后盖 ¥290',
  )
  assert.equal(
    normalizeSelectedOCRText('  屏幕 ¥566  \r\n  后盖 ¥290 \n '),
    '屏幕 ¥566\n后盖 ¥290',
  )
})

test('PhotoLightbox debounces automatic OCR loading, reuses loaded records, and discards stale responses', async () => {
  const source = fs.readFileSync(path.join(root, 'components/PhotoLightbox.vue'), 'utf8')
  const start = source.indexOf('// OCR Methods')
  const end = source.indexOf('// Face Highlight Methods', start)

  const timers = new Map()
  let timerSeq = 0
  const pending = []
  let errorToasts = 0

  const state = {
    ref,
    computed,
    props: reactive({ image: { id: 'p1' }, visible: true, privateMedia: false }),
    canShowFaces: ref(true),
    showFaces: ref(false),
    selectedPhotoFace: ref(null),
    showOCR: ref(false),
    ocrLoading: ref(false),
    ocrRecords: ref([]),
    highlightedOCR: ref(null),
    hasOCRSelection: ref(false),
    loadedOCRPhotoId: ref(null),
    ocrRequest: 0,
    ocrLoadTimer: null,
    finishOCRSelectionDrag() {},
    finishMobileDetailsSettle() {},
    window: { removeEventListener() {} },
    console: { error() {} },
    ElMessage: { error() { errorToasts++ } },
    setTimeout(fn) { const id = ++timerSeq; timers.set(id, fn); return id },
    clearTimeout(id) { timers.delete(id) },
    watch(_sources, fn, options) {
      if (!state._watchers) state._watchers = []
      state._watchers.push(fn)
      if (options?.immediate) fn([false, null])
    },
    ocrApi: {
      getOCR: id => new Promise((resolve, reject) => pending.push({ id, resolve, reject })),
    },
  }

  vm.createContext(state)
  vm.runInContext(
    transpile(source.slice(start, end) + '\nglobalThis.api = { toggleOCR, fetchOCR, loadPhotoOCR };'),
    state,
  )

  const triggerOCRWatch = () => state._watchers[1]()
  const flushTimers = () => {
    for (const [id, fn] of [...timers]) {
      timers.delete(id)
      fn()
    }
  }

  // Rapidly switching photos only triggers one request for the latest photo
  state.props.image = { id: 'p2' }; triggerOCRWatch()
  state.props.image = { id: 'p3' }; triggerOCRWatch()
  assert.equal(timers.size, 1)
  flushTimers()
  assert.equal(pending.length, 1)
  assert.equal(pending[0].id, 'p3')

  // Switching to p4 before p3 resolves discards p3's response and silent error
  state.props.image = { id: 'p4' }; triggerOCRWatch()
  flushTimers()
  assert.equal(pending.length, 2)
  pending[0].reject(new Error('stale error'))
  await Promise.resolve()
  assert.equal(errorToasts, 0)

  pending[1].resolve({ count: 1, records: [{ id: 99, photo_id: 'p4', text: '屏幕 ¥566', text_score: 0.99, polygon: [] }] })
  await Promise.resolve()
  await Promise.resolve()
  assert.equal(state.ocrRecords.value.length, 1)
  assert.equal(state.loadedOCRPhotoId.value, 'p4')

  // Toggling explicit OCR sidebar reuses already loaded p4 records without extra fetch
  await state.api.toggleOCR()
  assert.equal(state.showOCR.value, true)
  assert.equal(pending.length, 2)

  // Closing the viewer cancels pending timer and clears state
  state.props.visible = false
  triggerOCRWatch()
  assert.equal(state.ocrRecords.value.length, 0)
  assert.equal(timers.size, 0)
})

test('PhotoLightbox mouse gestures let OCR text be selected and double-clicked without panning, zooming, or closing', () => {
  const source = fs.readFileSync(path.join(root, 'components/PhotoLightbox.vue'), 'utf8')
  const stateSection = source.slice(
    source.indexOf('// OCR State'),
    source.indexOf('const imageRef = ref'),
  )
  const tapSection = source.slice(
    source.indexOf('const handleMediaTap ='),
    source.indexOf('useOverlayStack('),
  )
  const dragSection = source.slice(
    source.indexOf('let mouseDragOrigin:'),
    source.indexOf('const onDrag ='),
  )

  class Element {
    constructor(dataset = {}) { this.dataset = dataset }
    closest() { return this }
  }

  let closed = 0
  let zooms = 0
  let cleared = 0
  let now = 1000
  const timers = new Map()
  let timerSeq = 0
  const windowListeners = new Map()

  const ctx = {
    ref,
    props: { visible: true },
    suppressNextTap: ref(false),
    suppressTapTimer: null,
    mediaTapTimer: null,
    lastTouchZoomAt: 0,
    photoFaces: ref([]),
    selectedPhotoFace: ref(null),
    controlsVisible: ref(true),
    scale: ref(2.5),
    translateX: ref(0),
    translateY: ref(0),
    startX: ref(0),
    startY: ref(0),
    isDragging: ref(false),
    showSidebar: ref(false),
    showOCR: ref(false),
    isCurrentVideo: ref(false),
    panoramaActive: ref(false),
    isEditing: ref(false),
    Element,
    performance: { now: () => now },
    window: {
      addEventListener(type, fn) { windowListeners.set(type, fn) },
      removeEventListener(type) { windowListeners.delete(type) },
    },
    setTimeout(fn) { const id = ++timerSeq; timers.set(id, fn); return id },
    clearTimeout(id) { timers.delete(id) },
    close() { closed++ },
    setPhotoZoom() { zooms++ },
    resetZoom() { zooms++ },
    onDrag() {},
    stopDrag() {},
  }

  vm.createContext(ctx)
  vm.runInContext(
    transpile(`${stateSection}\n${tapSection}\n${dragSection}\nglobalThis.subject = {
      ocrOverlayRef, hasOCRSelection, isDragging, controlsVisible,
      startDrag, handleMediaTap, handleMediaDoubleClick, handleShellClick
    }`),
    ctx,
  )

  const ocrEl = new Element({ ocrSelectable: '' })
  const plainEl = new Element({})

  // 1. Mousedown on OCR text while zoomed in (2.5x) does NOT pan the photo
  ctx.subject.startDrag({ button: 0, clientX: 100, clientY: 120, target: ocrEl })
  assert.equal(ctx.subject.isDragging.value, false)

  // Overshooting mouseup onto shell suppresses accidental close
  windowListeners.get('mouseup')()
  ctx.subject.handleShellClick()
  assert.equal(closed, 0)

  // 2. Double-clicking OCR text does NOT zoom/reset photo; double-clicking plain area DOES
  let prevented = 0
  ctx.subject.handleMediaDoubleClick({ clientX: 100, clientY: 120, target: ocrEl, preventDefault() { prevented++ } })
  assert.equal(zooms, 0)
  assert.equal(prevented, 0)

  ctx.subject.handleMediaDoubleClick({ clientX: 100, clientY: 120, target: plainEl, preventDefault() { prevented++ } })
  assert.equal(zooms, 1)
  assert.equal(prevented, 1)

  // 3. Clicking blank area when OCR text is selected clears selection first without toggling controls or closing
  now += 1000
  ctx.scale.value = 1
  ctx.suppressNextTap.value = false
  ctx.subject.ocrOverlayRef.value = { clearSelection() { cleared++; return true } }
  ctx.subject.handleMediaTap({ target: plainEl })
  for (const [id, fn] of [...timers]) { timers.delete(id); fn() }
  assert.equal(cleared, 1)
  assert.equal(ctx.subject.controlsVisible.value, true)

  // 4. Mousedown on plain area while zoomed in STILL pans the photo normally
  ctx.scale.value = 2
  ctx.subject.startDrag({ button: 0, clientX: 50, clientY: 60, target: plainEl })
  assert.equal(ctx.subject.isDragging.value, true)
})

test('PhotoLightbox and PhotoTextOverlay setup() execute cleanly on HomePage mount without TDZ errors', () => {
  const vueRuntime = require('vue')
  const compiler = require('vue/compiler-sfc')

  const compileSfcSetup = relPath => {
    const raw = fs.readFileSync(path.join(root, relPath), 'utf8')
    const script = compiler.compileScript(compiler.parse(raw).descriptor, { id: relPath }).content
    const code = transpile(script)
    const mod = { exports: {} }
    const stubModule = new Proxy({}, {
      get(_target, prop) {
        if (prop === '__esModule') return true
        if (prop === 'useZIndex') return () => ({ nextZIndex: () => 2010 })
        if (prop === 'useOriginalPhoto') return () => ({
          displayImageSrc: vueRuntime.ref(''),
          showOriginal: vueRuntime.ref(false),
          currentImageLoaded: vueRuntime.ref(false),
          toggleOriginal() {},
        })
        if (prop === 'usePrivacyStore') return () => ({ enabled: false, invalidatePhotos() {} })
        if (prop === 'useUserStore') return () => ({ userInfo: { id: 'u1' } })
        if (prop === 'useRouter') return () => ({ push() {} })
        return () => {}
      },
    })
    const sandbox = {
      window: {
        location: { href: 'http://localhost:5176/' },
        history: { state: {}, pushState() {}, back() {} },
        matchMedia: () => ({ matches: false }),
        addEventListener() {},
        removeEventListener() {},
      },
      document: {
        activeElement: null,
        addEventListener() {},
        removeEventListener() {},
      },
      localStorage: { getItem: () => '1', setItem() {} },
      performance: { now: () => 0 },
      requestAnimationFrame: () => 1,
      cancelAnimationFrame() {},
      setTimeout: () => 1,
      clearTimeout() {},
      setInterval: () => 1,
      clearInterval() {},
      Element: class {},
      HTMLElement: class {},
      console,
    }
    vm.runInNewContext(`(function(require,module,exports){${code}\n})`, sandbox)(
      specifier => (specifier === 'vue' ? vueRuntime : stubModule),
      mod,
      mod.exports,
    )
    return mod.exports.default
  }

  const LightboxDef = compileSfcSetup('components/PhotoLightbox.vue')
  assert.doesNotThrow(() => {
    LightboxDef.setup(
      { visible: false, image: null, images: [], currentIndex: -1, hasPrev: false, hasNext: false },
      { emit() {}, expose() {}, attrs: {}, slots: {} },
    )
  })

  const OverlayDef = compileSfcSetup('components/PhotoTextOverlay.vue')
  assert.doesNotThrow(() => {
    OverlayDef.setup(
      { records: [], imageElement: null, loaded: false, zoom: 1, revealAll: false, highlightedId: null },
      { emit() {}, expose() {}, attrs: {}, slots: {} },
    )
  })
})

