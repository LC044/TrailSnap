const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed } = require('vue')

const NIGHT_HOME_PATH = path.resolve(
  __dirname,
  '../../../official-site/.vitepress/theme/components/night/NightHome.vue',
)

function harness(options = {}) {
  const source = fs.readFileSync(NIGHT_HOME_PATH, 'utf8')
  const script = source.split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*$/gm, '')
  const calls = { observed: [], unobserved: [], disconnected: 0, frames: 0 }
  const scrollHandlers = []
  const observers = []
  const frames = []
  const reveals = (options.reveals ?? []).map(id => ({
    id,
    classList: { added: [], add(name) { this.added.push(name) } },
  }))
  const root = { querySelectorAll: () => reveals }

  class FakeIntersectionObserver {
    constructor(callback, init) {
      this.callback = callback
      this.init = init
      this.elements = []
      observers.push(this)
    }
    observe(element) { this.elements.push(element); calls.observed.push(element) }
    unobserve(element) { calls.unobserved.push(element) }
    disconnect() { calls.disconnected += 1 }
  }

  const context = {
    ref, computed,
    onMounted: fn => { context.__mount = fn },
    onBeforeUnmount: fn => { context.__unmount = fn },
    window: {
      scrollY: options.scrollY ?? 0,
      innerHeight: options.innerHeight ?? 800,
      addEventListener: (name, handler) => { scrollHandlers.push(handler) },
      removeEventListener: (name, handler) => {
        const index = scrollHandlers.indexOf(handler)
        if (index >= 0) scrollHandlers.splice(index, 1)
      },
    },
    document: { documentElement: { scrollHeight: options.scrollHeight ?? 6000 } },
    requestAnimationFrame: fn => { calls.frames += 1; frames.push(fn); return calls.frames },
    IntersectionObserver: FakeIntersectionObserver,
    fetch: async () => ({ json: async () => options.version ?? [] }),
  }
  vm.createContext(context)
  vm.runInContext(ts.transpileModule(script + `
\nglobalThis.page = { showDock, version, root };
`, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText, context)
  context.page.root.value = root
  return {
    page: context.page,
    calls,
    context,
    observers,
    reveals,
    scrollHandlers,
    flush: () => { const queued = frames.splice(0); queued.forEach(fn => fn()) },
  }
}

test('the quick dock only appears in the middle of the page', () => {
  const h = harness({ scrollY: 0, innerHeight: 800, scrollHeight: 6000 })
  h.context.__mount()
  h.flush()
  assert.equal(h.page.showDock.value, false)

  h.context.window.scrollY = 900
  h.scrollHandlers[0]()
  h.flush()
  assert.equal(h.page.showDock.value, true)

  h.context.window.scrollY = 5900
  h.scrollHandlers[0]()
  h.flush()
  assert.equal(h.page.showDock.value, false)
})

test('repeated scroll events collapse into a single animation frame', () => {
  const h = harness({ scrollY: 900, innerHeight: 800, scrollHeight: 6000 })
  h.context.__mount()
  h.flush()
  const before = h.calls.frames
  h.scrollHandlers[0]()
  h.scrollHandlers[0]()
  h.scrollHandlers[0]()
  assert.equal(h.calls.frames - before, 1)
  h.flush()
  assert.equal(h.page.showDock.value, true)
})

test('revealed sections are marked as visible and stop being observed', () => {
  const h = harness({ reveals: [{ id: 'a' }, { id: 'b' }] })
  h.context.__mount()
  assert.equal(h.calls.observed.length, 2)
  const observer = h.observers[0]
  observer.callback([{ target: h.reveals[0], isIntersecting: true }])
  assert.deepEqual(h.reveals[0].classList.added, ['in'])
  assert.deepEqual(h.calls.unobserved, [h.reveals[0]])
})

test('the release version is taken from the last entry of version.json', async () => {
  const h = harness({ version: [{ version: '0.20.0' }, { version: '0.21.3' }] })
  h.context.__mount()
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(h.page.version.value, '0.21.3')
})

test('unmounting removes the scroll listener and disconnects the observer', () => {
  const h = harness()
  h.context.__mount()
  h.context.__unmount()
  assert.equal(h.scrollHandlers.length, 0)
  assert.equal(h.calls.disconnected, 1)
})