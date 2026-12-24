#!/usr/bin/env node
/**
 * TrailSnap annual report generator
 * Usage:
 *   node generate.mjs --input exports/trailsnap-2026.json --photos-dir <trailsnap thumbnails dir> --curation curation.json --out ../2026-年度相册报告-真实数据版.html
 * The input is the JSON produced by export-local.ps1 (or any array of TrailSnap-shaped photo records).
 * All statistics, palette shares, city map positions and persona scores are derived from the input.
 */
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const a = {};
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k.startsWith('--')) {
      const key = k.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith('--')) a[key] = true;
      else { a[key] = next; i++; }
    }
  }
  return a;
}
const args = parseArgs(process.argv);
const YEAR_ARG = args.year ? Number(args.year) : null;
const INPUT = path.resolve(args.input || path.join(__dirname, 'exports', 'trailsnap-2026.json'));
const CURATION = args.curation ? path.resolve(args.curation) : path.join(__dirname, 'curation.json');
const OUT = path.resolve(args.out || path.join(__dirname, '..', '2026-年度相册报告-真实数据版.html'));
const OUT_DIR = path.dirname(OUT);
const ASSET_SUBDIR = args['asset-subdir'] || 'assets/real';
// 发布链路不会打包 .webp 图片，默认统一转为 .jpg（源图已是 jpg/png 时直接复制）
const ASSET_EXT = (args['asset-ext'] || 'jpg').toLowerCase();
const ASSETS_DIR = path.resolve(args['assets-dir'] || path.join(OUT_DIR, ASSET_SUBDIR));
const PHOTOS_DIR = args['photos-dir'] ? path.resolve(args['photos-dir']) : null;

const fmt = n => Number(n).toLocaleString('en-US');
const pad2 = n => String(n).padStart(2, '0');
const round1 = n => Math.round(n * 10) / 10;
const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

const parseMaybeJson = (v, fallback) => {
  if (v == null) return fallback;
  if (typeof v !== 'string') return v;
  try { return JSON.parse(v); } catch { return fallback; }
};

/* ---------- load input ---------- */
const rawInput = JSON.parse(fs.readFileSync(INPUT, 'utf8'));
const rawPhotos = Array.isArray(rawInput) ? rawInput : (rawInput.photos || []);
const ticketsRaw = Array.isArray(rawInput) ? [] : (rawInput.trainTickets || []);
const totalPhotosAll = Array.isArray(rawInput) ? rawPhotos.length : (rawInput.totalPhotosAll || rawPhotos.length);
const curation = fs.existsSync(CURATION) ? JSON.parse(fs.readFileSync(CURATION, 'utf8')) : {};
const annotations = curation.annotations || {};

if (!rawPhotos.length) { console.error('No photos found in input:', INPUT); process.exit(1); }

