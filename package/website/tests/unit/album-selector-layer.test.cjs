const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const compiler = require('vue/compiler-sfc')

const read = file => fs.readFileSync(path.resolve(__dirname, '../../src', file), 'utf8')
const scriptOf = file => {
  const { descriptor } = compiler.parse(read(file))
  return `${descriptor.script?.content ?? ''}\n${descriptor.scriptSetup?.content ?? ''}`
}
const templateOf = file => compiler.parse(read(file)).descriptor.template.content

const SELECTOR = 'components/AlbumSelector.vue'

test('相册选择框挂到 body，避免被父级堆叠上下文困住', () => {
  const template = templateOf(SELECTOR)
  assert.ok(
    /<Teleport\s+to="body">/.test(template),
    'AlbumSelector 必须 Teleport 到 body，否则在照片查看器等浮层之上打开时会被困在父级层级里',
  )
})

test('相册选择框使用动态 z-index 而非写死的层级', () => {
  const template = templateOf(SELECTOR)
  assert.ok(
    template.includes(':style="{ zIndex: layerZIndex }"'),
    '相册选择框遮罩层必须绑定 layerZIndex',
  )
  const script = scriptOf(SELECTOR)
  assert.ok(
    script.includes('nextDialogZIndex(nextZIndex)'),
    '打开时应通过 nextDialogZIndex 取到高于已打开浮层（含照片查看器）的层级',
  )
})

test('层级计算覆盖照片查看器', () => {
  const util = read('utils/pickerDate.ts')
  assert.ok(
    util.includes('.photo-lightbox-shell'),
    'nextDialogZIndex 必须把照片查看器算作参照层，否则灯箱上打开的弹窗仍会被压住',
  )
})
