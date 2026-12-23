const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed, reactive } = require('vue')

function harness() {
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/components/FailedTasksDialog.vue'), 'utf8')
  const script = source.split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*$/gm, '')
  const props = reactive({ modelValue: true, category: 'OCR', title: '文字识别' })
  const errors = [], successes = [], events = [], reveals = []
  let rows = [], photoRows = [], desktop = false, list = async () => rows, retry = async () => {}, ignore = async () => {}, retryAll = async () => ({ count: 0 })
  const context = {
    ref, computed, watch() {}, defineAsyncComponent() {}, defineProps: () => props,
    defineEmits: () => (...args) => events.push(args),
    tasksApi: { listTasks: (...args) => list(...args), retryTask: (...args) => retry(...args), ignoreFailedTask: (...args) => ignore(...args), retryAllFailedTasks: (...args) => retryAll(...args) },
    albumService: { getPhotosByIds: async ids => photoRows.filter(photo => ids.includes(photo.id)), getMetadata: async () => ({}) },
    useNotificationStore: () => ({ dismissTask() {}, handleEvent() {} }),
    isTauriApp: () => desktop, revealDesktopPhoto: async file => reveals.push(file),
    mapPhotoToImage: photo => ({ ...photo, preview: 'preview' }), ElMessage: { error: value => errors.push(value), success: value => successes.push(value) },
  }
  vm.createContext(context)
  vm.runInContext(ts.transpileModule(script + '\nglobalThis.page = { loadTasks, tasks, loadError, shownTasks, showMore, photos, viewPhoto, preview, revealPhoto, retryTask, retrying, ignoreTask, ignoring, retryAllTasks, bulkRetrying, filename };', {
    compilerOptions: { target: ts.ScriptTarget.ES2022 },
  }).outputText, context)
  return { ...context.page, props, errors, successes, events, reveals,
    rows: value => { rows = value }, photosData: value => { photoRows = value }, desktop: value => { desktop = value },
    list: value => { list = value }, retry: value => { retry = value }, ignore: value => { ignore = value }, retryAll: value => { retryAll = value } }
}
const task = (id = 'task-1') => ({ id, type: 'OCR', payload: { photo_id: 'photo-1' }, error: 'failure', created_at: '' })

test('failed list ignores stale category responses and retries failed loading', async () => {
  const page = harness()
  let resolveFirst
  page.list(() => new Promise(resolve => { resolveFirst = resolve }))
  const first = page.loadTasks()
  page.rows([task('new')]); page.list(async () => [task('new')])
  await page.loadTasks()
  resolveFirst([task('old')]); await first
  assert.equal(page.tasks.value[0].id, 'new')
  page.list(async () => { throw new Error('offline') }); await page.loadTasks()
  assert.equal(page.loadError.value, true)
  page.list(async () => []); await page.loadTasks()
  assert.equal(page.loadError.value, false)
})

test('photo preview uses real photo lookup and missing photos produce feedback', async () => {
  const page = harness()
  await page.viewPhoto(task())
  assert.match(page.errors[0], /照片不存在/)
  page.photosData([{ id: 'photo-1', filename: 'trip.jpg' }])
  await page.viewPhoto(task())
  assert.equal(page.preview.value.id, 'photo-1')
})

test('folder reveal is desktop only and uses current photo path or path-only task', async () => {
  const page = harness()
  const row = { ...task(), payload: { file_path: 'C:\\Photos\\trip.jpg' } }
  await page.revealPhoto(row); assert.equal(page.reveals.length, 0)
  page.desktop(true); await page.revealPhoto(row)
  assert.equal(page.reveals[0], row.payload.file_path)
  page.photosData([{ id: 'photo-1', file_path: 'C:\\Photos\\current.jpg' }])
  await page.revealPhoto(task())
  assert.equal(page.reveals[1], 'C:\\Photos\\current.jpg')
})