/* ---------- normalise ---------- */
const all = rawPhotos.map((p, index) => {
  const t = String(p.photo_time || '');
  const y = Number(t.slice(0, 4)), mo = Number(t.slice(5, 7)), d = Number(t.slice(8, 10));
  const hh = Number(t.slice(11, 13)), mm = Number(t.slice(14, 16)), ss = Number(t.slice(17, 19));
  const lat = p.latitude == null || p.latitude === '' ? null : Number(p.latitude);
  const lng = p.longitude == null || p.longitude === '' ? null : Number(p.longitude);
  const tagsRaw = parseMaybeJson(p.tags, []);
  return {
    index, id: String(p.id || `photo-${index}`),
    filename: String(p.filename || `photo-${index}`),
    filePath: p.file_path || '',
    year: Number.isFinite(y) ? y : YEAR_ARG,
    month: Number.isFinite(mo) ? mo : 1,
    day: Number.isFinite(d) ? d : 1,
    hour: Number.isFinite(hh) ? hh : 0,
    minute: Number.isFinite(mm) ? mm : 0,
    second: Number.isFinite(ss) ? ss : 0,
    dateKey: `${t.slice(0, 10)}`,
    fileType: String(p.file_type || 'image').toLowerCase(),
    width: Number(p.width) || 0,
    height: Number(p.height) || 0,
    city: String(p.city || '').trim(),
    province: String(p.province || '').trim(),
    lat: Number.isFinite(lat) ? lat : null,
    lng: Number.isFinite(lng) ? lng : null,
    make: String(p.make || '').trim(),
    model: String(p.model || '').trim(),
    shootingParams: parseMaybeJson(p.shooting_params, null),
    description: String(p.description || '').trim(),
    quality: Number(p.quality_score) || 0,
    memory: Number(p.memory_score) || 0,
    tags: Array.isArray(tagsRaw) ? tagsRaw.filter(Boolean).map(String) : [],
    colors: (parseMaybeJson(p.colors, []) || []).filter(c => c && /^#[0-9a-fA-F]{6}$/.test(String(c.hex || ''))),
  };
});
const year = YEAR_ARG || (Array.isArray(rawInput) ? all[0].year : Number(rawInput.year)) || all[0].year;
const currentYear = all.filter(p => p.year === year);
const videos = currentYear.filter(p => p.fileType === 'video' || p.fileType === 'gif').length;
const photos = currentYear.filter(p => p.fileType !== 'video' && p.fileType !== 'gif');
const N = photos.length;
if (!N) { console.error(`No photos for year ${year}`); process.exit(1); }

const countBy = (arr, fn) => {
  const m = new Map();
  for (const item of arr) for (const k of [].concat(fn(item))) { if (k == null || k === '') continue; m.set(k, (m.get(k) || 0) + 1); }
  return [...m.entries()].sort((a, b) => b[1] - a[1]);
};
const topTagsAll = countBy(photos, p => p.tags);
const tagCount = Object.fromEntries(topTagsAll);

/* ---------- months & rhythm ---------- */
const monthNames = ['一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月'];
const monthEn = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
const months = Array.from({ length: 12 }, (_, i) => {
  const count = photos.filter(p => p.month === i + 1).length;
  return { m: i + 1, count, name: monthNames[i], note: '' };
});
const monthTotal = months.reduce((a, m) => a + m.count, 0) || 1;
const monthRanked = [...months].sort((a, b) => b.count - a.count);
const peak = monthRanked[0];
const peakIdx = peak.m - 1;
const peakShare = round1(peak.count / monthTotal * 100);
const maxMonthCount = Math.max(...months.map(m => m.count), 1);
const chartMax = Math.max(5, Math.ceil(maxMonthCount * 1.15 / 10) * 10);
const seasonNote = m => m <= 2 || m === 12 ? '天冷了，镜头开始偏爱窗内的光。' : m <= 5 ? '春天一到，你按快门的频率明显变高了。' : m <= 8 ? '夏天把白天拉长，你的镜头也没停下来。' : '秋天很适合出门，你把颜色都收了进来。';
months.forEach((m, i) => {
  const pct = round1(m.count / monthTotal * 100);
  if (m.count === 0) m.note = '这个月相册空着，像胶片上留白的一格。';
  else if (i === peakIdx) m.note = `全年最多。${m.name}，你拍下全年 ${pct}% 的照片。`;
  else m.note = `${m.name}拍下 ${m.count} 张，占全年的 ${pct}%。`;
  m.pct = pct;
});
const peakNote = `${peak.name}，你拍下 ${peak.count} 张照片，占全年的 ${peakShare}%。${seasonNote(peak.m)}`;

const hourCounts = Array.from({ length: 24 }, () => 0);
photos.forEach(p => { hourCounts[p.hour] = (hourCounts[p.hour] || 0) + 1; });
let peakHour = 0;
for (let h = 1; h < 24; h++) if (hourCounts[h] > hourCounts[peakHour]) peakHour = h;
const peakHourCount = hourCounts[peakHour];
const peakHourShare = round1(peakHourCount / N * 100);
const hourNote = peakHour >= 5 && peakHour <= 9 ? '清晨的光很轻，你起得不算晚。' : peakHour >= 11 && peakHour <= 14 ? '午后的光正好，你总在这个时刻抬头。' : peakHour >= 17 && peakHour <= 20 ? '傍晚的光线最温柔，你总忍不住停下来。' : peakHour >= 21 || peakHour <= 4 ? '夜色是你灵感的开关。' : '这个时刻，刚好有值得记录的事发生。';

const dayCounts = countBy(photos, p => p.dateKey);
const busiest = dayCounts[0] || ['01.01', 0];
const busiestDisplay = busiest[0].slice(5).replace('-', '.');
const weekendCount = photos.filter(p => { const wd = new Date(Date.UTC(p.year, p.month - 1, p.day)).getUTCDay(); return wd === 0 || wd === 6; }).length;
const weekendPct = round1(weekendCount / N * 100);

/* ---------- distance / tickets / cities ---------- */
const tickets = ticketsRaw
  .filter(t => Number(t.km) > 0 && Number(t.km) < 20000 && (!t.date || String(t.date).startsWith(String(year))))
  .map(t => ({ code: String(t.code || ''), from: String(t.from || t.from_station || ''), to: String(t.to || t.to_station || ''), km: Number(t.km), date: String(t.date || '') }));
const ticketKm = Math.round(tickets.reduce((a, t) => a + t.km, 0));

const cityGroups = new Map();
for (const p of photos) {
  if (!p.city) continue;
  if (!cityGroups.has(p.city)) cityGroups.set(p.city, []);
  cityGroups.get(p.city).push(p);
}
const cityEnMap = {
  舟山: 'ZHOUSHAN', 舟山市: 'ZHOUSHAN', 金华: 'JINHUA', 金华市: 'JINHUA', 宁波: 'NINGBO', 宁波市: 'NINGBO',
  新乡: 'XINXIANG', 新乡市: 'XINXIANG', 衢州: 'QUZHOU', 衢州市: 'QUZHOU', 湖州: 'HUZHOU', 湖州市: 'HUZHOU',
  长沙: 'CHANGSHA', 长沙市: 'CHANGSHA', 西安: "XI'AN", 西安市: "XI'AN", 北京: 'BEIJING', 上海市: 'SHANGHAI', 上海: 'SHANGHAI',
  杭州: 'HANGZHOU', 杭州市: 'HANGZHOU', 成都: 'CHENGDU', 成都市: 'CHENGDU', 重庆: 'CHONGQING', 广州市: 'GUANGZHOU',
  深圳: 'SHENZHEN', 深圳市: 'SHENZHEN', 厦门: 'XIAMEN', 厦门市: 'XIAMEN', 苏州: 'SUZHOU', 苏州市: 'SUZHOU',
  南京: 'NANJING', 南京市: 'NANJING', 武汉: 'WUHAN', 武汉市: 'WUHAN', 青岛: 'QINGDAO', 青岛市: 'QINGDAO',
  郑州: 'ZHENGZHOU', 郑州市: 'ZHENGZHOU', 贵阳: 'GUIYANG', 贵阳市: 'GUIYANG', 深圳北: 'SHENZHEN BEI', 昆明: 'KUNMING',
  大理: 'DALI', 丽江: 'LIJIANG', 拉萨: 'LHASA', 乌鲁木齐: 'URUMQI', 三亚: 'SANYA', 海口: 'HAIKOU', 天津: 'TIANJIN',
  沈阳: 'SHENYANG', 哈尔滨: 'HARBIN', 大连: 'DALIAN', 济南: 'JINAN', 合肥: 'HEFEI', 福州: 'FUZHOU', 南昌: 'NANCHANG',
  太原: 'TAIYUAN', 石家庄: 'SHIJIAZHUANG', 兰州: 'LANZHOU', 银川: 'YINCHUAN', 西宁: 'XINING', 呼和浩特: 'HOHHOT',
  南宁: 'NANNING', 桂林: 'GUILIN', 温州: 'WENZHOU', 嘉兴: 'JIAXING', 绍兴: 'SHAOXING', 台州: 'TAIZHOU', 丽水: 'LISHUI',
};
const shortCity = name => name.replace(/市$/, '');
let cityList = [];
for (const [name, sub] of cityGroups.entries()) {
  const geo = sub.filter(p => Number.isFinite(p.lat) && Number.isFinite(p.lng));
  if (!geo.length) continue;
  const lat = geo.reduce((a, p) => a + p.lat, 0) / geo.length;
  const lng = geo.reduce((a, p) => a + p.lng, 0) / geo.length;
  const tags = countBy(sub, p => p.tags).slice(0, 3).map(x => x[0]);
  const days = new Set(sub.map(p => p.dateKey)).size;
  const short = shortCity(name);
  cityList.push({ id: short, name: short, rawName: name, province: sub[0].province || '', en: cityEnMap[short] || cityEnMap[name] || 'CITY', lat, lng, photos: sub.length, days, tags, share: round1(sub.length / N * 100) });
}
const locatedCount = cityList.reduce((a, c) => a + c.photos, 0);
const unlocated = N - locatedCount;
if (!cityList.length) {
  // A graceful placeholder keeps the chapter alive for albums without GPS metadata.
  cityList.push({ id: 'unknown', name: '未标注', rawName: '', province: '', en: 'UNKNOWN', lat: 35, lng: 105, photos: N, days: new Set(photos.map(p => p.dateKey)).size, tags: topTagsAll.slice(0, 3).map(x => x[0]), share: 100 });
}
cityList.sort((a, b) => b.photos - a.photos);
// Positions: fit the year's actual coordinates into the star-map frame, then separate near-overlapping cities.
{
  const lats = cityList.map(c => c.lat), lngs = cityList.map(c => c.lng);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats), minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const latSpan = maxLat - minLat || 1, lngSpan = maxLng - minLng || 1;
  cityList.forEach(c => {
    c.x = 100 + ((c.lng - minLng) / lngSpan) * 800;
    c.y = 520 - ((c.lat - minLat) / latSpan) * 410;
  });
  const byX = [...cityList].sort((a, b) => a.x - b.x);
  for (let i = 1; i < byX.length; i++) {
    const cur = byX[i];
    let collides = false;
    for (let j = 0; j < i; j++) if (Math.hypot(cur.x - byX[j].x, cur.y - byX[j].y) < 104) { collides = true; break; }
    if (!collides) continue;
    cur.x = Math.min(925, cur.x);
    let limit = cur.x - 104;
    for (let j = i - 1; j >= 0; j--) {
      if (byX[j].x > limit) byX[j].x = Math.max(90, limit);
      limit = byX[j].x - 104;
    }
  }
  cityList.forEach((c, i) => {
    c.x = Math.round(c.x); c.y = Math.round(c.y);
    c.pos = c.x > 840 ? 'left' : c.y > 330 ? (c.x > 640 ? 'bottom' : 'top') : 'top';
    c.lx = 0; c.ly = 0;
    if (i !== -1) c.major = i < 3;
    c.coord = `${c.lat.toFixed(2)}°N / ${c.lng.toFixed(2)}°E`;
    const tagTxt = c.tags.length ? c.tags.map(t => '「' + t + '」').join('、') : '「日常」';
    c.note = `在${c.name}，你拍下 ${c.photos} 张照片，记录了 ${c.days} 天。镜头里最多的是${tagTxt}。`;
  });
}
const route = [...cityList].sort((a, b) => a.x - b.x).map(c => c.id);
const defaultCity = cityList[0];
const north = [...cityList].sort((a, b) => b.lat - a.lat)[0];
const south = [...cityList].sort((a, b) => a.lat - b.lat)[0];
const west = [...cityList].sort((a, b) => a.lng - b.lng)[0];
const east = [...cityList].sort((a, b) => b.lng - a.lng)[0];

