const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

// The location page also offers 「地点」(photo-map) and 「国家」(country) views, but the
// /api/location-stats endpoints only accept city/province/district/scene (422 otherwise).
const source = fs.readFileSync(path.resolve(__dirname, '../../src/api/location.ts'), 'utf8')
const helper = source.slice(source.indexOf('const statsLevel'), source.indexOf('\n', source.indexOf('const statsLevel')))
const statsLevel = new Function(`${ts.transpileModule(helper, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText}; return statsLevel`)()

test('stats levels the API supports pass through unchanged', () => {
  for (const level of ['city', 'province', 'district', 'scene']) assert.equal(statsLevel(level), level)
})

test('photo-map and country views fall back to city statistics instead of a 422', () => {
  assert.equal(statsLevel('photo-map'), 'city')
  assert.equal(statsLevel('country'), 'city')
  assert.equal(statsLevel(''), 'city')
})

test('every /api/location-stats request that takes a level maps it first', () => {
  const calls = [...source.matchAll(/'\/api\/location-stats\/(places|person-places|top-person-places)'[\s\S]*?params: \{([^}]*)\}/g)]
  assert.equal(calls.length, 3)
  for (const [, endpoint, params] of calls) {
    assert.match(params, /level: statsLevel\(level\)/, `${endpoint} must send statsLevel(level)`)
  }
})