test('retries prevent duplicate submissions, preserve failures and remove successful tasks', async () => {
  const page = harness(); page.rows([task()]); await page.loadTasks()
  let finish, calls = 0
  page.retry(() => { calls++; return new Promise(resolve => { finish = resolve }) })
  const pending = page.retryTask(task()); await page.retryTask(task())
  assert.equal(calls, 1); assert.equal(page.tasks.value.length, 1)
  finish(); await pending
  assert.equal(page.tasks.value.length, 0); assert.equal(page.events[0][0], 'retried')
  page.rows([task()]); await page.loadTasks()
  page.retry(async () => { throw new Error('offline') }); await page.retryTask(task())
  assert.equal(page.tasks.value.length, 1); assert.equal(page.retrying.value.size, 0)
})

test('large failure lists render progressively and Windows filenames remain readable', async () => {
  const page = harness(); page.rows(Array.from({ length: 45 }, (_, i) => task(`task-${i}`)))
  await page.loadTasks(); assert.equal(page.shownTasks.value.length, 20)
  page.showMore(); assert.equal(page.shownTasks.value.length, 40)
  assert.equal(page.filename({ payload: { file_path: 'C:\\Photos\\trip.jpg' } }), 'trip.jpg')
})

test('mobile back closes the dialog instead of leaving the page', async () => {
  const template = fs.readFileSync(path.resolve(__dirname, '../../src/components/FailedTasksDialog.vue'), 'utf8').split('<script setup lang="ts">')[0]
  // history keeps a browser-history entry so mobile back gesture dismisses the
  // fullscreen dialog; without it back navigates away from /settings entirely.
  assert.match(template, /<ResponsiveDialog[^>]*\bhistory\b/)
})


test('ignore deletes only the selected record, blocks duplicate/retry races, and refreshes parent', async () => {
  const page = harness(); page.rows([task(), task('keep')]); await page.loadTasks()
  let finish, calls = 0, retries = 0
  page.ignore(id => { assert.equal(id, 'task-1'); calls++; return new Promise(resolve => { finish = resolve }) })
  page.retry(async () => { retries++ })
  const pending = page.ignoreTask(task())
  await page.ignoreTask(task()); await page.retryTask(task())
  assert.equal(calls, 1); assert.equal(retries, 0)
  assert.equal(page.tasks.value.length, 2)
  finish(); await pending
  assert.deepEqual(Array.from(page.tasks.value, row => row.id), ['keep'])
  assert.equal(page.events[0][0], 'ignored'); assert.equal(page.ignoring.value.size, 0)
})

test('ignore failure retains record and stale completion cannot remove a newly loaded record', async () => {
  const page = harness(); page.rows([task()]); await page.loadTasks()
  page.ignore(async () => { throw new Error('offline') }); await page.ignoreTask(task())
  assert.equal(page.tasks.value.length, 1); assert.equal(page.events.length, 0)
  assert.equal(page.ignoring.value.size, 0); assert.match(page.errors[0], /忽略失败/)
  let finish
  page.ignore(() => new Promise(resolve => { finish = resolve }))
  const pending = page.ignoreTask(task())
  await page.loadTasks()
  finish(); await pending
  assert.equal(page.tasks.value.length, 1)
})

test('retry all seeks current category, clears list, refreshes parent, and reports actual count', async () => {
  const page = harness(); page.rows([task(), task('task-2')]); await page.loadTasks()
  let finish, calls = 0, requestedTypes
  page.retryAll(types => { calls++; requestedTypes = types; return new Promise(resolve => { finish = resolve }) })
  const pending = page.retryAllTasks(); await page.retryAllTasks()
  assert.equal(calls, 1); assert.deepEqual(Array.from(requestedTypes), ['OCR'])
  assert.equal(page.bulkRetrying.value, true)
  assert.equal(page.tasks.value.length, 2)
  finish({ count: 951 }); await pending
  assert.equal(page.bulkRetrying.value, false)
  assert.equal(page.tasks.value.length, 0)
  assert.equal(page.events.at(-1)[0], 'retried')
  assert.equal(page.successes.at(-1), '已重试 951 个失败任务')
})

test('retry all failure retains list and blocks single retry/ignore while pending', async () => {
  const page = harness(); page.rows([task()]); await page.loadTasks()
  let finish, retries = 0, ignores = 0
  page.retryAll(() => new Promise((_, reject) => { finish = () => reject(new Error('offline')) }))
  page.retry(async () => { retries++ }); page.ignore(async () => { ignores++ })
  const pending = page.retryAllTasks()
  await page.retryTask(task()); await page.ignoreTask(task())
  assert.equal(retries, 0); assert.equal(ignores, 0)
  finish(); await pending
  assert.equal(page.bulkRetrying.value, false)
  assert.equal(page.tasks.value.length, 1)
  assert.match(page.errors.at(-1), /重试失败/)
  assert.equal(page.events.length, 0)
})