const haversine = (a, b) => {
  const R = 6371, toRad = d => d * Math.PI / 180;
  const dLat = toRad(b.lat - a.lat), dLng = toRad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
};
let routeKm = 0;
for (let i = 1; i < route.length; i++) {
  const a = cityList.find(c => c.id === route[i - 1]), b = cityList.find(c => c.id === route[i]);
  if (a && b) routeKm += haversine(a, b);
}
const distanceKm = ticketKm || Math.round(routeKm) || 0;
const distanceIsTicket = ticketKm > 0;

/* ---------- colors ---------- */
const FAMILIES = [
  { key: 'orange', name: '落日橘', en: 'SUNSET ORANGE', hex: '#F2643D', fg: '#1A1410', base: '落日、晚霞和暖灯，总能把普通的一天点亮。' },
  { key: 'blue', name: '雾霭蓝', en: 'HAZE BLUE', hex: '#8FA9BA', fg: '#102028', base: '湖面、海雾和傍晚的天空，蓝色是快门最常遇到的底色。' },
  { key: 'green', name: '松针绿', en: 'PINE GREEN', hex: '#4D6854', fg: '#F6EEDF', base: '山野、草地和树荫，绿色把远方装进了相册。' },
  { key: 'cream', name: '奶油白', en: 'CREAM WHITE', hex: '#EADCC5', fg: '#1A1410', base: '云、浪花、餐盘与日光，它让所有浓烈的颜色都有了呼吸的地方。' },
  { key: 'night', name: '午夜黑', en: 'MIDNIGHT', hex: '#1D2328', fg: '#F6EEDF', base: '夜色、桥影和暗下来的窗，是你相册里最大的一块。' },
];
const rgb = hex => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
const famRgb = FAMILIES.map(f => rgb(f.hex));
const colorWeight = Array(5).fill(0);
const colorPhotoSets = FAMILIES.map(() => new Set());
let colorWeightTotal = 0;
for (const p of photos) {
  const cols = p.colors.map(c => { const [r, g, b] = rgb(c.hex); return { r, g, b, w: Math.max(Number(c.ratio) || 0.001, 0.001) }; });
  if (!cols.length) continue;
  const sw = cols.reduce((a, c) => a + c.w, 0) || 1;
  for (const c of cols) {
    let bi = 0, bd = Infinity;
    famRgb.forEach(([r, g, b], i) => { const d = 0.3 * (c.r - r) ** 2 + 0.59 * (c.g - g) ** 2 + 0.11 * (c.b - b) ** 2; if (d < bd) { bd = d; bi = i; } });
    colorWeight[bi] += c.w / sw;
    colorWeightTotal += c.w / sw;
    colorPhotoSets[bi].add(p.id);
  }
}
let paletteRaw;
if (colorWeightTotal > 0) paletteRaw = colorWeight.map(w => w / colorWeightTotal * 100);
else paletteRaw = FAMILIES.map((_, i) => [15, 25, 15, 25, 20][i]);
let pctInts = paletteRaw.map(v => Math.round(v));
const diff = 100 - pctInts.reduce((a, b) => a + b, 0);
if (diff !== 0) { const mi = pctInts.indexOf(Math.max(...pctInts)); pctInts[mi] = Math.max(0, pctInts[mi] + diff); }
const palette = FAMILIES.map((f, i) => {
  const sub = photos.filter(p => colorPhotoSets[i].has(p.id));
  const scenes = [];
  const topMonth = countBy(sub, p => p.month)[0];
  const topCity = countBy(sub, p => p.city)[0];
  const topTag = countBy(sub, p => p.tags)[0];
  if (topMonth) scenes.push(`${topMonth[0]}月`);
  if (topCity) scenes.push(shortCity(topCity[0]));
  if (topTag) scenes.push(topTag[0]);
  const count = sub.length;
  return {
    key: f.key, name: f.name, en: f.en, hex: f.hex, fg: f.fg, pct: pctInts[i],
    text: `${f.base}${count ? ` 有 ${count} 张照片以它为底色。` : ''}`,
    where: scenes.length ? scenes.join(' · ') : `全年 · 你的 ${year}`,
  };
}).sort((a, b) => b.pct - a.pct);
const pctOf = key => palette.find(c => c.key === key)?.pct || 0;
const coolShare = pctOf('blue') + pctOf('green');
const warmShare = pctOf('orange') + pctOf('cream');
const isCool = coolShare >= warmShare;
const topPaletteNames = palette.slice(0, 3).map(c => c.name);

/* ---------- photo selection / assets ---------- */
const byId = new Map(photos.map(p => [p.id, p]));
const badTagRe = /证件|证书|截图|票据|车票|机票|试卷|文档|文字|表格|二维码|名片|广告|海报/;
const scorePhoto = p => {
  let s = p.memory * 0.55 + p.quality * 0.35;
  if (p.width >= 1400) s += 8;
  const aspect = p.width && p.height ? p.width / p.height : 1.4;
  s += (1 - Math.min(1, Math.abs(aspect - 1.45) / 1.5)) * 6;
  if (p.tags.some(t => /风景|旅行|自然|建筑|宠物|动物|美食|月亮|滑雪|夜景/.test(t))) s += 8;
  if (p.tags.some(t => badTagRe.test(t))) s -= 80;
  if (p.width && p.height && Math.min(p.width, p.height) < 500) s -= 20;
  return s;
};
const autoRanked = [...photos].filter(p => !p.tags.some(t => badTagRe.test(t)) && p.width >= 800).sort((a, b) => scorePhoto(b) - scorePhoto(a));
const usedIds = new Set();
const pick = (id, fallbackIndex = 0) => {
  if (id && byId.has(id) && !usedIds.has(id)) { usedIds.add(id); return byId.get(id); }
  const found = autoRanked.find(p => !usedIds.has(p.id));
  if (found) { usedIds.add(found.id); return found; }
  return autoRanked[fallbackIndex % autoRanked.length] || photos[fallbackIndex % photos.length];
};
const coverP = pick(curation.cover, 0);
const coverSubP = pick(curation.coverSub, 1);
const collageIds = Array.isArray(curation.collage) ? curation.collage : [];
const collagePs = [0, 1, 2].map(i => pick(collageIds[i], i + 2));
const featureP = pick(curation.feature, 3);
const galleryIds = Array.isArray(curation.gallery) ? curation.gallery : [];
const galleryPs = [0, 1, 2, 3].map(i => pick(galleryIds[i], i + 4));

