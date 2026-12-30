import type {
  AnnualStoryAsset, AnnualStoryCity, AnnualStoryColor, AnnualStoryCompare,
  AnnualStoryData, AnnualStoryTimeline, AnnualStoryYearBrief,
} from '../../../../website/src/types/annualStory'
import { selectAnnualPhotos } from '../../../../website/src/utils/annualMemories'

// Public site photography only. Dates, itineraries and counts form a fictional album.
const pad = (n: number) => String(n).padStart(2, '0')
const fmt = (n: number) => n.toLocaleString('en-US')
const sum = (values: number[]) => values.reduce((total, n) => total + n, 0)

function frame(file: number | string, date: string, alt: string, width: number, height: number): AnnualStoryAsset {
  const path = typeof file === 'number' ? 'p/' + pad(file) : 'd/' + file
  const [year, m, d] = date.split('.')
  return {
    src: '/home/' + path + '.webp', alt, width, height, date: date.slice(5), dateShort: date.slice(5),
    dateDot: date, dateFull: year + ' 年 ' + Number(m) + ' 月 ' + Number(d) + ' 日',
  }
}

const snow = frame(35, '2026.01.02', '雪峰上的第一道光', 560, 374)
const street = frame(29, '2026.01.18', '雪夜的路灯', 560, 375)
const lights = frame(36, '2026.02.17', '焰火和天灯', 560, 420)
const wishes = frame(38, '2026.02.18', '放一盏天灯', 420, 560)
const river = frame(0, '2026.03.08', '漓江上的竹筏', 420, 560)
const bend = frame(1, '2026.03.09', '山谷里的河湾', 373, 560)
const grotto = frame(41, '2026.03.26', '龙门石窟的卢舍那大佛', 560, 420)
const garden = frame('suzhou-garden-mist', '2026.04.12', '苏州园林的水雾', 1400, 1044)
const lamp = frame('suzhou-lantern', '2026.04.13', '檐下一盏灯', 825, 1100)
const falls = frame(25, '2026.04.23', '瀑布下的白浪', 560, 375)
const moonrise = frame('zhoushan-bridge-moon', '2026.05.03', '月亮升过桥塔', 1400, 1044)
const tide = frame(6, '2026.05.04', '落日下的浅滩', 560, 431)
const bridge = frame(33, '2026.05.23', '夜色里的跨海大桥', 560, 420)
const hills = frame(23, '2026.06.13', '草原上的小路', 500, 312)
const sheep = frame(32, '2026.06.14', '羊群翻过山坡', 420, 560)
const rock = frame(39, '2026.07.16', '丹霞山上的人影', 560, 420)
const gate = frame(40, '2026.07.18', '城墙外的晚霞', 373, 560)
const pines = frame(7, '2026.07.26', '松林环抱的湖泊', 560, 374)
const lake = frame(8, '2026.08.08', '湖岸边的两匹马', 560, 350)
const plateau = frame(3, '2026.08.16', '高原湖畔的金色沙洲', 560, 315)
const ridge = frame(20, '2026.08.19', '山口的积雪', 560, 420)
const skyline = frame(16, '2026.09.10', '隔江看陆家嘴', 560, 392)
const dusk = frame(12, '2026.09.24', '天边最后一抹红', 560, 401)
const canal = frame('suzhou-pingjianglu', '2026.10.01', '平江路的倒影', 1400, 1050)
const fish = frame('huangshan-fish-lamp', '2026.10.02', '鱼灯游过老街', 825, 1100)
const fire = frame('huangshan-firework', '2026.10.02', '灯会上空的焰火', 825, 1100)
const festival = frame('huangshan-lanterns', '2026.10.02', '河对岸，灯亮了', 1400, 1050)
const porcelain = frame('jingdezhen-ceramics', '2026.10.03', '会笑的瓷杯', 825, 1100)
const market = frame('jingdezhen-night-street', '2026.10.03', '逛一圈陶瓷夜市', 825, 1100)
const sunrise = frame('zhoushan-sunrise', '2026.10.05', '日出时的跨海大桥', 1400, 1044)
const woods = frame(49, '2026.11.14', '穿过树林的光', 560, 373)
const mist = frame(22, '2026.11.23', '雾里一艘小船', 489, 300)
const bay = frame(28, '2026.12.08', '群山间的泸沽湖', 560, 374)
const moon = frame(19, '2026.12.24', '年末的月亮', 420, 560)
const coast = frame(52, '2026.12.29', '海浪漫过沙滩', 560, 372)

