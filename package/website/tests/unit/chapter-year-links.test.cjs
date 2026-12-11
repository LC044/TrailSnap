const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

const root = path.resolve(__dirname, '../../src')

function loadChapterApi(handler) {
  const source = fs.readFileSync(path.join(root, 'api/chapter.ts'), 'utf8')
  const calls = []
  const deps = {
    '@/utils/request': {
      default: {
        get: async (url, cfg) => {
          calls.push({ url, cfg })
          return { data: handler ? await handler(url, cfg) : {} }
        },
      },
    },
  }
  const transpiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const mod = { exports: {} }
  new Function('require', 'module', 'exports', transpiled)(name => deps[name], mod, mod.exports)
  return { chapterApi: mod.exports.chapterApi, calls }
}

test('chapterApi.yearLinks filters out unknown/out-of-range years, deduplicates, and passes silentError', async () => {
  const { chapterApi, calls } = loadChapterApi(async (_url, cfg) => {
    const years = cfg.params.getAll('years')
    return Object.fromEntries(years.map(year => [year, [{ id: `ch-${year}`, title: `${year} 章节` }]]))
  })

  const result = await chapterApi.yearLinks([0, -1, 1899, 2025, 2026, 2025, 2201, Number.NaN])

  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, '/api/chapters/year-links')
  assert.equal(calls[0].cfg.silentError, true)
  assert.deepEqual(calls[0].cfg.params.getAll('years'), ['2025', '2026'])
  assert.deepEqual(Object.keys(result), ['2025', '2026'])
})

test('chapterApi.yearLinks skips network request when only dummy or unknown-time years (0) exist', async () => {
  const { chapterApi, calls } = loadChapterApi()

  const result = await chapterApi.yearLinks([0, 1800, 2300])

  assert.equal(calls.length, 0)
  assert.deepEqual(result, {})
})

test('PhotoGallery scopes chapter year-links to usesStoreDataset all-photos context and valid chapter years', () => {
  const gallerySource = fs.readFileSync(path.join(root, 'components/PhotoGallery.vue'), 'utf8')

  assert.match(gallerySource, /const isValidChapterYear = \(year: number\) => Number\.isInteger\(year\) && year >= 1900 && year <= 2200/)
  assert.match(gallerySource, /const canShowChapterLinks = computed\(\(\) => usesStoreDataset\.value && store\.value\?\.currentContext\?\.type === 'all'\)/)
  assert.match(gallerySource, /if \(!canShowChapterLinks\.value \|\| !isValidChapterYear\(day\.year\)\) return false/)
  assert.match(gallerySource, /monthBlocks\.value\.map\(block => block\.year\)\.filter\(isValidChapterYear\)/)
})