if (!PHOTOS_DIR) { console.error('Missing --photos-dir <TrailSnap thumbnails directory>'); process.exit(1); }
fs.mkdirSync(ASSETS_DIR, { recursive: true });
const copied = new Set();
function findPhotoSrc(photo) {
  const key = photo.id.replace(/-/g, '');
  const candidates = [
    path.join(PHOTOS_DIR, key.slice(0, 2), key.slice(2, 4), `${key}.webp`),
    path.join(PHOTOS_DIR, `${key}.webp`),
    path.join(PHOTOS_DIR, photo.filename),
    photo.filePath && fs.existsSync(photo.filePath) ? photo.filePath : null,
  ].filter(Boolean);
  return candidates.find(f => fs.existsSync(f));
}
function copyPhoto(photo, role, maxW) {
  const src = findPhotoSrc(photo);
  if (!src) throw new Error(`Photo asset not found for ${photo.id} (${photo.filename}).`);
  const dest = path.join(ASSETS_DIR, `${role}.${ASSET_EXT}`);
  if (!copied.has(role)) {
    const srcExt = path.extname(src).toLowerCase();
    // maxW: downscale for the entrance wall (small tiles on screen, keeps the report light)
    const ffArgs = ['-y', '-loglevel', 'error', '-i', src];
    if (maxW) ffArgs.push('-vf', `scale='min(${maxW},iw)':-2`);
    ffArgs.push('-q:v', maxW ? '4' : '2', dest);
    if (!maxW && (srcExt === `.${ASSET_EXT}` || (ASSET_EXT === 'jpg' && ['.jpeg', '.jpg'].includes(srcExt)))) {
      fs.copyFileSync(src, dest);
    } else if (ASSET_EXT === 'webp' && srcExt === '.webp' && !maxW) {
      fs.copyFileSync(src, dest);
    } else {
      try {
        execFileSync('ffmpeg', ffArgs, { stdio: 'pipe' });
      } catch (e) {
        throw new Error(`需要 ffmpeg 将 ${srcExt} 转为 ${ASSET_EXT} 后再发布（也可用 --asset-ext webp 保留原格式，但 doubao-html 发布链路只打包 jpg/png）：${e.message}`);
      }
    }
    copied.add(role);
  }
  return `${ASSET_SUBDIR}/${role}.${ASSET_EXT}`;
}
function asset(photo, role, maxW) {
  const ann = annotations[photo.id] || {};
  return {
    raw: photo, ann,
    src: copyPhoto(photo, role, maxW),
    width: photo.width || 1200, height: photo.height || 900,
    alt: ann.alt || photo.description || `${shortCity(photo.city) || '本地'}相册照片`,
    date: ann.date || `${pad2(photo.month)}.${pad2(photo.day)}`,
    dateFull: `${photo.year}.${pad2(photo.month)}.${pad2(photo.day)} / ${pad2(photo.hour)}:${pad2(photo.minute)}:${pad2(photo.second)}`,
    dateDot: `${photo.year}.${pad2(photo.month)}.${pad2(photo.day)}`,
  };
}
const autoTitle = p => {
  const s = p.description.split(/[，。,.；;？?！!]/)[0].trim();
  return s.length > 18 ? s.slice(0, 18) + '…' : (s || `${p.month} 月的一张照片`);
};
const shortDesc = (s, max = 40) => { const t = String(s || '').replace(/\s+/g, ' ').trim(); return t.length > max ? t.slice(0, max) + '…' : t; };

const coverA = asset(coverP, 'cover');
const coverSubA = asset(coverSubP, 'coverSub');
const collageA = collagePs.map((p, i) => ({ ...asset(p, `collage-${i + 1}`), caption: annotations[p.id]?.caption || `${pad2(p.month)}.${pad2(p.day)} / ${autoTitle(p)}` }));
const featureA = asset(featureP, 'feature');
const galleryA = galleryPs.map((p, i) => {
  const a = asset(p, `gallery-${i + 1}`);
  const ann = annotations[p.id] || {};
  return {
    ...a,
    title: ann.title || autoTitle(p),
    desc: ann.desc || shortDesc(p.description, 42),
    tag: ann.tag || p.tags[0] || '日常',
  };
});

/* ---------- entrance poster wall: the photos worth framing ---------- */
const WALL_MAX = 20;
const wallBadRe = /证件|证书|车票|火车票|机票|截图|二维码|票务|自拍|身份证|护照|银行卡|收据|发票|试卷|文档|表格|文字|名片|广告|海报/;
const wallFamilyOf = p => {
  const t = (p.tags || []).join('/') + '/' + (p.description || '');
  if (/宠物|动物|猫咪|狗|猫|鸟|熊猫|哈士奇/.test(t)) return 'life';
  if (/美食|食物|聚餐|烤串|餐桌|菜/.test(t)) return 'food';
  if (/人物|孩子|朋友|家庭|女孩|并肩|合影/.test(t)) return 'people';
  if (/月亮|夜晚|夜景|月夜/.test(t) && !/风景|旅行/.test((p.tags || []).join('/'))) return 'moon';
  if (/风景|旅行|自然|建筑|桥梁|城市|滑雪|运动|天空|夕阳|雕像/.test(t)) return 'scene';
  return 'other';
};
const wallRatio = (w, h) => { const a = w && h ? w / h : 1.33; return a >= 1.28 ? 'wide' : a >= 0.95 ? 'square' : a >= 0.72 ? 'portrait' : 'tall'; };

/* ---------- perceptual similarity (dHash + 3×3 colour + subject/tags + burst window) ---------- */
const wallSecOf = p => (p.hour || 0) * 3600 + (p.minute || 0) * 60 + (p.second || 0);
const wallFpCache = new Map();
function wallFingerprint(p) {
  if (wallFpCache.has(p.id)) return wallFpCache.get(p.id);
  let fp = null;
  try {
    const src = findPhotoSrc(p);
    if (src) {
      const g = execFileSync('ffmpeg', ['-v', 'error', '-i', src, '-vf', 'scale=9:8,format=gray', '-f', 'rawvideo', 'pipe:1'], { maxBuffer: 1 << 20 });
      if (g && g.length >= 72) {
        let bits = 0n;
        for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) { bits <<= 1n; if (g[y * 9 + x] > g[y * 9 + x + 1]) bits |= 1n; }
        const rgb = execFileSync('ffmpeg', ['-v', 'error', '-i', src, '-vf', 'scale=3:3,format=rgb24', '-f', 'rawvideo', 'pipe:1'], { maxBuffer: 1 << 20 });
        if (rgb && rgb.length >= 27) fp = { bits, rgb: Array.from(rgb.subarray(0, 27)) };
      }
    }
  } catch (e) { fp = null; }
  wallFpCache.set(p.id, fp);
  return fp;
}
const wallHam = (a, b) => { let x = a ^ b, c = 0; while (x) { x &= x - 1n; c++; } return c; };
const wallColorDiff = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length; };
const wallNormText = s => String(s || '').replace(/[\s，。,.；;？?！!、：:]/g, '');
function wallTextSim(a, b) {
  const grams = s => { const o = new Set(); for (let i = 0; i < s.length - 1; i++) o.add(s.slice(i, i + 2)); return o; };
  const A = grams(wallNormText(a)), B = grams(wallNormText(b));
  if (!A.size || !B.size) return 0;
  let inter = 0; for (const x of A) if (B.has(x)) inter++;
  return inter / Math.min(A.size, B.size);
}
function wallTagOverlap(a, b) {
  const ta = new Set((a.tags || []).map(t => String(t).trim()).filter(Boolean));
  const tb = new Set((b.tags || []).map(t => String(t).trim()).filter(Boolean));
  const union = new Set([...ta, ...tb]);
  let inter = 0; for (const x of ta) if (tb.has(x)) inter++;
  return { j: union.size ? inter / union.size : 0, union: union.size };
}
function wallSimReason(a, b) {
  const fa = wallFingerprint(a), fb = wallFingerprint(b);
  const H = fa && fb ? wallHam(fa.bits, fb.bits) : 64;
  const C = fa && fb ? wallColorDiff(fa.rgb, fb.rgb) : 255;
  const { j: tagJ, union: tagUnion } = wallTagOverlap(a, b);
  const sameFam = wallFamilyOf(a) === wallFamilyOf(b);
  const sameDay = !!a.dateKey && a.dateKey === b.dateKey;
  const sameCity = (a.city || '') === (b.city || '');
  const within5m = Math.abs(wallSecOf(a) - wallSecOf(b)) <= 300;
  const T = wallTextSim(a.description, b.description);
  if (fa && fb) {
    if (H <= 12) return '画面几乎重复';
    if (H <= 20 && C <= 12) return '构图与色调近似';
    if (H <= 22 && C <= 8) return '色调近似';
    if (sameFam && H <= 26 && C <= 24 && T >= 0.55) return '同一主体连拍';
  }
  if (sameDay && sameCity && sameFam && tagJ >= 0.5) {
    if (fa && fb && H <= 24 && C <= 26) return '同一天同主题';
    if (within5m && tagUnion >= 3) return '同一组连拍';
  }
  return '';
}

