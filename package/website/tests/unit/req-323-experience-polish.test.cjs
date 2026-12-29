const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, reactive, computed, watch } = require('vue')

const srcRoot = path.resolve(__dirname, '../../src')

function loadTranspiledTs(filePath, extraContext = {}) {
  const source = fs
    .readFileSync(filePath, 'utf8')
    .replace(/^import .*$/gm, '')
  const context = {
    exports: {},
    FormData: class FormData {
      append() {}
    },
    console: { warn() {}, error() {}, log() {} },
    Date,
    Promise,
    Set,
    Map,
    ...extraContext,
  }
  vm.createContext(context)
  const transpiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  vm.runInContext(transpiled, context)
  return context.exports
}

test('AC-01: searchService.warmupSearch throttles within cooldown, re-warms after idle unload, and retries on error', async () => {
  const postCalls = []
  let shouldFail = false
  let now = 1_000_000

  const mod = loadTranspiledTs(path.join(srcRoot, 'api/search.ts'), {
    request: {
      post: async (url, body) => {
        postCalls.push([url, body])
        if (shouldFail) throw new Error('sidecar starting')
        return { data: [] }
      },
      get: async () => ({ data: [] }),
    },
  })

  const searchService = mod.default
  mod.resetSearchWarmupState(() => now)

  // 1. Initial warmup fires one request; concurrent + immediate repeat within 4 min are deduplicated/skipped
  await Promise.all([searchService.warmupSearch(), searchService.warmupSearch()])
  assert.equal(postCalls.length, 1)
  assert.deepEqual(JSON.parse(JSON.stringify(postCalls[0])), ['/api/search/text', { text: 'warmup', limit: 1 }])

  now += 60_000
  await searchService.warmupSearch()
  assert.equal(postCalls.length, 1, 'must not re-warm inside 4-minute cooldown')

  // 2. After 5 minutes idle (backend ModelManager unloaded clip_text), warmup fires again
  now += 240_000
  await searchService.warmupSearch()
  assert.equal(postCalls.length, 2, 'must re-warm after cooldown expires')

  // 3. A real semantic search refreshes warm timestamp; metadata search does not
  now += 200_000
  await searchService.searchByText({ text: '金色日落', limit: 20 })
  assert.equal(postCalls.length, 3)

  now += 100_000 // 300s after warmup #2, but only 100s after real semantic search
  await searchService.warmupSearch()
  assert.equal(postCalls.length, 3, 'recent semantic search keeps model warm')

  // 4. Failure resets state so next focus retries immediately
  mod.resetSearchWarmupState(() => now)
  shouldFail = true
  await searchService.warmupSearch()
  assert.equal(postCalls.length, 4)

  shouldFail = false
  await searchService.warmupSearch()
  assert.equal(postCalls.length, 5, 'failed warmup must allow immediate retry on next focus')

  // 5. All three search entries wire into searchService.warmupSearch()
  for (const rel of [
    'layouts/Sidebar.vue',
    'components/CommandSpotlight.vue',
    'views/search/MobileSearch.vue',
  ]) {
    const content = fs.readFileSync(path.join(srcRoot, rel), 'utf8')
    assert.match(content, /searchService\.warmupSearch(?:\?\.)?\(\)/, `${rel} must invoke searchService.warmupSearch()`)
  }
})

