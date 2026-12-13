const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const read = file => fs.readFileSync(path.resolve(__dirname, '../../', file), 'utf8')

function extractCssBlock(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const match = css.match(new RegExp(`${escaped}\\s*\\{([\\s\\S]*?)\\n\\}`))
  assert.ok(match, `Missing CSS block for ${selector}`)
  return match[1]
}

test('classic skin keeps neutral gray-white album palette without warm ambient wash', () => {
  const lumen = read('src/styles/lumen.css')
  const rootBlock = extractCssBlock(lumen, ':root')

  assert.match(rootBlock, /--ts-color-page:\s*#f5f6f8;/)
  assert.match(rootBlock, /--ts-color-surface:\s*#ffffff;/)
  assert.match(rootBlock, /--ts-color-surface-muted:\s*#f3f4f6;/)
  assert.match(rootBlock, /--ts-color-border:\s*#e5e7eb;/)
  assert.match(rootBlock, /--ts-color-divider:\s*#eef0f3;/)
  assert.match(rootBlock, /--ts-glass-bg:\s*rgb\(255 255 255 \/ 80%\);/)
  assert.match(rootBlock, /--ts-glass-panel:\s*rgb\(255 255 255 \/ 92%\);/)
  assert.doesNotMatch(rootBlock, /#f6f5f2|#efede8|#e5e2db|#ece9e2|250 226 190|255 254 252/)

  assert.match(
    lumen,
    /html:is\(\.dark,\s*\[data-theme-skin="warm"\]\)\s*:is\(\.ts-app-shell,\s*\.ts-blank-layout\)\s*\{[\s\S]*?radial-gradient/,
  )
  const baseShellMatch = lumen.match(/\.ts-app-shell,\s*\.ts-blank-layout\s*\{([\s\S]*?)\}/)
  assert.ok(baseShellMatch)
  assert.doesNotMatch(baseShellMatch[1], /radial-gradient/)
})

test('warm skin retains warm paper palette and mobile classic home suppresses ambient backlight', () => {
  const lumen = read('src/styles/lumen.css')
  const warmBlock = extractCssBlock(lumen, 'html[data-theme-skin="warm"]:not(.dark)')
  assert.match(warmBlock, /--ts-color-page:\s*#f2ede4;/)
  assert.match(warmBlock, /--lm-light-warm:\s*rgb\(255 224 178 \/ 55%\);/)

  const journal = read('src/styles/journal.css')
  assert.match(
    journal,
    /@media\s*\(max-width:\s*767px\)\s*\{[\s\S]*?html:not\(\.dark\):not\(\[data-theme-skin="warm"\]\)\s+\.lm-ambient-wrap\s*\{\s*display:\s*none;/,
  )
})

test('classic skin label is unified across settings, navigation, spotlight and home', () => {
  for (const file of [
    'src/views/settings/sections/AppearanceSettingsSection.vue',
    'src/layouts/BottomNav.vue',
    'src/components/CommandSpotlight.vue',
    'src/layouts/Sidebar.vue',
    'src/views/HomePage.vue',
  ]) {
    const content = read(file)
    assert.match(content, /经典灰白/, file)
    assert.doesNotMatch(content, /晨曦纸本/, file)
  }
})

test('toolbox home header preserves ts-page-title selector contract alongside journal-page-title', () => {
  const toolbox = read('src/views/toolbox/ToolboxHomePage.vue')
  assert.match(toolbox, /<h1 class="journal-page-title ts-page-title">工具箱<\/h1>/)
})
