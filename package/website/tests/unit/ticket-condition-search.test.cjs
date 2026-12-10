// 2026-12-10 nightly coverage for src/utils/ticketFormatters.ts and
// src/utils/conditionSearch.ts.  Both modules format user-facing strings
// (ticket rows in the wallet, condition-search chips in the filter panel)
// and had no direct unit test at all.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function loadModule(relativePath) {
  const source = fs.readFileSync(path.join(__dirname, '../../src', relativePath), 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  vm.runInNewContext(code, { module, exports: module.exports, Object, String, Number, Math })
  return module.exports
}

const loadTicketFormatters = () => loadModule('utils/ticketFormatters.ts')
const loadConditionSearch = () => loadModule('utils/conditionSearch.ts')

test('durations are rendered in minutes below one hour and as hours above', () => {
  const { formatDuration } = loadTicketFormatters()
  assert.equal(formatDuration(0), '0min')
  assert.equal(formatDuration(45), '45min')
  assert.equal(formatDuration(59), '59min')
  assert.equal(formatDuration(60), '1h 0min')
  assert.equal(formatDuration(125), '2h 5min')
})

test('a train ticket is split into date and time and filled with defaults', () => {
  const { formatTicketToFrontend } = loadTicketFormatters()
  const ticket = formatTicketToFrontend({
    id: 7,
    type: 'train',
    departure_station: '北京南',
    arrival_station: '上海虹桥',
    train_code: 'G1',
    date_time: '2026-11-05 08:30:00',
    carriage: '05',
    seat_num: '12A',
    berth_type: '',
    seat_type: '二等座',
    discount_type: '',
    price: 553.5,
    name: '',
    total_running_time: 125,
    total_mileage: 1318,
    comments: '出差',
    photo_id: 3,
  })
  assert.equal(ticket.type, 'train')
  assert.equal(ticket.from, '北京南')
  assert.equal(ticket.to, '上海虹桥')
  assert.equal(ticket.trainCode, 'G1')
  assert.equal(ticket.date, '2026-11-05')
  assert.equal(ticket.time, '08:30:00')
  assert.equal(ticket.berthType, '无')
  assert.equal(ticket.discountType, '全价票')
  assert.equal(ticket.duration, '2h 5min')
  assert.equal(ticket.photo_id, 3)
})

test('an ISO date_time is normalized to a space separated value', () => {
  const { formatTicketToFrontend } = loadTicketFormatters()
  const ticket = formatTicketToFrontend({
    id: 9,
    type: 'train',
    departure_station: '深圳北',
    arrival_station: '广州南',
    train_code: 'G6200',
    date_time: '2026-11-06T09:05:00',
    price: 75,
  })
  assert.equal(ticket.date, '2026-11-06')
  assert.equal(ticket.time, '09:05:00')
  assert.equal(ticket.totalRunningTime, 0)
  assert.equal(ticket.distance, 0)
  assert.equal(ticket.comments, '')
})

test('a flight ticket reuses the train code field for the flight number', () => {
  const { formatTicketToFrontend } = loadTicketFormatters()
  const ticket = formatTicketToFrontend({
    id: 11,
    type: 'flight',
    departure_city: '北京首都',
    arrival_city: '广州白云',
    flight_code: 'CZ3101',
    date_time: '2026-11-07 07:20:00',
    price: 1280,
    name: '返程',
    total_running_time: 195,
    total_mileage: 1888,
    comments: '靠窗',
    photo_id: null,
  })
  assert.equal(ticket.type, 'flight')
  assert.equal(ticket.from, '北京首都')
  assert.equal(ticket.to, '广州白云')
  assert.equal(ticket.trainCode, 'CZ3101')
  assert.equal(ticket.date, '2026-11-07')
  assert.equal(ticket.time, '07:20:00')
  assert.equal(ticket.duration, '3h 15min')
  assert.equal(ticket.carriage, undefined)
  assert.equal(ticket.seatNumber, undefined)
  assert.equal(ticket.berthType, undefined)
  assert.equal(ticket.seatType, undefined)
  assert.equal(ticket.discountType, undefined)
})

test('a ticket without an explicit type is treated as a train', () => {
  const { formatTicketToFrontend } = loadTicketFormatters()
  const ticket = formatTicketToFrontend({
    id: 12,
    type: '',
    departure_station: '杭州东',
    arrival_station: '南京南',
    train_code: 'G7',
    date_time: '2026-11-08 10:00:00',
    price: 100,
  })
  assert.equal(ticket.type, 'train')
  assert.equal(ticket.trainCode, 'G7')
})

test('the edit form is converted back into the backend payload', () => {
  const { formatFormToBackend } = loadTicketFormatters()
  const payload = formatFormToBackend({
    train_code: 'G11',
    from: '上海虹桥',
    to: '北京南',
    dateTime: '2026-11-09 07:00:00',
    carriage: '03',
    seatNumber: '8A',
    berthType: '上铺',
    price: 553,
    seatType: '二等座',
    name: '回家',
    discountType: '学生票',
    totalRunningTime: 125,
    distance: 1318,
    comments: '靠窗',
  })
  assert.equal(payload.train_code, 'G11')
  assert.equal(payload.departure_station, '上海虹桥')
  assert.equal(payload.arrival_station, '北京南')
  assert.equal(payload.seat_num, '8A')
  assert.equal(payload.berth_type, '上铺')
  assert.equal(payload.discount_type, '学生票')
  assert.equal(payload.stop_stations, '')
  assert.equal(payload.total_running_time, 125)
  assert.equal(payload.total_mileage, 1318)
})

test('empty durations and distances are stored as zero', () => {
  const { formatFormToBackend } = loadTicketFormatters()
  const payload = formatFormToBackend({
    train_code: 'G12',
    from: 'A',
    to: 'B',
    dateTime: '2026-11-09 07:00:00',
    price: 10,
  })
  assert.equal(payload.total_running_time, 0)
  assert.equal(payload.total_mileage, 0)
})

test('only the known condition types are recognized as a condition search', () => {
  const { conditionSearchLabels, isConditionSearch } = loadConditionSearch()
  assert.equal(conditionSearchLabels.person, '人物')
  assert.equal(conditionSearchLabels.scene, '景区')
  assert.equal(isConditionSearch('person'), true)
  assert.equal(isConditionSearch('ocr'), true)
  assert.equal(isConditionSearch('unknown'), false)
  assert.equal(isConditionSearch(''), false)
  assert.equal(isConditionSearch(undefined), false)
  assert.equal(isConditionSearch(7), false)
})

test('condition filters use Chinese labels and fall back to the raw value', () => {
  const { formatConditionFilter } = loadConditionSearch()
  assert.equal(formatConditionFilter('years', 2026), '2026年')
  assert.equal(formatConditionFilter('file_types', 'image'), '图片')
  assert.equal(formatConditionFilter('file_types', 'live_photo'), '实况图')
  assert.equal(formatConditionFilter('file_types', 'panorama'), '360° 全景')
  assert.equal(formatConditionFilter('image_types', 'Camera'), '相机')
  assert.equal(formatConditionFilter('image_types', 'Other'), '其他')
  assert.equal(formatConditionFilter('file_types', 'raw'), 'raw')
  assert.equal(formatConditionFilter('unknown_key', 'value'), 'value')
})