test('AC-02 & AC-03: MemoryDetail edits dates by day without UTC toISOString drift and toggles photo sync on date change', async () => {
  const pickerMod = loadTranspiledTs(path.join(srcRoot, 'utils/pickerDate.ts'), {
    document: { querySelectorAll: () => [] },
    getComputedStyle: () => ({ zIndex: '0' }),
  })

  const detailSource = fs.readFileSync(path.join(srcRoot, 'views/memory/MemoryDetail.vue'), 'utf8')
  assert.doesNotMatch(detailSource, /toISOString\(\)/, 'MemoryDetail must not convert local dates via UTC toISOString()')
  assert.doesNotMatch(detailSource, /type="datetime"/, 'MemoryDetail edit form must use day granularity instead of datetime')
  assert.match(detailSource, /type="date"/)
  assert.match(detailSource, /value-format="YYYY-MM-DD"/)

  const script = detailSource
    .split('<script setup lang="ts">')[1]
    .split('</script>')[0]
    .replace(/^import .*$/gm, '')

  const updateCalls = []
  const warnings = []
  const context = {
    ref,
    reactive,
    computed,
    nextTick: async () => {},
    onMounted() {},
    onUnmounted() {},
    useRoute: () => ({ params: { id: 'mem-1' } }),
    useRouter: () => ({ push() {}, replace() {}, back() {}, resolve: () => ({ name: 'MemoryList' }) }),
    useAppBack: () => () => {},
    ElMessage: { success() {}, error() {}, warning: msg => warnings.push(msg) },
    ElMessageBox: { confirm: async () => {} },
    memoryApi: {
      detail: async () => null,
      update: async (id, payload) => {
        updateCalls.push([id, payload])
        return {
          ...context.harness.memory.value,
          title: payload.title ?? context.harness.memory.value.title,
          start_time: payload.start_time ?? context.harness.memory.value.start_time,
          end_time: payload.end_time ?? context.harness.memory.value.end_time,
        }
      },
    },
    thumbnailUrl: id => `/thumb/${id}`,
    formatPickerDate: pickerMod.formatPickerDate,
    parsePickerDate: pickerMod.parsePickerDate,
    toServerUrl: u => u,
    window: {
      history: { state: {} },
      matchMedia: () => ({ matches: false }),
    },
    document: { activeElement: null, getElementById: () => null },
    HTMLElement: class HTMLElement {},
    setTimeout: () => 1,
    clearTimeout() {},
  }
  vm.createContext(context)
  vm.runInContext(
    ts.transpileModule(
      script +
        `\nglobalThis.harness = { memory, form, openEdit, saveEdit, handleStartDateChange, handleEndDateChange, handleSyncToggle };`,
      { compilerOptions: { target: ts.ScriptTarget.ES2022 } },
    ).outputText,
    context,
  )

  const { memory, form, openEdit, saveEdit, handleEndDateChange, handleSyncToggle } = context.harness
  memory.value = {
    id: 'mem-1',
    status: 'confirmed',
    origin: 'auto',
    title: '五一杭州行',
    title_source: 'system',
    story: '西湖漫步',
    story_source: 'user',
    story_generation_status: 'idle',
    story_generation_started_at: null,
    story_generation_error: null,
    cover_photo_id: 'photo-1',
    // Early-morning timestamp (02:30 local) that previously drifted to 2026-04-30T18:30:00Z via toISOString()!
    start_time: '2026-05-01T02:30:00',
    end_time: '2026-05-03T06:15:00',
    time_source: 'inferred',
    confidence_level: 'strong',
    photo_count: 2,
    places: [{ id: 1, name: '杭州', level: 'city', confirmed: true }],
    people: [],
    evidence: [],
    photos: [],
    created_at: '2026-05-04T00:00:00',
    updated_at: '2026-05-04T00:00:00',
    confirmed_at: '2026-05-04T00:00:00',
    ignored_at: null,
    version: 1,
  }

  // 1. Opening edit populates exact local calendar days without timezone shift, sync unchecked
  openEdit()
  assert.equal(form.start_date, '2026-05-01')
  assert.equal(form.end_date, '2026-05-03')
  assert.equal(form.sync_photos_by_time, false)

  // 2. Saving title-only edit sends zero start_time/end_time mutation -> timestamps cannot drift
  form.title = '五一西湖三日游'
  await saveEdit()
  assert.equal(updateCalls.length, 1)
  assert.equal(updateCalls[0][1].title, '五一西湖三日游')
  assert.equal('start_time' in updateCalls[0][1], false)
  assert.equal('end_time' in updateCalls[0][1], false)
  assert.equal('sync_photos_by_time' in updateCalls[0][1], false)

  // 3. Changing end date auto-enables sync_photos_by_time and submits local naive day bounds
  openEdit()
  handleEndDateChange('2026-05-04')
  assert.equal(form.sync_photos_by_time, true)
  await saveEdit()
  assert.equal(updateCalls.length, 2)
  assert.equal(updateCalls[1][1].start_time, '2026-05-01T00:00:00')
  assert.equal(updateCalls[1][1].end_time, '2026-05-04T23:59:59')
  assert.equal(updateCalls[1][1].sync_photos_by_time, true)

  // 4. User manually unchecking sync_photos_by_time is respected even if date changes further
  openEdit()
  handleEndDateChange('2026-05-05')
  form.sync_photos_by_time = false
  handleSyncToggle()
  handleEndDateChange('2026-05-06')
  assert.equal(form.sync_photos_by_time, false)
  await saveEdit()
  assert.equal(updateCalls.length, 3)
  assert.equal(updateCalls[2][1].end_time, '2026-05-06T23:59:59')
  assert.equal('sync_photos_by_time' in updateCalls[2][1], false)
})