function autoPickWall() {
  // Hard filters: no documents / tickets / screenshots / selfies; no thumbnails; must be scored well on quality AND meaning.
  const pool = photos.filter(p => {
    const text = (p.description || '') + '/' + (p.tags || []).join('/');
    if (wallBadRe.test(text)) return false;
    if (p.width < 600 || p.height < 400) return false;
    return (p.quality >= 75 && p.memory >= 60) || (p.quality >= 90 && p.memory >= 50);
  });
  const ranked = pool.map(p => ({ p, s: p.quality * 0.45 + p.memory * 0.55 })).sort((a, b) => b.s - a.s).map(x => x.p);
  const chosen = [], fam = {}, city = {}, day = {}, dayFam = {};
  const similarToChosen = p => { for (const c of chosen) { const r = wallSimReason(c, p); if (r) return r; } return ''; };
  // Two greedy passes: first spread across days/subjects, then allow a second frame from the same day & subject.
  // Every candidate is also checked against the chosen set and skipped when it looks like a near-duplicate.
  const passLimits = [{ dayFam: 1, day: 5, fam: 6, city: 3 }, { dayFam: 2, day: 7, fam: 6, city: 3 }];
  const tryAdd = (p, lim) => {
    const f = wallFamilyOf(p), c = p.city || '', d = `${p.month}-${p.day}`, df = `${d}|${f}`;
    if ((dayFam[df] || 0) >= lim.dayFam) return false;
    if ((day[d] || 0) >= lim.day || (fam[f] || 0) >= lim.fam) return false;
    if (c && (city[c] || 0) >= lim.city) return false;
    if (similarToChosen(p)) return false;
    chosen.push(p); dayFam[df] = (dayFam[df] || 0) + 1; day[d] = (day[d] || 0) + 1; fam[f] = (fam[f] || 0) + 1; if (c) city[c] = (city[c] || 0) + 1;
    return true;
  };
  for (const lim of passLimits) {
    for (const p of ranked) { if (chosen.length >= WALL_MAX) break; if (!chosen.includes(p)) tryAdd(p, lim); }
  }
  for (const p of ranked) {
    if (chosen.length >= WALL_MAX) break;
    if (!chosen.includes(p) && !similarToChosen(p)) chosen.push(p);
  }
  const skipped = pool.filter(p => !chosen.includes(p) && !!similarToChosen(p));
  return { chosen, removed: skipped.length };
}
const wallLabel = p => {
  const ann = annotations[p.id] || {};
  const raw = ann.caption || ann.title;
  if (raw) return String(raw).replace(/^\d{2}\.\d{2}\s*\/\s*/, '');
  // Un-curated library: use the first phrase of the photo description, kept short enough for a card strip.
  const s = String(p.description || '').split(/[，。,.；;？?！!]/)[0].trim();
  return s.length > 13 ? s.slice(0, 12) + '…' : (s || `${shortCity(p.city) || (p.tags[0] || '日常')}的一帧`);
};
let wallSpecs, wallSimilarRemoved = 0;
if (Array.isArray(curation.wall) && curation.wall.length) {
  const mapped = curation.wall.map(entry => {
    const id = typeof entry === 'string' ? entry : entry && entry.id;
    const p = byId.get(id);
    if (!p) return null;
    const obj = typeof entry === 'object' ? entry : {};
    const ann = annotations[id] || {};
    return { p, label: obj.label || wallLabel(p), sub: obj.sub || shortCity(p.city) || ann.tag || p.tags[0] || '日常' };
  }).filter(Boolean);
  // Even a hand-picked list goes through the similarity filter: the first photo of a similar pair wins.
  const kept = [];
  for (const spec of mapped) {
    const hit = kept.find(k => wallSimReason(k.p, spec.p));
    if (hit) {
      wallSimilarRemoved++;
      console.log(`Wall dedupe: skipped ${spec.p.id.slice(0, 8)} "${spec.label}" (${wallSimReason(hit.p, spec.p)})`);
      continue;
    }
    kept.push(spec);
  }
  wallSpecs = kept.slice(0, 24);
} else {
  const auto = autoPickWall();
  wallSpecs = auto.chosen.map(p => ({ p, label: wallLabel(p), sub: shortCity(p.city) || (annotations[p.id] || {}).tag || p.tags[0] || '日常' }));
  wallSimilarRemoved = auto.removed;
}
const wallItems = wallSpecs.map((e, i) => {
  const a = asset(e.p, `wall-${pad2(i + 1)}`, 960);
  return {
    src: a.src, width: a.width, height: a.height, alt: a.alt,
    date: a.dateDot, dateShort: a.date, no: pad2(i + 1),
    sub: e.sub, label: e.label, quality: e.p.quality || 0, memory: e.p.memory || 0,
    ratio: wallRatio(a.width, a.height),
  };
});
const wallFamilySet = new Set(wallSpecs.map(e => wallFamilyOf(e.p)));
const wallCitySet = new Set(wallSpecs.map(e => e.p.city).filter(Boolean));
const wallAvg = key => wallSpecs.length ? Math.round(wallSpecs.reduce((s, e) => s + (e.p[key] || 0), 0) / wallSpecs.length) : 0;

