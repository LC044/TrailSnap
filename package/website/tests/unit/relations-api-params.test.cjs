const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

/**
 * 加载 src/api/relations.ts，只替换 @/utils/request 依赖（其余 import 均为类型导入）。
 */
function loadRelationsModule(requestStub) {
  const fullPath = path.resolve(__dirname, '../../src/api/relations.ts')
  const source = fs.readFileSync(fullPath, 'utf8')
  const code = ts.transpileModule(source, { compilerOptions }).outputText
  const module = { exports: {} }
  const sandbox = { globalThis, Date, console: { log() {}, info() {}, error() {}, warn() {} }, setTimeout, clearTimeout }
  vm.runInNewContext(`(function(require,module,exports){${code}\n})`, sandbox)(
    name => {
      if (name === '@/utils/request') return requestStub
      throw new Error(`Unexpected import: ${name}`)
    },
    module,
    module.exports,
  )
  return module.exports
}

/**
 * 构造可控的 relations 模块：记录所有 GET 调用，返回固定的邻居/证据/搜索负载。
 */
function createRelations() {
  const getCalls = []
  const requestStub = {
    default: {
      get(url, config) {
        getCalls.push({ url, params: config && config.params })
        if (url === '/api/relations/neighbors') {
          return Promise.resolve({
            data: {
              center: { id: 'c1', type: 'person', label: '张三', subtitle: '3 条关系' },
              nodes: [{ id: 'n1', type: 'place', label: '北京', subtitle: '' }],
              edges: [{ source: 'c1', target: 'n1', memory_count: 2, photo_count: 0 }],
              has_more: true,
              next_cursor: 'cursor-1',
            },
          })
        }
        return Promise.resolve({
          data: { items: [{ id: 'x1', type: 'memory', label: '记忆', subtitle: '' }], has_more: false, next_cursor: null },
        })
      },
    },
  }
  const mod = loadRelationsModule(requestStub)
  return { mod, getCalls }
}

/**
 * REQ-relations 记忆关系图：邻居查询的参数拼装与游标语义。
 */
test('关系邻居：类型数组拼成逗号分隔参数并固定 limit=20', async () => {
  const { mod, getCalls } = createRelations()
  await mod.relationsApi.neighbors('张三', ['person', 'place'])

  assert.equal(getCalls.length, 1)
  assert.equal(getCalls[0].url, '/api/relations/neighbors')
  assert.equal(getCalls[0].params.root, '张三')
  assert.equal(getCalls[0].params.types, 'person,place')
  assert.equal(getCalls[0].params.limit, 20)
})

test('关系邻居：无游标时 cursor 为 undefined，有游标时透传原值', async () => {
  const { mod, getCalls } = createRelations()
  await mod.relationsApi.neighbors('张三', ['person'])
  assert.equal(getCalls[0].params.cursor, undefined, '缺省游标不应传 null')

  await mod.relationsApi.neighbors('张三', ['person'], 'cursor-9')
  assert.equal(getCalls[1].params.cursor, 'cursor-9')
})

test('关系邻居：返回值解包 data 并保留 has_more/next_cursor', async () => {
  const { mod } = createRelations()
  const page = await mod.relationsApi.neighbors('张三', ['person'])
  assert.equal(page.center.id, 'c1')
  assert.equal(page.nodes.length, 1)
  assert.equal(page.edges[0].memory_count, 2)
  assert.equal(page.has_more, true)
  assert.equal(page.next_cursor, 'cursor-1')
})

/**
 * 证据查询：kind=memory 走 common-memories 路径，kind=photo 走 evidence 路径。
 */
test('关系证据：memory 走 common-memories 路径且带 kind=left/right 参数', async () => {
  const { mod, getCalls } = createRelations()
  const res = await mod.relationsApi.evidence('a1', 'b1', 'memory')

  assert.equal(getCalls[0].url, '/api/relations/common-memories')
  assert.equal(getCalls[0].params.left, 'a1')
  assert.equal(getCalls[0].params.right, 'b1')
  assert.equal(getCalls[0].params.kind, 'memory')
  assert.equal(getCalls[0].params.limit, 20)
  assert.equal(getCalls[0].params.cursor, undefined)
  assert.equal(res.items[0].id, 'x1')
})

test('关系证据：photo 走 evidence 路径并透传游标', async () => {
  const { mod, getCalls } = createRelations()
  await mod.relationsApi.evidence('a1', 'b1', 'photo', 'cursor-3')

  assert.equal(getCalls[0].url, '/api/relations/evidence')
  assert.equal(getCalls[0].params.kind, 'photo')
  assert.equal(getCalls[0].params.cursor, 'cursor-3')
})

/**
 * 关系搜索：类型与关键词原样透传。
 */
test('关系搜索：按类型与关键词查询，缺省游标不发 null', async () => {
  const { mod, getCalls } = createRelations()
  const res = await mod.relationsApi.search('place', '北京')

  assert.equal(getCalls[0].url, '/api/relations/search')
  assert.equal(getCalls[0].params.type, 'place')
  assert.equal(getCalls[0].params.q, '北京')
  assert.equal(getCalls[0].params.limit, 20)
  assert.equal(getCalls[0].params.cursor, undefined)
  assert.equal(res.has_more, false)
})
