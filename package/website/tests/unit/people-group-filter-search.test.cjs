const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed, watch } = require('vue')

const srcRoot = path.resolve(__dirname, '../../src')

function loadPeopleList(overrides = {}) {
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
    ...overrides,
  }
  vm.createContext(context)
  vm.runInContext(
    ts.transpileModule(
      script +
        `
globalThis.people = {
  viewMode, groupAlbums, groupLoaded, groupPeopleOptions,
  visibleGroupPeopleOptions, groupPersonQuery,
  groupIncludeIds, groupExcludeIds, hasGroupFilter,
  toggleGroupInclude, toggleGroupExclude, clearGroupFilter,
  filteredGroupAlbums, peopleHeaderCountText,
  fetchGroupAlbums,
};
`,
      { compilerOptions: { target: ts.ScriptTarget.ES2022 } },
    ).outputText,
    context,
  )
  return context.people
}

const albums = [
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
]

test('PeopleList 合影筛选面板支持按姓名搜索人物候选', () => {
  const p = loadPeopleList()
  p.viewMode.value = 'group'
  p.groupLoaded.value = true
  p.groupAlbums.value = albums

  // 空关键字返回全部候选
  assert.equal(p.visibleGroupPeopleOptions.value.length, 3)
  p.groupPersonQuery.value = '   '
  assert.equal(p.visibleGroupPeopleOptions.value.length, 3)

  // 关键字按姓名包含匹配（忽略大小写与首尾空白）
  p.groupPersonQuery.value = '  妈妈 '
  assert.deepEqual(Array.from(p.visibleGroupPeopleOptions.value.map(i => i.id)), ['p-b'])
  p.groupPersonQuery.value = '爸'
  assert.deepEqual(Array.from(p.visibleGroupPeopleOptions.value.map(i => i.id)), ['p-a'])

  // 无匹配时为空列表，而不是回退为全部
  p.groupPersonQuery.value = '不存在'
  assert.equal(p.visibleGroupPeopleOptions.value.length, 0)

  // 清空筛选同时清掉关键字
  p.clearGroupFilter()
  assert.equal(p.groupPersonQuery.value, '')
  assert.equal(p.visibleGroupPeopleOptions.value.length, 3)
})

test('PeopleList 合影人物候选按已命名优先、合影数降序、姓名排序排列', () => {
  const p = loadPeopleList()
  p.viewMode.value = 'group'
  p.groupLoaded.value = true
  p.groupAlbums.value = [
    {
      identities: [{ identity_id: 'p-x', identity_name: '   ' }],
      photo_count: 3,
      cover: { id: 'c1', owner_id: 'u1' },
    },
    {
      identities: [{ identity_id: 'p-y', identity_name: null }],
      photo_count: 5,
      cover: { id: 'c2', owner_id: 'u1' },
    },
    {
      identities: [{ identity_id: 'p-z', identity_name: '安安' }],
      photo_count: 1,
      cover: { id: 'c3', owner_id: 'u1' },
    },
    {
      identities: [
        { identity_id: 'p-z', identity_name: '安安' },
        { identity_id: 'p-y', identity_name: null },
      ],
      photo_count: 2,
      cover: { id: 'c4', owner_id: 'u1' },
    },
  ]

  const options = Array.from(p.groupPeopleOptions.value)
  // 已命名的「安安」排在未命名候选之前
  assert.equal(options[0].id, 'p-z')
  // 未命名候选按合影数降序（p-y 出现在 2 组，p-x 出现在 1 组）
  assert.deepEqual(options.map(o => o.id), ['p-z', 'p-y', 'p-x'])
  // 未命名展示为「未命名」，空白姓名同样归一为未命名
  assert.equal(options[1].name, '未命名')
  assert.equal(options[2].name, '未命名')
  // 合影计数按出现的组合相册数量累加
  assert.equal(options[0].groupCount, 2)
  assert.equal(options[1].groupCount, 2)
  assert.equal(options[2].groupCount, 1)
})

test('PeopleList 重新拉取合影列表后清理已失效的筛选人物', async () => {
  const p = loadPeopleList({
    faceApi: {
      listGroupAlbums: async () => [
        {
          identities: [{ identity_id: 'p-a', identity_name: '爸爸' }],
          photo_count: 3,
          cover: { id: 'c1', owner_id: 'u1' },
        },
      ],
      listIdentities: async () => [],
    },
  })
  p.viewMode.value = 'group'
  p.groupLoaded.value = true
  p.groupAlbums.value = albums
  p.toggleGroupInclude('p-a')
  p.toggleGroupInclude('p-b')
  p.toggleGroupExclude('p-c')
  assert.deepEqual(Array.from(p.groupIncludeIds.value), ['p-a', 'p-b'])
  assert.deepEqual(Array.from(p.groupExcludeIds.value), ['p-c'])

  await p.fetchGroupAlbums({ silent: true })

  // p-b / p-c 已不在最新合影成员中，必须被剔除，避免筛选永远为空
  assert.deepEqual(Array.from(p.groupIncludeIds.value), ['p-a'])
  assert.deepEqual(Array.from(p.groupExcludeIds.value), [])
  assert.equal(p.hasGroupFilter.value, true)
  assert.equal(p.filteredGroupAlbums.value.length, 1)
})