/* ---------- feature details ---------- */
const sp = featureP.shootingParams && typeof featureP.shootingParams === 'object' ? featureP.shootingParams : null;
const exifChips = [];
if (sp) {
  if (sp.focal_length_35mm) exifChips.push(`${Math.round(Number(sp.focal_length_35mm))}mm`);
  if (sp.f_number) exifChips.push(`f/${Number(sp.f_number).toFixed(1)}`);
  if (sp.exposure_time) { const et = Number(sp.exposure_time); exifChips.push(et < 1 ? `1/${Math.round(1 / et)}s` : `${et}s`); }
  if (sp.iso) exifChips.push(`ISO ${Math.round(Number(sp.iso))}`);
}
const aspect = featureP.width && featureP.height ? featureP.width / featureP.height : 0;
const aspectLabel = aspect > 1.15 ? `${round1(aspect)}:1` : aspect < 0.87 ? `1:${round1(1 / aspect)}` : '1:1';
if (!exifChips.length) exifChips.push(`${featureP.width}×${featureP.height}`, aspectLabel);
const featureTitle = featureA.ann.title || autoTitle(featureP);
const featCity = shortCity(featureP.city) || '未标注地点';
const featGeo = Number.isFinite(featureP.lat) && Number.isFinite(featureP.lng) ? `${featureP.lat.toFixed(2)}°N ${featureP.lng.toFixed(2)}°E` : '无坐标';
const feature = {
  ...featureA,
  code: `FRAME ${featureP.id.slice(0, 4).toUpperCase()}`,
  title: featureTitle,
  titleHtml: featureA.ann.titleHtml || featureTitle,
  desc: featureA.ann.desc || featureP.description || '这一年的某个瞬间，被你按下了快门。',
  captionLeft: `${featureP.model || '未记录设备'} · ${featureP.width} × ${featureP.height}`,
  captionRight: `${featCity} · ${featureA.dateDot}`,
  dateLine: `${featureA.dateDot} / ${pad2(featureP.hour)}:${pad2(featureP.minute)} / ${featCity}`,
  exif: exifChips.slice(0, 5),
  foot: [
    `拍下于 <b>${featureA.dateDot}</b>`,
    featureP.memory ? `记忆分 <b>${featureP.memory}</b> / 100` : `画面评分 <b>${featureP.quality || '—'}</b>`,
    `来自 <b>${fmt(N)}</b> 张里的精选`,
  ],
  note: `TrailSnap 读图备注：${shortDesc(featureP.description, 52) || '一张被记住的照片。'}`,
};
const lightbox = [
  { src: feature.src, alt: feature.alt, title: feature.title, desc: feature.desc, meta: `${featureA.dateDot} · ${featCity} · #${featureP.tags[0] || '精选'}` },
  ...galleryA.map(g => ({ src: g.src, alt: g.alt, title: g.title, desc: g.desc, meta: `${g.dateDot} · ${shortCity(g.raw.city) || '未标注地点'} · #${g.tag}` })),
];

/* ---------- persona ---------- */
const mean = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0;
const scoredQ = photos.map(p => p.quality).filter(v => v > 0);
const scoredM = photos.map(p => p.memory).filter(v => v > 0);
const qAvg = mean(scoredQ), mAvg = mean(scoredM);
const travelTags = ['旅行', '风景', '自然', '建筑', '交通', '滑雪', '运动', '桥梁', '城市', '月亮', '夜景'];
const dailyTags = ['日常', '人物', '孩子', '宠物', '宠物狗', '宠物猫', '猫咪', '食物', '美食', '聚餐', '家庭', '动物'];
const travelCount = photos.filter(p => p.tags.some(t => travelTags.includes(t))).length;
const dailyCount = photos.filter(p => p.tags.some(t => dailyTags.includes(t))).length;
const travelShare = travelCount / N * 100, dailyShare = dailyCount / N * 100;
let satList = [], hueBuckets = new Set();
for (const p of photos) {
  const cs = p.colors.slice(0, 5);
  if (cs.length) {
    let s = 0, w = 0;
    for (const c of cs) {
      const [r, g, b] = rgb(c.hex), mx = Math.max(r, g, b), mn = Math.min(r, g, b);
      const sat = mx ? (mx - mn) / mx : 0, weight = Number(c.ratio) || 1;
      s += sat * weight; w += weight;
    }
    satList.push(s / w);
  }
  for (const c of p.colors.slice(0, 4)) {
    const [r0, g0, b0] = rgb(c.hex).map(v => v / 255);
    const mx = Math.max(r0, g0, b0), mn = Math.min(r0, g0, b0), d = mx - mn;
    if (d < 0.12) continue;
    let h = 0;
    if (mx === r0) h = ((g0 - b0) / d) % 6; else if (mx === g0) h = (b0 - r0) / d + 2; else h = (r0 - g0) / d + 4;
    hueBuckets.add(Math.floor(((h * 60) + 360) % 360 / 30));
  }
}
const avgSat = mean(satList);
const lightScore = clamp(Math.round(qAvg || 72), 40, 98);
const colorScore = clamp(Math.round(55 + hueBuckets.size * 2.5 + avgSat * 20), 40, 98);
const adventureScore = clamp(Math.round(40 + travelShare * 0.5 + Math.min(cityList.length, 10) * 1.2), 40, 98);
const dailyScore = clamp(Math.round(50 + dailyShare * 0.5), 40, 98);
const emotionScore = clamp(Math.round(45 + Math.max(mAvg, qAvg * 0.8) * 0.45), 40, 98);
const radar = [
  { label: '光影感知', value: lightScore }, { label: '色彩敏锐', value: colorScore },
  { label: '冒险指数', value: adventureScore }, { label: '日常偏爱', value: dailyScore }, { label: '情绪浓度', value: emotionScore },
];
const P_TYPES = {
  wide: { nameHtml: '生活的<br><span class="hl">广角镜</span>', flatName: '生活的广角镜', en: 'The Wide-Angle Wanderer', desc: '你既会把镜头举向远方的山海与大桥，也愿意认真收好身边的猫、狗、一顿饭和每一次出发。你的这一年，装得下风景，也装得下日常。', tags: ['# 山海收集者', '# 落日捕手', '# 周末出发', '# 生活切片爱好者'], quote: '你是一个，把远方和日常都收进相册的人。' },
  travel: { nameHtml: '远方的<br><span class="hl">追光旅人</span>', flatName: '远方的追光旅人', en: 'The Light Chaser', desc: '你总在路上。城市、山野、桥梁和落日，是你最常按快门的理由。你的相册里有一种不停出发的冲动。', tags: ['# 山海收集者', '# 城市漫游者', '# 落日捕手'], quote: '你是一个，永远在去下一个地方的人。' },
  daily: { nameHtml: '日常的<br><span class="hl">拾光者</span>', flatName: '日常的拾光者', en: 'The Everyday Archivist', desc: '你擅长把普通的一天拍出温度：一顿饭、一只猫、一个午后。时间是温柔的，而你刚好很会看见。', tags: ['# 生活切片爱好者', '# 日常收藏家', '# 慢一点'], quote: '你是一个，把普通日子过出电影感的人。' },
  archivist: { nameHtml: '生活的<br><span class="hl">记录者</span>', flatName: '生活的记录者', en: 'The Life Archivist', desc: '你认真记录着属于自己的节奏。风景、朋友、餐桌与远方，都被你妥善地收进同一本相册。', tags: ['# 生活切片爱好者', '# 城市漫游者', '# 保持好奇'], quote: '你是一个，认真生活、也认真记住的人。' },
};
let pType;
if (travelShare > 50 && dailyShare > 35) pType = P_TYPES.wide;
else if (travelShare > dailyShare + 22) pType = P_TYPES.travel;
else if (dailyShare > travelShare + 15) pType = P_TYPES.daily;
else pType = P_TYPES.archivist;
const modelCounts = countBy(photos, p => p.model || '');
const topModel = modelCounts.length ? modelCounts[0] : null;
const modelShort = topModel ? topModel[0].replace(new RegExp('^' + (photos.find(p => p.model === topModel[0])?.make || '') + '\\s*', 'i'), '').trim() || topModel[0] : '';
const personaFacts = [];
if (topModel) {
  const make = photos.find(p => p.model === topModel[0])?.make || '';
  personaFacts.push({ value: modelShort, label: `${make ? '最常用设备 · ' + make : '最常用设备'}（${topModel[1]} 张）` });
} else personaFacts.push({ value: String(lightScore), label: '平均画面评分' });
personaFacts.push({ value: `${pad2(peakHour)}:00`, label: '最爱快门时刻' });
personaFacts.push({ value: `${Math.round(weekendPct)}%`, label: '照片拍在周末' });