test('AC-04: PeopleList group album filter supports include intersection, exclude removal, mutual exclusion, and reset', () => {
  const peopleSource = fs.readFileSync(path.join(srcRoot, 'views/album/people/PeopleList.vue'), 'utf8')
  const script = peopleSource
    .split('<script setup lang="ts">')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from\s+['"][^'"]+['"]\s*;?$/gm, '')
    .replace(/^import\s+['"][^'"]+['"]\s*;?$/gm, '')
    .replace(/defineOptions\([^)]*\)/g, '')

  const storage = new Map([['people_view_mode', 'group']])
  const context = {
    ref,
    computed,
    watch,
    nextTick: async () => {},
    onMounted() {},
    onActivated() {},
    onBeforeUnmount() {},
    onBeforeRouteLeave() {},
    useRoute: () => ({ query: { view: 'group' } }),
    useRouter: () => ({ push() {} }),
    faceApi: { listGroupAlbums: async () => [], listIdentities: async () => [] },
    mergeIdentityPatch: (a, b) => ({ ...a, ...b }),
    peekCachedIdentity: () => null,
    peekCachedIdentitiesList: () => null,
    peekCachedGroupAlbums: () => null,
    privacyApi: { movePerson: async () => ({ data: 0 }) },
    usePrivacyStore: () => ({ invalidatePhotos() {} }),
    useDataRevisionStore: () => ({ revisions: { faces: 1, photos: 1 }, sseConnected: true }),
    thumbnailUrl: id => `/thumb/${id}`,
    ElMessage: { success() {}, error() {}, info() {} },
    ElMessageBox: { confirm: async () => {}, prompt: async () => ({ value: 'x' }) },
    localStorage: {
      getItem: k => storage.get(k) ?? null,
      setItem: (k, v) => storage.set(k, v),
    },
    document: { querySelector: () => null },
    window: { innerWidth: 1280, innerHeight: 800 },
    console: { error() {} },
    Set,
    Map,
  }
  vm.createContext(context)
  vm.runInContext(
    ts.transpileModule(
      script +
        `\nglobalThis.people = {
          viewMode, groupAlbums, groupLoaded, groupPeopleOptions,
          groupIncludeIds, groupExcludeIds, hasGroupFilter,
          toggleGroupInclude, toggleGroupExclude, clearGroupFilter,
          filteredGroupAlbums, peopleHeaderCountText
        };`,
      { compilerOptions: { target: ts.ScriptTarget.ES2022 } },
    ).outputText,
    context,
  )

  const p = context.people
  p.viewMode.value = 'group'
  p.groupLoaded.value = true
  p.groupAlbums.value = [
    {
      identities: [
        { identity_id: 'p-a', identity_name: '爸爸' },
        { identity_id: 'p-b', identity_name: '妈妈' },
      ],
      photo_count: 12,
      cover: { id: 'c1', owner_id: 'u1' },
    },
    {
      identities: [
        { identity_id: 'p-a', identity_name: '爸爸' },
        { identity_id: 'p-c', identity_name: '女儿' },
      ],
      photo_count: 8,
      cover: { id: 'c2', owner_id: 'u1' },
    },
    {
      identities: [
        { identity_id: 'p-a', identity_name: '爸爸' },
        { identity_id: 'p-b', identity_name: '妈妈' },
        { identity_id: 'p-c', identity_name: '女儿' },
      ],
      photo_count: 20,
      cover: { id: 'c3', owner_id: 'u1' },
    },
    {
      identities: [
        { identity_id: 'p-b', identity_name: '妈妈' },
        { identity_id: 'p-d', identity_name: '外婆' },
      ],
      photo_count: 5,
      cover: { id: 'c4', owner_id: 'u1' },
    },
  ]

  assert.equal(p.groupPeopleOptions.value.length, 4)
  assert.equal(p.peopleHeaderCountText.value, '共 4 组')

  // Include intersection: 爸爸 AND 妈妈 -> [爸爸+妈妈, 爸爸+妈妈+女儿]
  p.toggleGroupInclude('p-a')
  p.toggleGroupInclude('p-b')
  assert.equal(p.hasGroupFilter.value, true)
  assert.deepEqual(
    Array.from(p.filteredGroupAlbums.value.map(a => a.cover.id)),
    ['c1', 'c3'],
  )
  assert.equal(p.peopleHeaderCountText.value, '筛选 2 / 4 组')

  // Exclude 女儿 -> narrows to [爸爸+妈妈] only
  p.toggleGroupExclude('p-c')
  assert.deepEqual(
    Array.from(p.filteredGroupAlbums.value.map(a => a.cover.id)),
    ['c1'],
  )
  assert.equal(p.peopleHeaderCountText.value, '筛选 1 / 4 组')

  // Mutual exclusion: marking 爸爸 as excluded removes 爸爸 from included
  p.toggleGroupExclude('p-a')
  assert.equal(p.groupIncludeIds.value.includes('p-a'), false)
  assert.equal(p.groupExcludeIds.value.includes('p-a'), true)
  // Now included = [妈妈], excluded = [女儿, 爸爸] -> only [妈妈+外婆] ('c4') matches!
  assert.deepEqual(
    Array.from(p.filteredGroupAlbums.value.map(a => a.cover.id)),
    ['c4'],
  )

  // Reset restores full list
  p.clearGroupFilter()
  assert.equal(p.hasGroupFilter.value, false)
  assert.equal(p.filteredGroupAlbums.value.length, 4)
  assert.equal(p.peopleHeaderCountText.value, '共 4 组')

  // Regression guard: filter panel fits 100% of AdaptiveMenu container without horizontal overflow, and renders PersonAvatar for unnamed faces
  assert.match(peopleSource, /:global\(\.ts-desktop-menu:has\(\.group-filter-panel\)\)/)
  assert.match(peopleSource, /\.group-filter-panel\s*\{[\s\S]*?width:\s*100%;/)
  assert.match(peopleSource, /<PersonAvatar :person="person\.avatarPerson"/)
})

test('AC-05: PeopleList toolbar/merge bar and MemoryList merge bar are sticky across desktop and mobile viewports', () => {
  const peopleSource = fs.readFileSync(path.join(srcRoot, 'views/album/people/PeopleList.vue'), 'utf8')
  const styleBlock = peopleSource.split('<style scoped>')[1]
  // Top-level .people-toolbar (before @media (max-width: 767px)) must carry position: sticky; top: 0
  const beforeMobileMedia = styleBlock.split('@media (max-width: 767px)')[0]
  assert.match(beforeMobileMedia, /\.people-toolbar\s*\{[\s\S]*?position:\s*sticky;[\s\S]*?top:\s*0;/)

  const memoryListSource = fs.readFileSync(path.join(srcRoot, 'views/memory/MemoryList.vue'), 'utf8')
  assert.match(memoryListSource, /data-testid="memory-merge-bar"/)
  assert.match(memoryListSource, /\.memory-review-sticky\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;/)
  assert.match(memoryListSource, /\.memory-selection--sticky\s*\{[^}]*position:\s*sticky;/)
})
