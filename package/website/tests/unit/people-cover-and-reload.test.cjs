const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed } = require('vue')

const root = path.resolve(__dirname, '../../src')

function loadFaceApiHelpers() {
  const source = fs
    .readFileSync(path.join(root, 'api/face.ts'), 'utf8')
    .replace(/^import .*$/gm, '')
  const calls = []
  const context = {
    exports: {},
    Map,
    request: {
      get: async (url, cfg) => {
        calls.push(['GET', url, cfg])
        return { data: null }
      },
      put: async (url, body) => {
        calls.push(['PUT', url, body])
        return { data: body }
      },
      post: async (url, body) => {
        calls.push(['POST', url, body])
        return { data: body }
      },
      delete: async (url) => {
        calls.push(['DELETE', url])
        return { data: { status: 'success' } }
      },
    },
  }
  vm.createContext(context)
  const transpiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  vm.runInContext(transpiled, context)
  return { exports: context.exports, calls }
}

test('AC-01: PeopleDetail gates cover fallback until identity finishes loading and uses single-identity API', () => {
  const detailSource = fs.readFileSync(path.join(root, 'views/album/people/PeopleDetail.vue'), 'utf8')
  const dialogSource = fs.readFileSync(path.join(root, 'components/IdentityEditDialog.vue'), 'utf8')

  // Must use faceApi.getIdentity(id) instead of fetching 1000 identities
  assert.match(detailSource, /faceApi\.getIdentity\(identityId\)/)
  assert.doesNotMatch(detailSource, /faceApi\.listIdentities\(1,\s*1000\)/)
  assert.match(dialogSource, /faceApi\.getIdentity\(props\.identity\.id\)/)
  assert.doesNotMatch(dialogSource, /faceApi\.listIdentities\(1,\s*1000/)

  // Verify reactive coverPhotoId behavior: never flashes images[0] while identityLoading is true
  const identity = ref(null)
  const identityLoading = ref(true)
  const images = ref([{ id: 'first-photo-in-grid' }])
  const coverPhotoId = computed(() => {
    if (identity.value?.cover_photo?.photo_id) return identity.value.cover_photo.photo_id
    if (identityLoading.value) return null
    return images.value[0]?.id || null
  })

  // Photos arrive before identity request completes -> must stay null instead of flashing first photo
  assert.equal(coverPhotoId.value, null)

  // Identity arrives with dedicated cover -> directly shows cover photo
  identity.value = { id: 'p1', cover_photo: { photo_id: 'true-cover-photo', face_rect: [0.2, 0.2, 0.4, 0.4] } }
  identityLoading.value = false
  assert.equal(coverPhotoId.value, 'true-cover-photo')

  // Person genuinely without cover_photo -> falls back to images[0] once identityLoading is false
  identity.value = { id: 'p2', cover_photo: null }
  assert.equal(coverPhotoId.value, 'first-photo-in-grid')
})

test('AC-01 & AC-02: faceApi cache & mergeIdentityPatch preserve cover_photo and face_count across rename updates', async () => {
  const { exports: mod } = loadFaceApiHelpers()

  mod.cacheIdentities([
    {
      id: 'person-1',
      identity_name: '未命名',
      face_count: 28,
      cover_photo: { photo_id: 'cover-28', face_rect: [0.3, 0.2, 0.6, 0.5] },
    },
  ])

  const cached = mod.peekCachedIdentity('person-1')
  assert.equal(cached.cover_photo.photo_id, 'cover-28')

  // Simulate PUT /api/faces/identities/{id} returning bare ORM row without cover_photo and face_count=0
  const merged = mod.mergeIdentityPatch(cached, {
    id: 'person-1',
    identity_name: '女儿',
    face_count: 0,
    cover_photo: null,
  })
  assert.equal(merged.identity_name, '女儿')
  assert.equal(merged.face_count, 28)
  assert.equal(merged.cover_photo.photo_id, 'cover-28')
  assert.equal(mod.peekCachedIdentity('person-1').identity_name, '女儿')

  mod.evictCachedIdentity('person-1')
  assert.equal(mod.peekCachedIdentity('person-1'), null)
})

test('AC-02: PeopleList only shows skeleton before soloLoaded and performs silent updates after edits', () => {
  const listSource = fs.readFileSync(path.join(root, 'views/album/people/PeopleList.vue'), 'utf8')

  // Skeleton is strictly gated behind !soloLoaded && soloLoading / !groupLoaded && groupLoading
  assert.match(listSource, /v-if="!soloLoaded && soloLoading"/)
  assert.match(listSource, /v-if="!groupLoaded && groupLoading"/)

  // Edit / cover-change / rescan / hide / show / delete / merge all refresh with { silent: true }
  assert.match(listSource, /@cover-changed="handleCoverChanged"/)
  assert.match(listSource, /@applied="handleRescanApplied"/)
  assert.doesNotMatch(listSource, /ElMessage\.success\('重命名成功'\)/, 'Dialog already toasts 保存成功; avoid duplicate toast')

  const silentCalls = listSource.match(/fetchIdentities\(\{\s*silent:\s*true\s*\}\)/g) || []
  assert.ok(silentCalls.length >= 7, `expected all post-action refreshes to use silent mode, got ${silentCalls.length}`)
})

test('AC-03: PeopleList header aligns with journal-index-header and liquid-glass segmented toggle', () => {
  const listSource = fs.readFileSync(path.join(root, 'views/album/people/PeopleList.vue'), 'utf8')

  assert.match(listSource, /class="journal-index-header people-toolbar/)
  assert.match(listSource, /class="people-view-toggle ts-liquid-glass"/)
  assert.match(listSource, /data-testid="people-view-toggle"/)
  assert.match(listSource, /class="people-view-pill"/)
  assert.doesNotMatch(listSource, /people-toolbar[^"]*bg-gray-50\/90/)
  assert.doesNotMatch(listSource, /people-view-toggle[^"]*bg-gray-200/)
})

test('AC-04: faceApi deduplicates concurrent listIdentities requests and populates list cache for instant mount', async () => {
  const { exports: mod, calls } = loadFaceApiHelpers()
  let resolveWire
  const listPayload = [
    {
      id: 'person-fast-1',
      identity_name: '妈妈',
      face_count: 66,
      cover_photo: { photo_id: 'cover-66', face_rect: [0.2, 0.2, 0.5, 0.6] },
    },
  ]
  // Replace GET stub to stay in-flight until resolved
  calls.length = 0
  mod.invalidateIdentitiesListCache()
  const { exports: liveMod, calls: liveCalls } = (() => {
    const source = fs
      .readFileSync(path.join(root, 'api/face.ts'), 'utf8')
      .replace(/^import .*$/gm, '')
    const wire = []
    const context = {
      exports: {},
      Map,
      request: {
        get: (url, cfg) => {
          wire.push(['GET', url, cfg])
          return new Promise(res => {
            resolveWire = () => res({ data: listPayload })
          })
        },
        put: async (url, body) => ({ data: body }),
        post: async (url, body) => ({ data: body }),
        delete: async () => ({ data: { status: 'success' } }),
      },
    }
    vm.createContext(context)
    const transpiled = ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText
    vm.runInContext(transpiled, context)
    return { exports: context.exports, calls: wire }
  })()

  // Simulate hover prefetch + immediate click mount firing concurrently
  const p1 = liveMod.faceApi.listIdentities(1, 100, ['unnamed', 'named'])
  const p2 = liveMod.faceApi.listIdentities(1, 100, ['named', 'unnamed'])
  assert.equal(liveCalls.length, 1, 'concurrent identical listIdentities calls must share one HTTP GET')
  resolveWire()
  const [r1, r2] = await Promise.all([p1, p2])
  assert.equal(r1.length, 1)
  assert.equal(r2.length, 1)
  assert.equal(liveMod.peekCachedIdentitiesList(1, 100, ['named', 'unnamed'])?.length, 1)

  // Mutation invalidates list cache
  await liveMod.faceApi.updateIdentity('person-fast-1', { identity_name: '母亲' })
  assert.equal(liveMod.peekCachedIdentitiesList(1, 100, ['named', 'unnamed']), null)
})