/* ---------- overview / hero ---------- */
const ratioAll = totalPhotosAll ? N / totalPhotosAll : 1;
const photoStatDesc = totalPhotosAll > N ? `相册里共 ${fmt(totalPhotosAll)} 张照片，差不多每 ${Math.max(1, Math.round(totalPhotosAll / N))} 张就有 1 张来自 ${year}。` : `这一年，你的相册一共留下了 ${fmt(N)} 张照片。`;
const stats = [
  { idx: 'A', label: 'PHOTOS / 照片', value: N, display: fmt(N), unit: '张', desc: photoStatDesc },
];
if (videos > 0) {
  stats.push({ idx: 'B', label: 'VIDEOS / 视频', value: videos, display: fmt(videos), unit: '段', desc: `除了照片，你还留下了 ${videos} 段会动的记忆。` });
} else if (tickets.length > 0) {
  const routeText = tickets.slice(0, 2).map(t => `${shortCity(t.from)}→${shortCity(t.to)}`).join('，');
  stats.push({ idx: 'B', label: 'TICKETS / 车票', value: tickets.length, display: fmt(tickets.length), unit: '张', desc: `${routeText}。车票替你记下了出发的日期。` });
} else {
  const dayN = dayCounts.length;
  stats.push({ idx: 'B', label: 'DAYS / 拍摄日', value: dayN, display: fmt(dayN), unit: '天', desc: `一年里有 ${dayN} 天，你举起镜头，留下了新的照片。` });
}
stats.push({ idx: 'C', label: 'CITIES / 城市', value: cityList.length, display: fmt(cityList.length), unit: '座', desc: `从${west.name}到${east.name}，${cityList.length} 座城市留下了带坐标的照片。` });
stats.push({ idx: 'D', label: 'DISTANCE / 里程', value: distanceKm, display: fmt(distanceKm), unit: '公里', desc: distanceIsTicket ? `${tickets.length} 张 ${year} 年的火车票，共 ${fmt(distanceKm)} 公里。车轮滚过的路，也成了相册的一部分。` : `按城市坐标估算的轨迹里程，大约 ${fmt(distanceKm)} 公里。` });
const tickerItems = topTagsAll.slice(0, 8).map(([t, c]) => ({ value: String(c), label: `次${t}` }));
tickerItems.push({ value: fmt(N), label: '次快门' }, { value: String(cityList.length), label: '座城市' }, { value: fmt(distanceKm), label: '公里' }, { value: `${palette[0].pct}%`, label: `是${palette[0].name}` });

