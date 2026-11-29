const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const compiler = require('vue/compiler-sfc')

const read = file => fs.readFileSync(path.resolve(__dirname, '../../src', file), 'utf8')
const templateOf = file => compiler.parse(read(file)).descriptor.template.content

const POPPER_CLASS = 'photo-filter-options-popper'

function advancedSelectTags() {
  const template = templateOf('components/FilterPanel.vue')
  return template.match(/<el-select\b[\s\S]*?>/g) || []
}

function ignoredSelectors() {
  const source = read('views/PhotosPage.vue')
  const call = source.match(/onClickOutside\([\s\S]*?ignore:\s*\[([^\]]*)\]/)
  assert.ok(call, 'PhotosPage 应保留 onClickOutside 的 ignore 配置')
  return {
    raw: call[1],
    selectors: [...call[1].matchAll(/'([^']+)'/g)].map(match => match[1]),
  }
}

test('高级筛选下拉声明了可被外部点击忽略的 popper 类名', () => {
  const tags = advancedSelectTags()
  assert.equal(tags.length, 1, 'FilterPanel 只应有一个高级筛选下拉')
  assert.ok(
    tags[0].includes(`popper-class="${POPPER_CLASS}"`),
    '高级筛选 el-select 必须带 popper-class，否则下拉选项挂到面板外后会被判为外部点击',
  )
})

test('PhotosPage 点击外部忽略列表覆盖高级筛选下拉', () => {
  const { raw, selectors } = ignoredSelectors()
  assert.ok(
    selectors.includes(`.${POPPER_CLASS}`),
    `onClickOutside ignore 应包含 '.${POPPER_CLASS}'，当前为: ${raw}`,
  )
  assert.ok(
    raw.includes('filterButtonRef'),
    'onClickOutside ignore 仍需保留筛选按钮，否则点击按钮会误关面板',
  )
})

test('下拉类名与忽略选择器始终成对出现', () => {
  const [tag] = advancedSelectTags()
  const declared = tag.match(/popper-class="([^"]+)"/)
  assert.ok(declared, '高级筛选下拉必须声明 popper-class')
  const { selectors } = ignoredSelectors()
  assert.ok(
    selectors.includes(`.${declared[1]}`),
    `FilterPanel 使用的 '${declared[1]}' 必须被 PhotosPage 忽略，否则改名后会重现高级筛选面板被关闭的问题`,
  )
})
