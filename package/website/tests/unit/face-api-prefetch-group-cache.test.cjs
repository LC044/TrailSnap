const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const root = path.resolve(__dirname, '../../src')

/**
 * Load the real ``api/face.ts`` module in a sandbox with a stubbed request
 * layer and a controllable ``localStorage``.
 *
 * The module keeps module-level caches (identity cache, identities list
 * cache, group album cache), so each scenario needs a fresh instance.
 */
function loadFaceApi({ storage = {}, responses = {} } = {}) {
  const source = fs
    .readFileSync(path.join(root, 'api/face.ts'), 'utf8')
    .replace(/^import .*$/gm, '')
  const calls = []
  const store = new Map(Object.entries(storage))
  const localStorage = {
    getItem: key => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: key => store.delete(key),
  }
  const request = {
    get: async (url, cfg) => {
      calls.push(['GET', url, cfg])
      const responder = responses[url]
      if (typeof responder === 'function') return responder(calls)
      return { data: responder === undefined ? null : responder }
    },
    put: async (url, body) => {
      calls.push(['PUT', url, body])
      return { data: body }
    },
    post: async (url, body) => {
      calls.push(['POST', url, body])
      return { data: body }
    },
    delete: async url => {
      calls.push(['DELETE', url])
      return { data: { status: 'success' } }
    },
  }
  const context = {
    exports: {},
    Map,
    JSON,
    Promise,
    console,
    request,
    localStorage,
  }
  vm.createContext(context)
  const transpiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  vm.runInContext(transpiled, context)
  return { exports: context.exports, calls, localStorage }
}

function getCalls(calls, url) {
  return calls.filter(call => call[1] === url)
}

// Values crossing the vm realm boundary keep the sandbox prototype, so
// compare their serialized shape instead of deep-equality on prototypes.
function sameJson(actual, expected) {
  assert.equal(JSON.stringify(actual), JSON.stringify(expected))
}

test('faceApi.prefetchPeopleDefaultView prefetches the solo list with default filters', async () => {
  const { exports: mod, calls } = loadFaceApi({
    responses: { '/api/faces/identities': [] },
  })

  await mod.faceApi.prefetchPeopleDefaultView()

  const requests = getCalls(calls, '/api/faces/identities')
  assert.equal(requests.length, 1)
  const params = requests[0][2].params
  assert.equal(params.skip, 0)
  assert.equal(params.limit, 100)
  sameJson(params.types, ['named', 'unnamed'])
  assert.equal(getCalls(calls, '/api/faces/group-albums').length, 0)
})

test('faceApi.prefetchPeopleDefaultView honours the persisted group view mode', async () => {
  const { exports: mod, calls } = loadFaceApi({
    storage: { people_view_mode: 'group' },
    responses: { '/api/faces/group-albums': [] },
  })

  await mod.faceApi.prefetchPeopleDefaultView()

  assert.equal(getCalls(calls, '/api/faces/group-albums').length, 1)
  assert.equal(getCalls(calls, '/api/faces/identities').length, 0)
})

test('faceApi.prefetchPeopleDefaultView ignores an unknown persisted view mode', async () => {
  const { exports: mod, calls } = loadFaceApi({
    storage: { people_view_mode: 'archive' },
    responses: { '/api/faces/identities': [] },
  })

  await mod.faceApi.prefetchPeopleDefaultView()

  assert.equal(getCalls(calls, '/api/faces/identities').length, 1)
  assert.equal(getCalls(calls, '/api/faces/group-albums').length, 0)
})

test('faceApi.prefetchPeopleDefaultView applies the persisted filter list', async () => {
  const { exports: mod, calls } = loadFaceApi({
    storage: { people_filter: JSON.stringify(['named']) },
    responses: { '/api/faces/identities': [] },
  })

  await mod.faceApi.prefetchPeopleDefaultView()

  const requests = getCalls(calls, '/api/faces/identities')
  assert.equal(requests.length, 1)
  sameJson(requests[0][2].params.types, ['named'])
})

test('faceApi.prefetchPeopleDefaultView falls back to defaults on malformed or non-array filters', async () => {
  const malformed = loadFaceApi({
    storage: { people_filter: 'not-json' },
    responses: { '/api/faces/identities': [] },
  })
  await malformed.exports.faceApi.prefetchPeopleDefaultView()
  const malformedRequests = getCalls(malformed.calls, '/api/faces/identities')
  assert.equal(malformedRequests.length, 1)
  sameJson(malformedRequests[0][2].params.types, ['named', 'unnamed'])

  const nonArray = loadFaceApi({
    storage: { people_filter: JSON.stringify({ named: true }) },
    responses: { '/api/faces/identities': [] },
  })
  await nonArray.exports.faceApi.prefetchPeopleDefaultView()
  const nonArrayRequests = getCalls(nonArray.calls, '/api/faces/identities')
  assert.equal(nonArrayRequests.length, 1)
  sameJson(nonArrayRequests[0][2].params.types, ['named', 'unnamed'])
})

test('faceApi.listGroupAlbums deduplicates concurrent requests and caches the result', async () => {
  let resolveWire
  const albums = [{ identities: [{ identity_id: 'p-a', identity_name: '爸爸' }], photo_count: 2 }]
  const { exports: mod, calls } = loadFaceApi({
    responses: {
      '/api/faces/group-albums': () =>
        new Promise(res => {
          resolveWire = () => res({ data: albums })
        }),
    },
  })

  const first = mod.faceApi.listGroupAlbums()
  const second = mod.faceApi.listGroupAlbums()
  assert.equal(getCalls(calls, '/api/faces/group-albums').length, 1, 'concurrent group album requests must share one HTTP GET')

  resolveWire()
  const [r1, r2] = await Promise.all([first, second])
  assert.equal(r1.length, 1)
  assert.equal(r2.length, 1)

  const cached = mod.peekCachedGroupAlbums()
  assert.equal(cached.length, 1)
  assert.equal(cached[0].photo_count, 2)

  // The peek hands out a copy: mutating it must not corrupt the cache.
  cached.push({ identities: [], photo_count: 99 })
  assert.equal(mod.peekCachedGroupAlbums().length, 1)
})

test('faceApi.listGroupAlbums caches a non-array payload as an empty list', async () => {
  const { exports: mod } = loadFaceApi({
    responses: { '/api/faces/group-albums': null },
  })

  const result = await mod.faceApi.listGroupAlbums()
  assert.equal(result.length, 0)
  assert.equal(mod.peekCachedGroupAlbums().length, 0)
})

test('faceApi.invalidateIdentitiesListCache clears the cached group album list', async () => {
  const { exports: mod } = loadFaceApi({
    responses: { '/api/faces/group-albums': [{ identities: [], photo_count: 1 }] },
  })

  await mod.faceApi.listGroupAlbums()
  assert.equal(mod.peekCachedGroupAlbums().length, 1)

  mod.invalidateIdentitiesListCache()
  assert.equal(mod.peekCachedGroupAlbums(), null)
})