const frames = [snow, street, lights, wishes, river, bend, grotto, garden, lamp, falls, moonrise, tide, bridge,
  hills, sheep, rock, gate, pines, lake, plateau, ridge, skyline, dusk, canal, fish, fire, festival, porcelain,
  market, sunrise, woods, mist, bay, moon, coast]
const months = [street, lights, river, garden, moonrise, hills, rock, lake, skyline, fire, woods, coast]
  .map((cover, i) => ({ m: i + 1, cover, count: [182, 254, 316, 408, 366, 295, 547, 460, 338, 936, 287, 192][i], note: cover.alt }))
const photos = sum(months.map(m => m.count))
const days = [...new Set([
  ...frames.map(f => f.dateDot.replaceAll('.', '-')),
  ...months.flatMap(({ m }) => Array.from({ length: 28 }, (_, i) => i + 1)
    .filter(d => (d * d + 7 * m * d + 11 * m) % 31 < 11 || (m === 10 && d <= 7))
    .map(d => '2026-' + pad(m) + '-' + pad(d))),
])].sort()

function city(name: string, lng: number, lat: number, count: number, days: number,
  cover: AnnualStoryAsset, ...alternates: AnnualStoryAsset[]): AnnualStoryCity {
  const firstDate = [cover, ...alternates].map(f => f.dateDot).sort()[0]
  return {
    id: name, name, lng, lat, cover, alternates, photos: count, days, firstDate, share: Math.round(100 * count / photos),
    en: '', x: 0, y: 0, pos: '', lx: 0, ly: 0, major: true, coord: '', tags: [], note: cover.alt, passing: false,
  }
}

const list = [
  city('林芝', 94.36, 29.65, 94, 3, snow),
  city('哈尔滨', 126.64, 45.76, 73, 2, street),
  city('景洪', 100.8, 22.01, 186, 4, lights, wishes),
  city('桂林', 110.29, 25.27, 286, 5, river, bend),
  city('洛阳', 112.45, 34.62, 78, 2, grotto),
  city('苏州', 120.58, 31.3, 341, 8, canal, garden, lamp),
  city('安顺', 105.95, 26.25, 111, 3, falls),
  city('舟山', 122.21, 29.99, 390, 6, moonrise, sunrise, tide),
  city('大连', 121.61, 38.91, 96, 3, bridge),
  city('呼伦贝尔', 119.77, 49.21, 218, 5, hills, sheep),
  city('张掖', 100.45, 38.93, 301, 4, rock),
  city('嘉峪关', 98.29, 39.77, 172, 2, gate),
  city('阿勒泰', 88.14, 47.85, 70, 3, pines),
  city('博乐', 82.07, 44.9, 132, 4, lake),
  city('那曲', 92.05, 31.48, 102, 3, plateau),
  city('拉萨', 91.13, 29.65, 156, 5, ridge),
  city('上海', 121.47, 31.23, 286, 9, skyline),
  city('厦门', 118.09, 24.48, 89, 2, dusk),
  city('黄山', 118.34, 29.71, 318, 1, fish, festival, fire),
  city('景德镇', 117.18, 29.27, 147, 2, porcelain, market),
  city('南京', 118.8, 32.06, 123, 4, woods),
  city('郴州', 113.01, 25.77, 91, 3, mist),
  city('丽江', 100.23, 26.87, 106, 3, bay),
  city('三亚', 109.51, 18.25, 83, 3, coast),
]
const tickets = [
  { code: 'G12', from: '上海虹桥', to: '苏州北', km: 81, date: '04.12', image: garden },
  { code: 'D55', from: '兰州西', to: '张掖西', km: 489, date: '07.16', image: rock },
  { code: 'D61', from: '张掖西', to: '嘉峪关南', km: 212, date: '07.18', image: gate },
  { code: 'G7313', from: '上海虹桥', to: '黄山北', km: 463, date: '10.02', image: festival },
  { code: 'D2175', from: '黄山北', to: '景德镇北', km: 149, date: '10.03', image: market },
]
export const ticketImages = new Map(tickets.map(t => [t.code, t.image]))
const distanceKm = sum(tickets.map(t => t.km))
const located = sum(list.map(c => c.photos))
const keywords = ['日出', '灯会', '江南', '草原', '月亮']
const current: AnnualStoryYearBrief = {
  year: 2026, photos, activeDays: days.length, videos: 84, screenshots: 127, cities: list.length,
  distanceKm, located, peakMonth: 10, keywords,
}
const previous = { year: 2025, photos: 3250, activeDays: 126, videos: 52, screenshots: 135, cities: 6,
  distanceKm: 946, located: 1840, peakMonth: 8, keywords: ['湖泊', '山谷'] }
