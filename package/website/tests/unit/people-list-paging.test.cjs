const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const compiler = require('vue/compiler-sfc')

const file = path.resolve(__dirname, '../../src/views/album/people/PeopleList.vue')
const { descriptor } = compiler.parse(fs.readFileSync(file, 'utf8'))
const script = descriptor.scriptSetup.content
const between = (from, to) => script.slice(script.indexOf(from), script.indexOf(to, script.indexOf(from)))
const fetchIdentities = between('const fetchIdentities = async', 'const loadMoreObserver')
const loadMore = between('const loadMore = async', 'watch(loadMoreSentinel')

const people = (from, count) => Array.from({ length: count }, (_, i) => ({ id: `p${from + i}` }))

function fixture(pages) {
  const requests = []
  const context = vm.createContext({
    requests,
    PEOPLE_PAGE_SIZE: 100,
    loadedPages: { value: 1 }, hasMore: { value: false }, loadingMore: { value: false },
    soloLoading: { value: false }, soloLoaded: { value: false }, viewMode: { value: 'solo' },
    identities: { value: [] }, filterOptions: { value: ['named', 'unnamed'] },
    loadMoreSentinel: { value: null }, loadMoreObserver: null,
    faceApi: { listIdentities: async (page, limit) => { requests.push([page, limit]); return pages(page, limit) } },
    dedupeIdentities: list => list.filter((p, i) => list.findIndex(q => q.id === p.id) === i),
    currentFacesDomainRevision: () => 1, nextTick: async () => {},
    ElMessage: { error() {} }, console,
  })
  const code = ts.transpileModule(`let soloFetchSeq = 0; let syncedSoloFacesRev = -1;\n${fetchIdentities}\n${loadMore}\nthis.fetchIdentities = fetchIdentities; this.loadMore = loadMore; this.bump = () => soloFetchSeq++`, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText
  vm.runInContext(code, context)
  return context
}

test('first page of 100 people leaves more to load; scrolling fetches the next page', async () => {
  const f = fixture((page, limit) => (page === 1 && limit === 100 ? people(0, 100) : people(100, 37)))
  await f.fetchIdentities()
  assert.equal(f.identities.value.length, 100)
  assert.equal(f.hasMore.value, true)

  await f.loadMore()
  assert.deepEqual(f.requests, [[1, 100], [2, 100]])
  assert.equal(f.identities.value.length, 137)
  assert.equal(f.loadedPages.value, 2)
  assert.equal(f.hasMore.value, false)

  await f.loadMore()
  assert.equal(f.requests.length, 2, 'no request once the last page was short')
})

test('a refresh refetches every page already loaded in one request', async () => {
  const f = fixture((page, limit) => people(0, Math.min(limit, 250)))
  f.loadedPages.value = 3
  await f.fetchIdentities()
  assert.deepEqual(f.requests, [[1, 300]])
  assert.equal(f.identities.value.length, 250)
  assert.equal(f.hasMore.value, false)
})

test('a page that arrives after a newer refresh is dropped', async () => {
  let release
  const f = fixture(page => (page === 2 ? new Promise(r => { release = () => r(people(100, 100)) }) : people(0, 100)))
  await f.fetchIdentities()
  const pending = f.loadMore()
  f.bump()
  release()
  await pending
  assert.equal(f.identities.value.length, 100)
  assert.equal(f.loadedPages.value, 1)
})

test('the list renders a load-more sentinel and shows "+" while more people exist', () => {
  const template = descriptor.template.content
  assert.match(template, /v-if="soloLoaded && hasMore && identities\.length"\s+ref="loadMoreSentinel"/)
  assert.ok(script.includes("${hasMore.value ? '+' : ''} 位"))
})