/* ---------- assemble report data ---------- */
const D = {
  meta: { year, generatedAt: new Date().toISOString().slice(0, 10), source: Array.isArray(rawInput) ? 'TrailSnap export' : (rawInput.source || 'TrailSnap'), totalPhotosAll },
  totals: { photos: N, videos, cities: cityList.length, distanceKm, tickets: tickets.length, unlocated, located: locatedCount, totalPhotosAll },
  wall: {
    kicker: `TRAILSNAP ANNUAL WALL / ${year}`,
    total: fmt(N), count: wallItems.length,
    avgQuality: wallAvg('quality'), avgMemory: wallAvg('memory'),
    families: wallFamilySet.size, cities: wallCitySet.size,
    removedSimilar: wallSimilarRemoved,
    sub: `从 ${fmt(N)} 张照片里，按质量分、记忆分与题材多样性挑出 ${wallItems.length} 张，${wallSimilarRemoved > 0 ? `并过滤掉 ${wallSimilarRemoved} 张构图或题材相似的重复照片，` : '并已完成相似去重，'}挂上这面墙。`,
    criteria: [`质量均分 ${wallAvg('quality')}`, `记忆均分 ${wallAvg('memory')}`, `${wallFamilySet.size} 类题材`, `${wallCitySet.size} 座城市`, wallSimilarRemoved > 0 ? `已过滤 ${wallSimilarRemoved} 张相似` : '相似去重'],
    items: wallItems,
  },
  hero: {
    volume: 'VOL. 04',
    sideNote: `TRAILSNAP LOCAL ARCHIVE · ${fmt(totalPhotosAll)} FRAMES · ${year}`,
    lede: `有些瞬间，拍照时并不知道它会成为年度记忆。现在，我们把 ${year} 重新冲洗一遍。`,
    stageNote: `LOCAL ARCHIVE · ${fmt(N)} FRAMES · ${year}`,
    cover: { src: coverA.src, width: coverA.width, height: coverA.height, alt: coverA.alt, date: coverA.date, caption: coverA.ann.caption || '这一年的某一天' },
    coverSub: { src: coverSubA.src, width: coverSubA.width, height: coverSubA.height, alt: coverSubA.alt, date: coverSubA.date, caption: coverSubA.ann.caption || autoTitle(coverSubP) },
  },
  overview: {
    kicker: `如果把 ${year} 摊开，它大概有这么厚——`,
    subline: `平均每 ${Math.max(1, Math.round(365 / Math.max(N, 1)))} 天，就有 1 次按下快门。大多数时候，你拍的是${topTagsAll.slice(0, 3).map(t => '「' + t[0] + '」').join('、')}。`,
    stamp: `ROLL ${String(N).padStart(3, '0')} / ${(topModel ? modelShort : 'MEMORY ARCHIVE').toUpperCase()} / ${year}`,
    collage: collageA.map(c => ({ src: c.src, width: c.width, height: c.height, alt: c.alt, caption: c.caption })),
    stats,
    ticker: tickerItems,
  },
  months: months.map(m => ({ m: m.m, count: m.count, note: m.note })),
  rhythm: {
    peakIdx, peakMonthName: peak.name, peakCount: peak.count, peakShare,
    aside: peakNote, peakLabel: `${monthEn[peakIdx]} / ${peak.count} 张`, peakNote: months[peakIdx].note, max: chartMax,
    insights: [
      { top: '01 / SHARP HOUR', b: `${pad2(peakHour)}:00`, val: String(Math.round(peakHourShare)), unit: '%', title: `的照片拍在 ${pad2(peakHour)}:00 这一小时`, desc: `全年有 ${peakHourCount} 张照片诞生在这个小时。${hourNote}` },
      { top: '02 / BUSIEST DAY', b: busiestDisplay, val: String(busiest[1]), unit: '次', title: '最丰收的一天', desc: `一天拍下 ${busiest[1]} 张，是全年最密集的一次记录。` },
      { top: '03 / WEEKEND ESCAPE', b: 'SAT / SUN', val: String(Math.round(weekendPct)), unit: '%', title: '的照片拍在周末', desc: `全年有 ${weekendCount} 张拍在周六和周日。工作日，大概都在为出发蓄力。` },
    ],
  },
  palette: {
    metaRight: `READ FROM ${fmt(N)} PHOTOS`,
    headlineHtml: isCool ? '今年，你的相册<br><em>偏冷。</em>' : '今年，你的相册<br><em>偏暖。</em>',
    aside: `我们读完了 ${fmt(N)} 张照片的颜色。${year} 的关键词，是${topPaletteNames.map(n => '「' + n + '」').join('、')}。`,
    tempChip: { label: isCool ? 'COOL TONE' : 'WARM TONE', value: `${isCool ? coolShare : warmShare}%`, note: isCool ? `蓝与绿占全年的 ${coolShare}%` : `橙与奶油白占全年的 ${warmShare}%` },
    colors: palette,
  },
  cities: {
    metaRight: `${cityList.length} CITIES / ${fmt(distanceKm)} KM`,
    headlineHtml: `<span class="orange-text">${cityList.length}</span> 座城市，<br><span class="num-serif">${fmt(distanceKm)}</span> 公里。`,
    intro: `从${west.name}到${east.name}，${cityList.length} 座城市留下了带坐标的照片${unlocated ? `；还有 ${unlocated} 张照片，没有记录地点` : ''}。每一次出发，都被相册悄悄记了下来。`,
    mapLabel: `${year} · ${cityList.length} CITIES · ${fmt(distanceKm)} KM`,
    mapCoord: `${north.lat.toFixed(1)}°N / ${east.lng.toFixed(1)}°E`,
    legendText: [distanceIsTicket && tickets.length ? `${tickets.length} 张车票 · ${fmt(distanceKm)} km` : (distanceKm ? `轨迹约 ${fmt(distanceKm)} km` : ''), unlocated ? `${unlocated} 张未记录地点` : ''].filter(Boolean).join(' · '),
    list: cityList.map(c => ({ id: c.id, name: c.name, en: c.en, x: c.x, y: c.y, pos: c.pos, lx: c.lx, ly: c.ly, major: c.major, photos: c.photos, days: c.days, share: c.share, coord: c.coord, tags: c.tags.length ? c.tags : ['日常'], note: c.note })),
    defaultId: defaultCity.id, route,
    extremes: [
      { label: '最北 / NORTH', city: north.name, val: `${north.lat.toFixed(1)}°N` },
      { label: '最南 / SOUTH', city: south.name, val: `${south.lat.toFixed(1)}°N` },
      { label: '最西 / WEST', city: west.name, val: `${west.lng.toFixed(1)}°E` },
      { label: '最东 / EAST', city: east.name, val: `${east.lng.toFixed(1)}°E` },
    ],
    far: { label: '拍得最多的一座城', value: `${defaultCity.photos} 张`, sub: `${defaultCity.name} · 占全年的 ${defaultCity.share}%` },
  },
  photos: {
    metaRight: `${1 + galleryA.length} SELECTED FROM ${fmt(N)}`,
    selectedCount: 1 + galleryA.length,
    feature,
    gallery: galleryA.map(g => ({ src: g.src, width: g.width, height: g.height, alt: g.alt, date: g.dateDot, tag: g.tag, title: g.title, desc: g.desc })),
    lightbox,
  },
  persona: {
    nameHtml: pType.nameHtml, flatName: pType.flatName, en: pType.en, desc: pType.desc, tags: pType.tags,
    serial: `NO. TS-${year}-${String(N).padStart(4, '0')}`,
    radar, facts: personaFacts,
    keywords: topTagsAll.slice(0, 6).map(t => t[0]),
    quote: pType.quote,
    disclaimer: `人格由本地相册 ${fmt(N)} 张照片的评分、标签、色彩与拍摄时间自动计算 · 仅作趣味解读`,
  },
  outro: {
    footNote: `© ${year} TrailSnap · 基于 TrailSnap 本地开发环境真实数据生成 · 共 ${fmt(N)} 张照片`,
    strip: [
      { zh: '继续出发', en: 'GO SOMEWHERE' }, { zh: '多抬头', en: 'LOOK UP MORE' }, { zh: '常见面', en: 'SEE YOU SOON' },
      { zh: '慢一点', en: 'TAKE IT SLOW' }, { zh: '保持好奇', en: 'STAY CURIOUS' }, { zh: `${year + 1} 见`, en: 'NEXT ROLL' },
    ],
    shareText: `在 TrailSnap 的 ${year} 里，我拍下 ${fmt(N)} 张照片，走过 ${cityList.length} 座城市，攒下 ${fmt(distanceKm)} 公里。\n年度色是${palette[0].name}与${palette[1].name}，影像人格是「${pType.flatName}」。\n${year} 已经冲洗完成，${year + 1} 继续按下快门。\n#TrailSnap #年度相册报告`,
  },
};

/* ---------- render template ---------- */
const tpl = fs.readFileSync(path.join(__dirname, 'template.html'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, 'report.css'), 'utf8');
const title = `把日子，拍成胶片。｜TrailSnap ${year} 年度相册报告（真实数据版）`;
const desc = `${year} 年，${N} 张照片，${cityList.length} 座城市，${fmt(distanceKm)} 公里——由 TrailSnap 本地相册数据自动生成的年度相册报告。`;
const safeJson = JSON.stringify(D).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
// 静态声明图片依赖：<link rel="preload"> 供浏览器预加载，隐藏 <img> 供发布链路静态扫描并打包本地素材
const assetLinks = [...copied].map(role => `<link rel="preload" as="image" href="${ASSET_SUBDIR}/${role}.${ASSET_EXT}">`).join('\n');
const assetHoldout = [...copied].map(role => `<img src="${ASSET_SUBDIR}/${role}.${ASSET_EXT}" alt="" style="display:none">`).join('');
let html = tpl
  .replace('__REPORT_CSS__', () => css)
  .replace('<!-- __ASSET_LINKS__ -->', () => assetLinks)
  .replace('<!-- __ASSET_HOLDOUT__ -->', () => assetHoldout)
  .replace('__TITLE__', () => title.replace(/&/g, '&amp;').replace(/</g, '&lt;'))
  .replace(/__DESC__/g, () => desc.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'))
  .replace(/__YEAR__/g, String(year))
  .replace('__REPORT_DATA__', () => safeJson);
fs.writeFileSync(OUT, html, 'utf8');
fs.writeFileSync(path.join(__dirname, 'report-data.json'), JSON.stringify(D, null, 2), 'utf8');

/* ---------- summary ---------- */
console.log(`Generated: ${OUT} (${(html.length / 1024).toFixed(1)} KB)`);
console.log(`Year ${year}: ${N} photos, ${videos} videos, ${cityList.length} cities (${unlocated} unlocated), ${fmt(distanceKm)} km (${distanceIsTicket ? 'tickets' : 'route estimate'})`);
console.log(`Peak: ${peak.name} ${peak.count} (${peakShare}%) · hour ${peakHour}:00 ${peakHourCount} (${peakHourShare}%) · busiest day ${busiest[0]} ${busiest[1]} · weekend ${weekendPct}%`);
console.log('Palette:', palette.map(c => `${c.name} ${c.pct}%`).join(' | '));
console.log('Persona:', pType.flatName, radar.map(r => `${r.label} ${r.value}`).join(' / '));
console.log('Assets copied:', copied.size, '->', ASSETS_DIR);