const cabin = frame(50, '2025.08.08', '湖畔的木屋', 560, 373)
const glacier = frame(51, '2025.10.01', '远山和冰川', 560, 373)
const compare: AnnualStoryCompare = {
  year: 2026, previousYear: 2025, current, previous,
  pairs: [[cabin, lake], [glacier, canal]],
  newCities: list.map(c => c.name).filter(name => !['桂林', '苏州', '舟山', '呼伦贝尔', '上海'].includes(name)),
  goneCities: ['杭州'],
}
const years = [
  { year: 2024, photos: 2184, activeDays: 97, cities: 4, distanceKm: 722, keywords: ['海岛'],
    topPhotos: [frame(15, '2024.03.12', '海边的灯塔', 560, 371), frame(30, '2024.07.20', '沙滩', 560, 311),
      frame(21, '2024.08.17', '湖上的白船', 560, 374), frame(11, '2024.11.26', '金色暮光', 560, 374)] },
  { ...previous, topPhotos: [cabin, glacier, frame(31, '2025.10.02', '山间村落', 560, 315), frame(34, '2025.12.09', '红色雪峰', 560, 315)] },
  { ...current, topPhotos: [river, sheep, fish, sunrise] },
]
const totalPhotosAll = sum(years.map(y => y.photos))
const timeline: AnnualStoryTimeline = {
  years, yearCount: years.length, latestYear: 2026, totalPhotos: totalPhotosAll,
  totalActiveDays: sum(years.map(y => y.activeDays)), spanDays: 1023,
  revisit: { days: 155, withinMeters: 200, city: '舟山', frames: [moonrise, sunrise] },
}

function color(name: string, en: string, hex: string, fg: string, pct: number,
  text: string, ...examples: AnnualStoryAsset[]): AnnualStoryColor {
  return { key: en, name, en, hex, fg, pct, text, examples, where: examples[0].alt }
}
const colors = [
  color('湖水蓝', 'Lake', '#6AABCC', '#122D3A', 31, '湖面很静，岸边的两匹马只占了画面的一小角。', lake, moonrise, coast),
  color('竹叶青', 'Leaf', '#536E49', '#FFFFF1', 24, '平江路的树荫一直垂到水里。', canal, hills, woods),
  color('日照金', 'Sun', '#F2B34C', '#412606', 19, '天刚亮，大桥底下就铺开了一条金色的路。', sunrise, rock, lamp),
  color('鱼灯红', 'Ember', '#B83722', '#FFF4E4', 15, '鱼灯从头顶游过，人群里一张张脸都亮了。', fish, fire, dusk),
  color('夜幕蓝', 'Night', '#20304B', '#F1EDDF', 11, '从江边走到街角，路灯刚刚亮起来。', skyline, street, wishes),
]
const shortlist = [
  [festival, '黄山', '水面上先亮起一排红灯，抬头才看见对岸的灯会。'],
  [river, '桂林', '竹筏划过江面，山的倒影也跟着晃了晃。'],
  [garden, '苏州', '水雾从石桥底下漫了过来。'],
  [moonrise, '舟山', '桥上的灯还没亮，月亮已经出来了。'],
  [rock, '张掖', '等到太阳快下山，栈道上的人影落到了山坡上。'],
  [fish, '黄山', '一抬头，正好看见鱼灯游过。'],
  [porcelain, '景德镇', '这家小店的杯子，各有各的表情。'],
  [sunrise, '舟山', '这次赶上了桥边的日出。'],
] as const
const candidates = shortlist.map(([f, place, desc], i) => ({
  ...f, id: f.src, code: pad(i + 1), title: f.alt, titleHtml: f.alt, desc, captionLeft: f.dateShort,
  captionRight: place, dateLine: f.dateDot + ' · ' + place, exif: [], foot: [], note: place, tag: place,
}))
const feature = candidates[0]
const gallery = candidates.slice(1)
const stats = [
  { label: '拍照日', value: days.length, unit: '天', desc: '从一月的雪山，拍到十二月的海。' },
  { label: '城市', value: list.length, unit: '座', desc: '十月去了四座城，最后一站是舟山。' },
  { label: '铁路里程', value: distanceKm, unit: '公里', desc: '最远的一趟，从兰州西到张掖西。' },
  { label: '视频', value: current.videos, unit: '段', desc: '鱼灯游过去的时候，还录下了锣鼓声。' },
].map((s, i) => ({ ...s, idx: pad(i + 1), display: fmt(s.value) }))

