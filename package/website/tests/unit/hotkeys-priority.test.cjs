const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const SOURCE = path.resolve(__dirname, '../../src/composables/useHotkeys.ts')

function loadHotkeys() {
  const source = fs.readFileSync(SOURCE, 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText

  const listeners = []
  const document = {
    addEventListener(type, handler) {
      if (type === 'keydown') listeners.push(handler)
    },
    removeEventListener(type, handler) {
      const index = listeners.indexOf(handler)
      if (index !== -1) listeners.splice(index, 1)
    },
  }

  const module = { exports: {} }
  const sandbox = {
    console,
    document,
    module,
    exports: module.exports,
    require(name) {
      if (name === 'vue') {
        return {
          onMounted() {},
          onBeforeUnmount() {},
          getCurrentInstance: () => null,
        }
      }
      throw Error(`Unexpected import: ${name}`)
    },
  }
  const context = vm.createContext(sandbox)
  vm.runInContext(`(function(require,module,exports){${code}\n})`, context, { filename: SOURCE })(
    sandbox.require,
    module,
    module.exports,
  )

  const dispatch = (event) => {
    const payload = {
      key: 'Escape',
      shiftKey: false,
      ctrlKey: false,
      altKey: false,
      metaKey: false,
      preventDefault() { payload.defaultPrevented = true },
      stopPropagation() { payload.propagationStopped = true },
      defaultPrevented: false,
      propagationStopped: false,
      ...event,
    }
    payload.target = event?.target ?? { tagName: 'DIV', closest: () => null, isContentEditable: false }
    for (const handler of [...listeners]) handler(payload)
    return payload
  }

  return { useHotkeys: module.exports.useHotkeys, dispatch, listeners }
}

test('the group with the higher priority handles the key first', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  useHotkeys([{ key: 'Escape', handler: () => calls.push('low') }], { priority: 100 })
  useHotkeys([{ key: 'Escape', handler: () => calls.push('high') }], { priority: 150 })
  const event = dispatch()
  assert.deepEqual(calls, ['high'])
  assert.equal(event.defaultPrevented, true)
  assert.equal(event.propagationStopped, true)
})

test('a disabled group is skipped so the next group can handle the key', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  useHotkeys([{ key: 'Escape', handler: () => calls.push('disabled') }], { priority: 150, enabled: () => false })
  useHotkeys([{ key: 'Escape', handler: () => calls.push('fallback') }], { priority: 100 })
  dispatch()
  assert.deepEqual(calls, ['fallback'])
})

test('the per-hotkey when guard skips a disabled shortcut inside an enabled group', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  let allowed = false
  useHotkeys([
    { key: 'Escape', handler: () => calls.push('guarded'), when: () => allowed },
    { key: 'Escape', handler: () => calls.push('always') },
  ], { priority: 150 })
  dispatch()
  assert.deepEqual(calls, ['always'])
  allowed = true
  dispatch()
  assert.deepEqual(calls, ['always', 'guarded'])
})

test('modifier combinations only match their exact combination', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  useHotkeys([{ key: 'k', handler: () => calls.push('plain') }], { priority: 150 })
  useHotkeys([{ key: 'k', shift: true, handler: () => calls.push('shift') }], { priority: 140 })
  dispatch({ key: 'k' })
  assert.deepEqual(calls, ['plain'])
  dispatch({ key: 'k', shiftKey: true })
  assert.deepEqual(calls, ['plain', 'shift'])
})

test('typing in an input only lets Escape through', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  useHotkeys([{ key: 'k', handler: () => calls.push('letter') }], { priority: 150 })
  useHotkeys([{ key: 'Escape', handler: () => calls.push('escape') }], { priority: 140 })
  const input = { tagName: 'INPUT', closest: () => null, isContentEditable: false }
  dispatch({ key: 'k', target: input })
  assert.deepEqual(calls, [])
  dispatch({ key: 'Escape', target: input })
  assert.deepEqual(calls, ['escape'])
})

test('Escape inside an Element Plus overlay is left to Element Plus', () => {
  const { useHotkeys, dispatch } = loadHotkeys()
  const calls = []
  useHotkeys([{ key: 'Escape', handler: () => calls.push('escape') }], { priority: 150 })
  const overlay = { tagName: 'DIV', isContentEditable: false, closest: selector => (selector.includes('.el-overlay') ? overlay : null) }
  dispatch({ key: 'Escape', target: overlay })
  assert.deepEqual(calls, [])
})

test('disposing the last group detaches the global listener', () => {
  const { useHotkeys, dispatch, listeners } = loadHotkeys()
  const calls = []
  const group = useHotkeys([{ key: 'Escape', handler: () => calls.push('escape') }], { priority: 150 })
  assert.equal(listeners.length, 1)
  group.dispose()
  assert.equal(listeners.length, 0)
  dispatch()
  assert.deepEqual(calls, [])
})