test('pending single retry or ignore blocks retry all', async () => {
  for (const operation of ['retry', 'ignore']) {
    const page = harness(); page.rows([task()]); await page.loadTasks()
    let finish, bulkCalls = 0
    page.retryAll(async () => { bulkCalls++; return { count: 1 } })
    const pendingOp = operation === 'retry'
      ? (() => { page.retry(() => new Promise(resolve => { finish = resolve })); return page.retryTask(task()) })()
      : (() => { page.ignore(() => new Promise(resolve => { finish = resolve })); return page.ignoreTask(task()) })()
    await page.retryAllTasks()
    assert.equal(bulkCalls, 0)
    assert.equal(page.bulkRetrying.value, false)
    finish(); await pendingOp
  }
})

test('stale retry-all completion does not clear a newer list or emit feedback', async () => {
  const page = harness(); page.rows([task(), task('task-2')]); await page.loadTasks()
  let finish
  page.retryAll(() => new Promise(resolve => { finish = resolve }))
  const pending = page.retryAllTasks()
  page.rows([task('fresh')]); await page.loadTasks()
  finish({ count: 2 }); await pending
  assert.deepEqual(Array.from(page.tasks.value, row => row.id), ['fresh'])
  assert.equal(page.events.length, 0)
  assert.equal(page.successes.length, 0)
  assert.equal(page.bulkRetrying.value, false)
})

test('switch category isolates an in-flight retry-all failure and keeps the new category lock', async () => {
  const page = harness()
  page.rows([task()])
  await page.loadTasks()

  let rejectOld, finishNew
  page.retryAll(types => {
    if (types[0] === 'OCR') return new Promise((_, reject) => { rejectOld = () => reject(new Error('ocr offline')) })
    return new Promise(resolve => { finishNew = resolve })
  })
  const oldPending = page.retryAllTasks()
  assert.equal(page.bulkRetrying.value, true)

  // Close OCR dialog and reopen on Face Recognition while the old request is still pending.
  page.props.modelValue = false
  page.props.category = 'RECOGNIZE_FACE'
  page.props.modelValue = true
  const faceTask = { ...task('face-1'), type: 'RECOGNIZE_FACE' }
  page.rows([faceTask, { ...task('face-2'), type: 'RECOGNIZE_FACE' }])
  await page.loadTasks()
  assert.equal(page.bulkRetrying.value, false)

  // Single-task actions in the new category are not blocked by the old OCR request.
  let singleRetries = 0, singleIgnores = 0
  page.retry(async () => { singleRetries++ })
  page.ignore(async () => { singleIgnores++ })
  await page.retryTask(faceTask)
  await page.ignoreTask({ ...faceTask, id: 'face-2' })
  assert.equal(singleRetries, 1)
  assert.equal(singleIgnores, 1)
  page.rows([{ ...task('face-3'), type: 'RECOGNIZE_FACE' }])
  await page.loadTasks()

  const newPending = page.retryAllTasks()
  assert.equal(page.bulkRetrying.value, true)

  rejectOld(new Error('ocr offline'))
  await oldPending
  assert.equal(page.errors.length, 0)
  assert.equal(page.bulkRetrying.value, true)

  finishNew({ count: 1 })
  await newPending
  assert.equal(page.bulkRetrying.value, false)
})

test('dialog header renders retry-all control next to the failure count', () => {
  const template = fs.readFileSync(path.resolve(__dirname, '../../src/components/FailedTasksDialog.vue'), 'utf8').split('<script setup lang="ts">')[0]
  assert.match(template, /failure-header/)
  assert.match(template, /全部重试/)
  assert.match(template, /retryAllTasks/)
  assert.match(template, /:disabled="bulkRetrying \|\| busy"/)
  assert.match(template, /aria-busy="bulkRetrying"/)
  assert.match(template, /aria-hidden="true"/)
})