const story: AnnualStoryData = {
  meta: { year: 2026, generatedAt: '2026-12-30', source: 'demo', totalPhotosAll },
  totals: { ...current, totalPhotosAll, tickets: tickets.length, distanceSource: 'tickets', unlocated: photos - located },
  wall: {
    kicker: '年度照片墙', total: fmt(photos), count: frames.length, sub: '2026',
    items: frames.map((f, i) => ({ ...f, no: pad(i + 1), sub: f.alt, label: f.alt, ratio: f.width > f.height ? 'wide' : 'portrait' })),
  },
  hero: {
    volume: 'DEMO', sideNote: 'TRAILSNAP  /  2026', stageNote: 'OCT. 2026',
    lede: '在黄山跟着鱼灯走了一晚。三天后，天还没亮，又赶去舟山看日出。',
    cover: { ...fish, caption: '黄山 · 鱼灯' }, coverSub: { ...sunrise, caption: '舟山 · 日出' },
  },
  overview: {
    kicker: '2026', subline: '拍得最多的那天，黄山在办灯会。', stamp: '10.02 · 318 张',
    collage: [{ ...sheep, caption: '六月 · 牧场' }, { ...canal, caption: '十月 · 平江路' }, { ...lights, caption: '二月 · 天灯' }],
    stats, ticker: stats.map(s => ({ value: s.display + ' ' + s.unit, label: s.label })), shutterCount: photos, shutterUnit: '张',
  },
  months,
  calendar: { days, activeDays: days.length, bestDay: '10.02', bestDayCount: 318, frames: [fire, fish, festival] },
  rhythm: {
    peakIdx: 9, peakMonthName: '十月', peakCount: 936, peakShare: Math.round(93600 / photos), max: 936,
    aside: '', peakLabel: '十月', peakNote: '国庆小长假',
    insights: [
      { top: '快门最忙', b: '18:00', val: '628', unit: '张', title: '太阳快落山的时候', desc: '傍晚六点到七点，拍得最多。' },
      { top: '单日最多', b: '10.02', val: '318', unit: '张', title: '黄山的鱼灯', desc: '从桥头一路拍到河对岸。' },
      { top: '拍得最多的月份', b: 'OCT', val: '936', unit: '张', title: '十月的四座城', desc: '苏州、黄山、景德镇和舟山。' },
    ],
  },
  palette: { metaRight: '05 COLORS', headlineHtml: '这一年，<em>湖水蓝</em>最多', aside: '点一种颜色，看看它藏在哪几张照片里。',
    tempChip: { label: '主色', value: '31%', note: '湖水蓝 · 31%' }, colors },
  cities: {
    list, defaultId: '桂林', route: list.map(c => c.id), tickets, legendText: '按首次拍照时间连线',
    metaRight: '', headlineHtml: '', intro: '', mapLabel: '', mapCoord: '', extremes: [], far: { label: '', value: '', sub: '' },
  },
  photos: selectAnnualPhotos({ feature, candidates, gallery, selectedCount: candidates.length, metaRight: '', lightbox: [] }, feature, new Set()),
  persona: {
    flatName: '追着暮色跑', nameHtml: '追着暮色跑', en: 'AFTERGLOW', serial: 'TS · 2026 · 1002',
    desc: '你最常在傍晚举起相机。天色暗下去，桥上的灯、街边的摊子，反倒一处处亮了起来。',
    tags: ['黄昏', '街头', '灯火'], keywords, quote: '再等一会儿，灯就亮了。', disclaimer: '按拍摄时间统计',
    radar: ['凌晨', '清晨', '上午', '午后', '傍晚', '夜间'].map((label, i) => ({ label, value: [3, 13, 12, 17, 34, 21][i] })),
    facts: [{ value: '18:00', label: '最常拍照' }, { value: '34%', label: '傍晚拍摄' }],
  },
  outro: { footNote: '行影集 · 示例相册', strip: [], shareText: '从黄山的鱼灯到舟山的日出，翻开行影集的 2026 年度相册。', bookends: [snow, coast] },
}

export const report = { story, compare, timeline }
